#!/usr/bin/env python3
"""热键+麦克风转发器: 把 AI Passport 设备变成"无线热键 + 无线麦克风"(声桥 VoiceBridge)。

与 relay.py 的差异(架构见 passport-os/docs/voice-udp-channel.md):
  relay  = 收设备音频 → 火山 ASR → 注入文本(需要 ASR 密钥);
  本程序 = 收设备按键事件 → 注入系统热键(如右 Shift,调起语音输入法);
           收设备音频 → 解码 → 写虚拟声卡(VB-Cable),输入法把它当麦克风。
  不需要任何 ASR 密钥/账号 —— 识别由输入法自己完成。

设备「随身 AI 语音」按住 UP = voice.start + 音频流,松开 = voice.end。
本程序回报 pc.status 音频/热键配置就绪状态，设备据此允许按住说话。

用法:
  python companion/hotkey_forwarder.py                  # 读取配置；默认右Shift + hold
  python companion/hotkey_forwarder.py --mode hold      # 按住=热键按住
  python companion/hotkey_forwarder.py --key f9         # 换热键
  python companion/hotkey_forwarder.py --list-devices   # 列出声卡,找 CABLE
  python companion/hotkey_forwarder.py --no-audio       # 只做热键转发

虚拟声卡(麦克风路由): 需安装 VB-Audio Virtual Cable(https://vb-audio.com/Cable/),
安装后在语音输入法里把麦克风选为 "CABLE Output"。未安装时设备显示通道未就绪。
"""

import argparse
import asyncio
import ctypes
import json
import os
import queue
import socket
import sys
import threading
import time

# GitHub Windows runners and some legacy consoles default to cp1252.  Chinese
# status messages must never crash the forwarding loop or its release tests.
for _stream in (sys.stdout, sys.stderr):
    if getattr(_stream, "encoding", "").lower() not in ("utf-8", "utf8"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 程序"落脚目录": 源码运行=脚本目录; PyInstaller 单文件 exe=exe 所在目录
# (onefile 的 __file__ 指向临时解包目录, 日志/图标/VBAN/配置都必须跟着 exe 走)
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

import adpcm
import deskflow_name
from udp_transport import UdpTransport, UdpError, EVENT_UUID, AUDIO_UUID, LINK_TIMEOUT
from trae_cdp import CdpClient

# ---------------------------------------------------------------------------
# Windows 按键注入(ctypes SendInput, 零第三方依赖)
# ---------------------------------------------------------------------------

VK_SCAN = {
    # name: (VK, 扫描码, extended)。扫描码为 PS/2 set-1。
    "right-shift": (0xA1, 0x36, False),
    "left-shift": (0xA0, 0x2A, False),
    "right-ctrl": (0xA3, 0x1D, True),
    "right-alt": (0xA5, 0x38, True),
    "f6": (0x75, 0x40, False),
    "f9": (0x78, 0x43, False),
    "f10": (0x79, 0x44, False),
}

# 完整键位表:在 VK_SCAN 基础上补全 F1-F12/字母/数字/常用键,支持组合键。
# 组合键写法 "win+h"、"ctrl+shift+space"(修饰键在前,普通键最后)。
_KEY_EXTRA = {
    "left-ctrl": (0xA2, 0x1D, False),
    "left-alt": (0xA4, 0x38, False),
    "left-win": (0x5B, 0x5B, True),
    "right-win": (0x5C, 0x5C, True),
    "caps": (0x14, 0x3A, False),
    "space": (0x20, 0x39, False),
    "enter": (0x0D, 0x1C, False),
    "tab": (0x09, 0x0F, False),
    "backspace": (0x08, 0x0E, False),
    "escape": (0x1B, 0x01, False),
}
for _i, _scan in enumerate([0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40,
                            0x41, 0x42, 0x43, 0x44, 0x57, 0x58]):
    _KEY_EXTRA[f"f{_i + 1}"] = (0x70 + _i, _scan, False)
for _ch, _scan in zip("qwertyuiopasdfghjklzxcvbnm",
                      [0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17,
                       0x18, 0x19, 0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23,
                       0x24, 0x25, 0x26, 0x2C, 0x2D, 0x2E, 0x2F, 0x30,
                       0x31, 0x32]):          # QWERTYUIOP ASDFGHJKL ZXCVBNM
    _KEY_EXTRA[_ch] = (0x41 + (ord(_ch) - 97), _scan, False)   # VK 'A'=0x41
for _i in range(10):
    _d = (_i + 1) % 10                         # '1','2',...,'9','0'
    _KEY_EXTRA[str(_d)] = (0x30 + _d, 0x02 + _i, False)
KEY_MAP = {**VK_SCAN, **_KEY_EXTRA}

# 组合键里的修饰键别名("win+h" 的 win = left-win)
MODIFIER_ALIASES = {"ctrl": "left-ctrl", "alt": "left-alt",
                    "shift": "left-shift", "win": "left-win"}
_MODIFIERS = {"left-ctrl", "right-ctrl", "left-alt", "right-alt",
              "left-shift", "right-shift", "left-win", "right-win"}


def resolve_key_spec(spec):
    """解析热键描述 → [(键名, VK, 扫描码, extended), ...]。

    单键 "right-shift"/"f9"/"h";组合键 "win+h"、"ctrl+shift+space"。
    组合键规则:最后一个必须是普通键,其余都是修饰键。
    """
    parts = [p.strip().lower() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("热键为空")
    keys = []
    for i, part in enumerate(parts):
        name = MODIFIER_ALIASES.get(part, part)
        if name not in KEY_MAP:
            raise ValueError(f"未知键名 '{part}'")
        if i < len(parts) - 1 and name not in _MODIFIERS:
            raise ValueError(f"组合键里 '{part}' 必须是修饰键(ctrl/alt/shift/win),且放在前面")
        keys.append((name,) + KEY_MAP[name])
    return keys


KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_SCANCODE = 0x0008
INPUT_KEYBOARD = 1


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort),
                ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.c_void_p)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_void_p)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]   # 尺寸以 MOUSEINPUT 为准


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def attach_to_default_desktop():
    """将当前线程挂接至用户交互桌面 WinSta0\\Default(穿透沙箱桌面隔离)。"""
    if sys.platform == "win32":
        try:
            h_desk = ctypes.windll.user32.OpenDesktopW("Default", 0, False, 0x01FF)
            if h_desk:
                ctypes.windll.user32.SetThreadDesktop(h_desk)
        except Exception:
            pass


class _KeyWorker:
    def __init__(self):
        self._q = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="key_worker", daemon=True)
        self._thread.start()

    def _run(self):
        attach_to_default_desktop()
        while True:
            fn, args = self._q.get()
            try:
                fn(*args)
            except Exception as e:
                print(f"[key] Worker error: {e}", file=sys.stderr)
            finally:
                self._q.task_done()

    def post(self, fn, *args):
        self._q.put((fn, args))
        self._q.join()


_worker = None


def _get_worker():
    global _worker
    if _worker is None:
        _worker = _KeyWorker()
    return _worker


# 注入模式: False=扫描码事件(默认, 最接近真实键盘); True=纯 VK 事件(备用,
# 某些应用按 e.key/GetKeyState 判键时更吃 VK; 用 --inject-mode vk 切换)
_INJECT_VK_ONLY = False


def _do_send_key(vk, scan, extended, up):
    flags = (0 if _INJECT_VK_ONLY else KEYEVENTF_SCANCODE) | (KEYEVENTF_EXTENDEDKEY if extended else 0) | (KEYEVENTF_KEYUP if up else 0)
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0,
                        dwExtraInfo=None)
    ret = ctypes.windll.user32.SendInput(1, ctypes.byref(inp),
                                         ctypes.sizeof(INPUT))
    if ret != 1:
        # SendInput 异常时降级走 keybd_event
        ctypes.windll.user32.keybd_event(vk & 0xFF, scan & 0xFF, flags, 0)


def _send_key(vk, scan, extended, up):
    _get_worker().post(_do_send_key, vk, scan, extended, up)


class KeyInjector:
    """热键注入器(支持单键及组合键,如 right-shift / win+h / ctrl+shift+space)。

    hold=设备按住UP说话期间热键保持按下,松开时抬起(适配"按住说话"类语音输入法,如讯飞/搜狗长按右Shift);
    tap=开启时点击热键(Down+60ms+Up),松开时再次点击以结束录音提交上屏(适配点击式语音键)。
    """

    def __init__(self, spec, mode):
        self.spec = spec
        self.mode = mode
        self._keys = resolve_key_spec(spec)   # [(键名, vk, scan, ext), ...]
        self._held = False
        self._active = False

    def start(self):
        attach_to_default_desktop()
        if self.mode == "hold":
            if not self._held:
                self._held = True
                for _name, vk, scan, ext in self._keys:
                    _send_key(vk, scan, ext, up=False)
                print(f"[key] {self.spec} 按下(hold, 开启语音输入)")
        else:
            if self._active:
                return
            self._active = True
            for _name, vk, scan, ext in self._keys:
                _send_key(vk, scan, ext, up=False)
            time.sleep(0.06)
            for _name, vk, scan, ext in reversed(self._keys):
                _send_key(vk, scan, ext, up=True)
            print(f"[key] {self.spec} 点击(tap, 开启语音输入)")

    def click(self):
        """发送单次按键点击(Down + 60ms + Up)，用于触发独立按键动作(如回车发送)。"""
        attach_to_default_desktop()
        for _name, vk, scan, ext in self._keys:
            _send_key(vk, scan, ext, up=False)
        time.sleep(0.06)
        for _name, vk, scan, ext in reversed(self._keys):
            _send_key(vk, scan, ext, up=True)
        print(f"[key] {self.spec} 点击(执行发送/确认)")

    def stop(self):
        attach_to_default_desktop()
        if self.mode == "hold" and self._held:
            self._held = False
            for _name, vk, scan, ext in reversed(self._keys):
                _send_key(vk, scan, ext, up=True)
            print(f"[key] {self.spec} 抬起(hold, 结束语音输入)")
        elif self.mode == "tap" and self._active:
            # 满足输入法"按下可开启语音输入，按任意键均可结束"：松开按键时再发一次点击以提交上屏
            self._active = False
            time.sleep(0.08)
            for _name, vk, scan, ext in self._keys:
                _send_key(vk, scan, ext, up=False)
            time.sleep(0.06)
            for _name, vk, scan, ext in reversed(self._keys):
                _send_key(vk, scan, ext, up=True)
            print(f"[key] {self.spec} 再次点击(tap, 结束语音输入)")


# ---------------------------------------------------------------------------
# 音频出口: 解码 ADPCM → 写虚拟声卡(VB-Cable 的 CABLE Input)
# ---------------------------------------------------------------------------

SAMPLE_RATE = 16000
FRAME_BYTES = 3200                      # 1600 样本 × int16
SILENCE = b"\x00" * FRAME_BYTES
ENTER_DEBOUNCE_SECONDS = 0.35


class AudioSink:
    """把设备音频块解码后按实时节奏写进虚拟声卡。

    独立写线程 + 有界队列: 写线程 stream.write 天然按实时节拍消费,
    队列只吸收 UDP 抖动;溢出丢最旧(保延迟,宁丢勿积)。
    """

    def __init__(self, device_substr, blocks_max=5):
        self.enabled = False
        self.device_name = None
        self._q = queue.Queue(maxsize=blocks_max)
        try:
            import sounddevice as sd
        except (ImportError, OSError) as e:
            print(f"[audio] sounddevice 不可用({e}),麦克风通道未就绪",
                  file=sys.stderr)
            return
        outputs = [(i, d["name"]) for i, d in enumerate(sd.query_devices())
                   if d["max_output_channels"] > 0
                   and device_substr.lower() in d["name"].lower()]
        if not outputs:
            print("[audio] 没找到虚拟声卡(含 '%s' 的播放设备)。\n"
                  "  请安装 VB-Audio Virtual Cable: https://vb-audio.com/Cable/\n"
                  "  安装后重新运行本程序,并在语音输入法里把麦克风选为 'CABLE Output'。\n"
                  "  硬件麦克风模式暂不可用。" % device_substr, file=sys.stderr)
            return
        # One Windows device can expose MME, DirectSound and WASAPI endpoints.
        # Try another matching endpoint if the first cannot open at 16 kHz.
        for idx, name in outputs:
            stream = None
            try:
                stream = sd.RawOutputStream(
                    samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                    device=idx, blocksize=0)
                stream.start()
                self._stream = stream
                self.device_name = name
                break
            except Exception as e:
                if stream is not None:
                    stream.close()
                print(f"[audio] 打开 [{idx}] '{name}' 失败: {e}", file=sys.stderr)
        else:
            return
        self.enabled = True
        threading.Thread(target=self._writer, name="audio_writer",
                         daemon=True).start()
        print(f"[audio] 麦克风路由就绪 → '{name}'"
              " (输入法里把麦克风选为对应的 'CABLE Output')")

    @staticmethod
    def _find_output(sd, substr):
        try:
            default_out = sd.default.output[1] if sd.default.output else -1
        except Exception:
            default_out = -1
        found = (None, None)
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] > 0 and substr.lower() in d["name"].lower():
                found = (i, d["name"])
                break
        if found[0] is None:
            return (None, None)
        _ = default_out
        return found

    def write_block(self, adpcm_block):
        """AUDIO 载荷 [seq][0x80]+804B → 解码入队。"""
        if not self.enabled:
            return
        try:
            samples = adpcm.decode_block(adpcm_block)
        except Exception as e:
            print(f"[audio] 解码失败: {e}", file=sys.stderr)
            return
        pcm = bytearray(len(samples) * 2)
        for i, v in enumerate(samples):
            v = max(-32768, min(32767, int(v)))
            pcm[i * 2] = v & 0xFF
            pcm[i * 2 + 1] = (v >> 8) & 0xFF
        try:
            self._q.put_nowait(bytes(pcm))
        except queue.Full:
            try:
                self._q.get_nowait()   # 丢最旧,保延迟
                self._q.task_done()
                self._q.put_nowait(bytes(pcm))
            except queue.Empty:
                pass

    def _writer(self):
        while True:
            queued = True
            try:
                data = self._q.get(timeout=0.2)
            except queue.Empty:
                queued = False
                data = SILENCE         # 空闲补零,维持实时节拍
            try:
                self._stream.write(data)
            except Exception as e:
                self.enabled = False
                print(f"[audio] 写声卡失败: {e}", file=sys.stderr)
                self.clear()
                return
            finally:
                if queued:
                    self._q.task_done()

    def clear(self):
        while True:
            try:
                self._q.get_nowait()
                self._q.task_done()
            except queue.Empty:
                return

    def drain(self, timeout=0.8):
        # Deliver the final buffered syllables before releasing the input-method key.
        deadline = time.monotonic() + timeout
        while self.enabled and self._q.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.01)
        if self._q.unfinished_tasks:
            self.clear()


# ---------------------------------------------------------------------------
# 事件/音频 handler + 主循环
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Agent 直连模式: 自动聚焦目标窗口 + 可选自动回车发送
# (通用: 支持 WorkBuddy / TRAE / 任意程序, 由 voice-config.json 的 target_title 配置)
# ---------------------------------------------------------------------------

def focus_window_by_title(substr, click=None):
    """把标题含 substr 的窗口提到最前(尽力而为)。返回是否找到。

    Windows 对 SetForegroundWindow 有前台锁限制, 这里用 AttachThreadInput
    标准 workaround; 仍受系统策略约束, 失败时回退到仅 ShowWindow。
    click: 可选 (x, y) 绝对像素, 聚焦后点一下以定位输入框。
    """
    if not substr:
        return False
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    substr_l = substr.lower()
    found = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_longlong)

    def enum_cb(hwnd, lparam):
        n = user32.GetWindowTextLengthW(hwnd)
        if n and n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value or ""
            if substr_l in title.lower() and user32.IsWindowVisible(hwnd):
                found.append((hwnd, title))
        return True

    user32.EnumWindows(EnumWindowsProc(enum_cb), 0)
    if not found:
        print(f"[focus] 未找到标题含 '{substr}' 的窗口(跳过聚焦)")
        return False
    hwnd, title = found[0]
    try:
        # 仅在最小化时还原；已可见/最大化的窗口不要 SW_RESTORE，否则会被“还原”成小窗(并丢失输入框焦点)
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)   # SW_RESTORE
        else:
            user32.ShowWindow(hwnd, 5)   # SW_SHOW(保持最大化/原状态)
        fg = user32.GetForegroundWindow()
        if fg:
            fg_thread = user32.GetWindowThreadProcessId(fg, None)
            cur_thread = kernel32.GetCurrentThreadId()
            if fg_thread and fg_thread != cur_thread:
                user32.AttachThreadInput(fg_thread, cur_thread, True)
                user32.SetForegroundWindow(hwnd)
                user32.AttachThreadInput(fg_thread, cur_thread, False)
            else:
                user32.SetForegroundWindow(hwnd)
        else:
            user32.SetForegroundWindow(hwnd)
    except Exception as e:
        print(f"[focus] 聚焦异常(忽略): {e}")
    # 把光标塞进目标窗口的输入框(Edit/Document)，否则 WeType 无处打字
    focused_box = _focus_input_box(hwnd)
    if click:
        try:
            x, y = click
            time.sleep(0.15)
            w = user32.GetSystemMetrics(0)
            h = user32.GetSystemMetrics(1)
            mi = MOUSEINPUT(dx=int(x * 65535 / w), dy=int(y * 65535 / h),
                            mouseData=0,
                            dwFlags=0x8000 | 0x0001 | 0x0002 | 0x0004,
                            time=0, dwExtraInfo=None)
            inp = INPUT(type=1)
            inp.mi = mi
            ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            print(f"[focus] 已按 focus_click 点击坐标 ({x},{y})")
        except Exception as e:
            print(f"[focus] 点击坐标失败(忽略): {e}")
    if focused_box:
        print(f"[focus] 已聚焦窗口并定位输入框: {title!r}")
    elif not click:
        print(f"[focus] 已聚焦窗口: {title!r} (未自动定位输入框;若文字没进框,用 focus_click 指定坐标或反馈给我)")
    else:
        print(f"[focus] 已聚焦窗口: {title!r}")
    return True


def _focus_input_box(hwnd):
    """尽量把光标放进目标窗口的可编辑输入框(Edit / Document)。失败静默返回 False。

    现代聊天/IDE 多为 Electron/Chromium(UIMonitor 后端)，pywinauto 仅作尽力而为；
    若自动定位失败，可改用配置里的 focus_click 指定输入框屏幕坐标。
    """
    try:
        import pywinauto
        from pywinauto.application import Application
    except Exception:
        return False
    try:
        try:
            app = Application(backend="uia").connect(handle=hwnd)
        except Exception:
            app = Application().connect(handle=hwnd)
        dlg = app.window(handle=hwnd)
        for cls in ("Edit", "Document"):
            try:
                ctrls = dlg.descendants(control_type=cls)
            except Exception:
                ctrls = []
            for c in ctrls:
                try:
                    if c.is_editable() if hasattr(c, "is_editable") else True:
                        c.set_focus()
                        return True
                except Exception:
                    continue
    except Exception:
        pass
    return False


def mouse_click(abs_x, abs_y):
    """在屏幕绝对坐标 (abs_x, abs_y) 模拟一次左键点击(移动→按下→抬起)。"""
    user32 = ctypes.windll.user32
    w = user32.GetSystemMetrics(0)
    h = user32.GetSystemMetrics(1)
    dx = int(abs_x * 65535 / w)
    dy = int(abs_y * 65535 / h)
    for flags, delay in ((0x0001, 0), (0x0002, 0.06), (0x0004, 0)):  # MOVE,DOWN,UP
        mi = MOUSEINPUT(dx=dx, dy=dy, mouseData=0, dwFlags=flags,
                        time=0, dwExtraInfo=None)
        inp = INPUT(type=1)
        inp.mi = mi
        ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        if delay:
            time.sleep(delay)


def get_window_text(hwnd):
    """返回指定窗口的标题文本(失败返回 "")。"""
    user32 = ctypes.windll.user32
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value or ""


def get_foreground_window_title():
    """返回当前前台窗口的 (hwnd, 标题)。"""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return (None, "")
    return (hwnd, get_window_text(hwnd))


def _proc_name_for_pid(pid):
    """返回 pid 对应的进程 exe 完整路径(失败返回 "")。"""
    kernel32 = ctypes.windll.kernel32
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFO
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        ln = ctypes.c_uint32(512)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(ln)):
            return buf.value or ""
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(h)
    return ""


def get_foreground_process_name():
    """返回前台窗口所属进程的完整 exe 路径(失败返回 "")。

    为什么需要: TRAE 主窗口标题是 <工作区文件夹名> [管理员](如 'Agent [管理员]'),
    根本不含 'Trae' 字样 —— 只按标题匹配会把 TRAE 主窗口误判成"非已配置 Agent"
    而切到旁边那个标题带 Trae 的悬浮小窗, 导致语音键永远注入不到真正的工作台。
    改用进程名(Trae CN.exe)匹配与标题无关, 彻底根治。
    """
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    pid = ctypes.c_uint32(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return _proc_name_for_pid(pid.value)


def _hwnd_exe_path(hwnd):
    """返回指定窗口所属进程的 exe 完整路径(失败返回 "")。

    版本感知热键要用: 焦点找回场景下前台可能是抢焦点者, 必须取
    目标 Agent 自己窗口的 exe, 而非总是取前台窗口。
    """
    try:
        user32 = ctypes.windll.user32
        pid = ctypes.c_uint32(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return _proc_name_for_pid(pid.value)
    except Exception:
        return ""


def _file_version(path):
    """读 exe 文件版本 → (major, minor, patch, build); 失败/无版本资源返回 ()。"""
    try:
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ()
        data = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, data):
            return ()
        lp = ctypes.c_void_p(0)
        ln = ctypes.c_uint(0)
        if not ver.VerQueryValueW(data, "\\", ctypes.byref(lp), ctypes.byref(ln)):
            return ()
        if not lp or ln.value < 13 * 4:  # VS_FIXEDFILEINFO 至少 13 个 DWORD
            return ()
        # 布局: [0]签名 [1]结构版本 [2]FileVersionMS [3]FileVersionLS ...
        ms = ctypes.c_uint.from_address(lp.value + 8).value
        ls = ctypes.c_uint.from_address(lp.value + 12).value
        return (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:
        return ()


def _parse_version(text):
    """'5.8.3' → (5, 8, 3, 0); 解析失败返回 ()。"""
    parts = []
    for piece in str(text or "").replace("-", ".").replace("+", ".").split("."):
        if piece.isdigit():
            parts.append(int(piece))
        elif parts:
            break
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


# 内置"已知应用的语音热键版本规则"(按 exe 文件名小写匹配)。
# 背景: WorkBuddy 5.8.3 把「语音录音开关」默认热键从 ctrl+d(点击 toggle)
# 改成 **长按 Alt**(渲染层注册表 {"id":"toggle-voice-recording",
# "defaultWin":"Alt","voiceModifierOnly":true}; 设置页显示"长按 Alt";
# 实测短 tap 不触发, 须按住保持)。
# 原则(2026-10-16 拍板): 兼容性由转发器做, 不要求用户去应用里改热键。
# 用户在应用里显式改过热键的, 在 voice-config.json 该应用条目加
# "voice_key_rules": [] 即可关闭内置适配、回落到 voice_key。
BUILTIN_VOICE_KEY_RULES = {
    "workbuddy.exe": [
        {"since": "5.8.3", "key": "alt", "mode": "hold"},
    ],
}


def make_console_unfocusable():
    """把本程序控制台窗口设为 NOACTIVATE 并隐藏, 使其永远无法抢前台焦点。

    实测痛点: 控制台窗口(即使最小化)反复成为前台窗口, 抢走 TRAE 的焦点
    导致注入的语音快捷键落空。隐藏 + NOACTIVATE 双保险后它彻底出局;
    日志已全部写入 forwarder.log, 停止请用托盘退出或桌面快捷方式。
    """
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = kernel32.GetConsoleWindow()
        if not hwnd:
            return
        GWL_EXSTYLE = -20
        WS_EX_NOACTIVATE = 0x08000000
        WS_EX_TOOLWINDOW = 0x00000080
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE,
                              style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        SW_HIDE = 0
        user32.ShowWindow(hwnd, SW_HIDE)
        print("[win] 控制台已隐藏并设为不可抢焦点; 日志见 forwarder.log")
    except Exception as e:
        print(f"[win] 控制台隐藏失败: {e}")


def find_topmost_app_window(title_contains_list):
    """按 Z 序从顶到底枚举可见窗口, 返回第一个标题含任一子串的 (hwnd, 标题)。

    子串匹配不区分大小写。用于"前台不是已配置 Agent 时自动找回 Agent 窗口"。
    """
    user32 = ctypes.windll.user32
    needles = [(s or "").lower() for s in title_contains_list if s]
    if not needles:
        return (None, "")
    result = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value or ""
        tl = title.lower()
        if any(nd in tl for nd in needles):
            result.append((hwnd, title))
            return False  # 找到最顶部的就停
        # 标题不含关键词时, 再按进程名匹配(TRAE 主窗口标题是工作区名, 不含 'Trae')
        pid = ctypes.c_uint32(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = _proc_name_for_pid(pid.value).lower()
        if exe and any(nd in exe for nd in needles):
            result.append((hwnd, title))
            return False
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), None)
    if result:
        return result[0]
    return (None, "")


def _window_process_name(hwnd):
    """返回指定窗口所属进程的 exe 完整路径(失败返回 "")。"""
    pid = ctypes.c_uint32(0)
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return _proc_name_for_pid(pid.value)


def find_app_windows(title_contains_list):
    """枚举所有匹配(标题或进程名子串)的可见顶层窗口, 按屏幕面积从大到小返回。

    为什么按面积排序而不是 Z 序: TRAE 有个标题带 'Trae' 的悬浮小按钮窗,
    Z 序可能排在工作台之前, 按 Z 序找回会抓错窗口(踩过)。主工作台窗口
    几乎总是面积最大的 —— 这是比 Z 序稳得多的启发式。
    """
    user32 = ctypes.windll.user32
    needles = [(s or "").lower() for s in title_contains_list if s]
    if not needles:
        return []

    class _RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    result = []  # (area, hwnd, title)
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1) if n > 0 else None
        title = buf.value if buf else ""
        tl = (title or "").lower()
        exe = _window_process_name(hwnd).lower()
        if not any(nd in tl or nd in exe for nd in needles):
            return True
        r = _RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
        if area <= 0:  # 排除隐形/零面积窗
            return True
        result.append((area, hwnd, title))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), None)
    result.sort(key=lambda t: t[0], reverse=True)
    return [(h, t) for (_a, h, t) in result]


def switch_to_window(hwnd):
    """把指定窗口拉到前台并激活。优先 SwitchToThisWindow, 失败回落 SetForegroundWindow。

    返回是否确认成功。注意前台切换是异步生效的 —— 立即查 GetForegroundWindow
    常因竞态误报失败(2026-10-15 干跑实测), 故先小等再核验, 未成再重试一次。
    """
    user32 = ctypes.windll.user32
    try:
        user32.SwitchToThisWindow(hwnd, True)
    except Exception:
        pass
    for _ in range(2):
        for _ in range(8):  # 最多等 ~0.4s 让切换落地
            if user32.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.05)
        if user32.GetForegroundWindow() != hwnd:
            user32.SetForegroundWindow(hwnd)
    return user32.GetForegroundWindow() == hwnd


# ---------------------------------------------------------------------------
# 跨机直通触发(A↔B 通道, 2026-10-27 联调事件簿 §11.3)
# 报文 = [0x21][UTF-8 JSON 行][4B FNV-1a 令牌尾], 契约与 udp_transport 的设备
# 通道同构; 端口 33334 独立于设备通道(33333)与 VBAN(6980)。B 机侧解析器见
# btrigger_daemon.py —— 改一侧必须同步另一侧。
# ---------------------------------------------------------------------------

CROSS_EVT_TYPE = 0x21
CROSS_TRIGGER_PORT = 33334


def _fnv1a4(token):
    """令牌字符串 → 4 字节校验尾(FNV-1a 32bit, 与 udp_transport 同构)。"""
    h = 0x811C9DC5
    for ch in str(token).encode("utf-8"):
        h ^= ch
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h.to_bytes(4, "little")


class CrossTriggerSender:
    """把触发事件直通给 B 机助手(纯 UDP, 发后即忘; 失败静默限频告警)。"""

    def __init__(self, target, port, token=""):
        self.target = str(target).strip()
        self.port = int(port) if port else CROSS_TRIGGER_PORT
        self._tail = _fnv1a4(token) if str(token or "").strip() else b""
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._fail_ts = 0.0

    def send(self, event):
        """event: dict(如 {"event":"voice_key","phase":"start"})。"""
        try:
            pkt = (bytes((CROSS_EVT_TYPE,))
                   + json.dumps(event, separators=(",", ":")).encode("utf-8")
                   + self._tail)
            self._sock.sendto(pkt, (self.target, self.port))
            return True
        except OSError as e:
            now = time.monotonic()
            if now - self._fail_ts > 30:
                self._fail_ts = now
                print(f"[cross] 直通发送失败({self.target}:{self.port}): {e}",
                      file=sys.stderr)
            return False


class Forwarder:
    def __init__(self, args):
        self.args = args
        self.injector = KeyInjector(args.key, args.mode)
        self.trigger_mode = str(getattr(args, "trigger_mode", "mic") or "mic")
        self.apps = list(getattr(args, "apps", None) or [])
        self.send_key = str(getattr(args, "send_key", "enter") or "enter")
        self.stop_on_release = bool(getattr(args, "stop_on_release", True))
        # 路线A·全局键兜底(v0.4.8): 前台不属于任何已启用应用时, 注入一个系统级
        # 语音键(默认 ctrl+win = 微信4.1.8+ 全局语音转文字), 让"没配键"的软件
        # 也能用。默认开; enabled=false 则退回旧的"确定性找回"行为。
        fb = getattr(args, "voice_fallback", None) or {}
        self.voice_fallback_enabled = bool(fb.get("enabled", True)) if isinstance(fb, dict) else True
        self.voice_fallback_key = str((fb.get("key") or "ctrl+win") if isinstance(fb, dict) else "ctrl+win")
        self.voice_fallback_mode = str((fb.get("mode") or "hold") if isinstance(fb, dict) else "hold")
        # 兜底引擎(v0.4.9): doubao/wechat/winh。选引擎时兜底键与 mode 自动对齐。
        # 老配置没有 engine 字段 → 按现有 key 反推, 避免"显示豆包却注入微信键"。
        _eng = str((fb.get("engine") or "") if isinstance(fb, dict) else "")
        if _eng not in ("doubao", "wechat", "winh"):
            # v0.4.23: 豆包内置空格语音(space) + 兼容老配置自定义键(ctrl+m)
            _eng = ("wechat" if self.voice_fallback_key == "ctrl+win"
                    else "winh" if self.voice_fallback_key == "win+h"
                    else "doubao" if self.voice_fallback_key in ("space", "ctrl+m")
                    else "wechat")
        self.voice_engine = _eng
        # 检测配对结果缓存: 托盘右键时若未检测过则惰性跑一次, 之后靠"检测配对"刷新。
        # 不放在启动路径上 —— 进程枚举有开销且不能拖慢设备监听。
        self._pair_results = None
        self._pair_guides = []  # [(name, setup_url)] 待配软件引导项, 供菜单索引
        # 勾选栏状态: name -> enabled。缺省视为启用(向后兼容老配置没有 enabled 字段)。
        self._app_enabled = {}
        for a in self.apps:
            if isinstance(a, dict):
                nm = str(a.get("name") or a.get("title_contains") or "")
                if nm:
                    self._app_enabled[nm] = bool(a.get("enabled", True))
        # 开录因勾选栏禁用而跳过时置 True, 停录成对跳过并复位(v0.4.8.1)。
        self._disabled_skipped = False
        # 跨机触发(方案a·跟随 DeskFlow 焦点, 2026-10-28 重构): 事件去向不再由
        # 人工配置/托盘配对决定, 而是跟随 DeskFlow 当前焦点屏幕 —— 人坐在哪台
        # 电脑前(DeskFlow 键鼠切到哪台屏), 设备语音就落到哪台机: 焦点在本机 →
        # 本机注入; 焦点在客户机 → UDP 直通该机助手(btrigger)本地注入。
        # sender 常驻但 dormant: target 每次发送前按焦点热改(send() 每包读
        # self.target)。DeskFlow 未跑/焦点机不在线 → 一律兜底本机注入
        # (铁律: 本地永远可用)。不再有「跨机独占本机」的互斥模式。
        xt = getattr(args, "cross_trigger", None) or {}
        self._cross_token = str((xt or {}).get("token") or "")
        self._cross_port = int((xt or {}).get("port") or CROSS_TRIGGER_PORT)
        # 屏幕名 → 目标 的别名表(2026-11-30 客服机事故兜底):
        #   DeskFlow 的"屏幕名"与 Windows"计算机名"不一致时, 既可能 B 机旧版
        #   (不宣告屏幕名), 也可能 B 机读不到 DeskFlow 配置(读不到 screen 字段)。
        #   这两种情况都只能靠人配一次别名:
        #     "cross_trigger": {"screen_map": {"guestservis": "192.168.110.68"}}
        #   值可以是 IP, 也可以是计算机名。留空则该功能关闭。
        self._screen_map = {}
        _sm = (xt or {}).get("screen_map")
        if isinstance(_sm, dict):
            for k, v in _sm.items():
                k = str(k or "").strip().lower()
                v = str(v or "").strip()
                if k and v:
                    self._screen_map[k] = v
        self.cross = CrossTriggerSender("", self._cross_port, self._cross_token)
        # 本机有两个名字(v0.4.7), 严禁混用:
        #   host   = Windows 计算机名(官方显示名, `hostname` 可查);
        #   screen = DeskFlow 屏幕名(别名, 焦点日志里只可能是这个)。
        # 2026-11-30 事故: 本机判定原来只比 host, 屏幕名≠计算机名时鼠标切回本机
        # 会被误判成"焦点机不在线"(功能侥幸靠兜底, 日志一直报错); 反过来若局域网
        # 里有同名机, 还会把按键投错电脑。两个名字都当本机才安全。
        self.local_screen = deskflow_name.local_screen_name()
        self.focus_screen = socket.gethostname()  # 初始假定在本机, 随后被日志纠偏
        # 跨网模式(2026-10-14): 穿透隧道公网地址(host:port) + 配对令牌。
        # remote_endpoint 非空时, device.hello 后自动推送 cfg.udp 存进设备 NVS。
        self.remote_endpoint = str(getattr(args, "remote_endpoint", "") or "").strip()
        self.pair_token = str(getattr(args, "pair_token", "") or "").strip()
        self._transport = None
        self.enter_injector = KeyInjector(self.send_key, "tap")
        self.sink = None if args.no_audio else AudioSink(args.output_substr)
        self.audio_blocks = 0
        self.active = False
        self.last_audio_at = 0.0
        self.last_seq = None
        self.last_enter_at = float("-inf")
        self.target_title = str(getattr(args, "target_title", "") or "")
        self.auto_enter = bool(getattr(args, "auto_enter", False))
        self.focus_click = getattr(args, "focus_click", None)
        # CDP(TRAE 等 Chromium webview 专用): 找配置了 cdp_port 的 app
        self.cdp_port = 0
        self.cdp_app = None
        for a in self.apps:
            if a.get("cdp_port"):
                self.cdp_port = int(a["cdp_port"])
                self.cdp_app = a
                break
        self.cdp = CdpClient(self.cdp_port or 9222)
        self._cdp_active = False  # CDP 是否正在录音(松手停录要走 CDP 完成)
        self.loop = None
        # 跨机自动发现(A 机侧): 监听各机 beacon, 维护 discovered(host→ip 表)
        self.discovered = {}
        self._beacon_stop = None
        _dp = int(getattr(args, "b_discover_port", 0) or 0)
        if _dp > 0:
            _start_beacon_listener(self, _dp)
        # 方案a: 跟随 DeskFlow 焦点(日志尾随), 决定触发去向
        _start_deskflow_watch(self)
        # 焦点观察器(2026-10-15 治本): 持续记录"用户最近一次所在前台的 Agent
        # 窗口"。按键瞬间"前台是谁"不可信(用户在开发任何东西时焦点随时会被
        # 终端/浏览器/被开发程序抢走), 找回目标必须以此为锚, 而非碰运气的前台。
        self._last_agent_hwnd = None
        self._last_agent_app = None

    def pc_status(self):
        return {"type": "pc.status", "audioReady": bool(self.sink and self.sink.enabled),
                "hotkeyReady": bool(self.injector._keys)}

    def finish(self, drain=False):
        self.active = False
        try:
            if self.sink:
                if drain:
                    self.sink.drain()
                else:
                    self.sink.clear()
        finally:
            self.injector.stop()
            # 长按型语音键(WorkBuddy 5.8.3 "长按 Alt")兜底: 断链/音频超时
            # 时若还按着, 必须抬起, 否则 Alt 卡死会干扰用户一切组合键。
            try:
                self._release_held_voice_key("链路复位")
            except Exception:
                pass

    def check_health(self, now=None):
        now = time.monotonic() if now is None else now
        # PING can remain alive when voice.end is lost. Audio silence timeout,
        # independent of link heartbeat, ensures a held key still gets released.
        if self.active and (now - self.last_audio_at > 2.5 or
                            (self.sink is not None and not self.sink.enabled)):
            print("[link] 语音通道中断，停止传音并释放快捷键")
            self.finish()

    def _match_app(self, title, exe=""):
        """按窗口标题子串 或 进程 exe 名子串 匹配已配置的 Agent。

        exe 匹配是 2026-10-14 的关键修复: TRAE 主窗口标题=<工作区名> [管理员],
        不含 'Trae', 只有进程名 'Trae CN.exe' 才稳。故 title_contains 与
        exe_contains 任一命中即算匹配。
        """
        tl = (title or "").lower()
        el = (exe or "").lower()
        for app in self.apps:
            # title_contains / exe_contains / exe_aliases 任一命中
            # (QQ 真机进程可能是 QQ.exe 而非 QQNT.exe, 与 B 机 app_needles 同构)
            needles = [str(app.get(k) or "").lower()
                       for k in ("title_contains", "exe_contains")]
            needles += [str(x).lower() for x in (app.get("exe_aliases") or [])]
            if any(nd and nd in (tl or el) for nd in needles):
                return app
        return None

    def _exe_version(self, exe_path):
        """带缓存的 exe 版本查询(同一 exe 只读一次文件)。"""
        if not exe_path:
            return ()
        cache = getattr(self, "_ver_cache", None)
        if cache is None:
            cache = self._ver_cache = {}
        v = cache.get(exe_path)
        if v is None:
            v = _file_version(exe_path)
            cache[exe_path] = v
        return v

    @staticmethod
    def _match_voice_rule(app, exe_path, ver):
        """按 exe 版本匹配该应用的语音热键规则; 无规则返回 None。

        优先级: 配置显式 voice_key_rules > 内置 BUILTIN_VOICE_KEY_RULES。
        版本读不到(ver 为空)→ 不猜, 返回 None(回落 voice_key)。
        """
        rules = app.get("voice_key_rules")
        if rules is None:
            name = (exe_path or "").replace("/", "\\").rsplit("\\", 1)[-1].lower()
            rules = BUILTIN_VOICE_KEY_RULES.get(name)
        if not rules:
            return None
        best, best_since = None, ()
        for r in rules:
            since = _parse_version(r.get("since", "0"))
            if ver and ver >= since and since >= best_since:
                best, best_since = r, since
        return best

    def _resolve_voice_key(self, app, exe_path=""):
        """解析该应用当前生效的语音热键(版本感知, 2026-10-16)。"""
        if not app:
            return None
        rule = self._match_voice_rule(app, exe_path, self._exe_version(exe_path))
        if rule:
            return rule.get("key") or app.get("voice_key")
        return app.get("voice_key")

    def _resolve_voice_key_mode(self, app, exe_path=""):
        """解析语音键手势: 'tap'=点击式 toggle; 'hold'=长按(开录按下保持,停录抬起)。

        WorkBuddy 5.8.3 起「语音录音开关」显示为"长按 Alt", 短 tap 不触发,
        故内置规则带 mode=hold —— 恰与设备"按住 UP 说话"的语义天然对齐。
        """
        if not app:
            return "tap"
        m = app.get("voice_key_mode")
        if m:
            return m
        rule = self._match_voice_rule(app, exe_path, self._exe_version(exe_path))
        return (rule or {}).get("mode") or "tap"

    def _tap_key(self, spec, label):
        """向当前前台窗口注入一次完整按键点击, 用于触发/切换快捷键。

        时序模拟真人节奏(重要): 修饰键↓ → 30ms → 主键↓ → 80ms → 主键↑ → 30ms → 修饰键↑。
        Alt 组合键在 Chromium/Electron 里有菜单模式特殊处理, 修饰键与主键之间
        零间隔的合成序列可能被吞掉(实测 TRAE Alt+V 手动可触发、机器注入失效)。
        """
        try:
            keys = resolve_key_spec(spec)
        except ValueError as e:
            print(f"[key] 解析失败 {spec!r}: {e}")
            return False
        attach_to_default_desktop()
        mods, last = keys[:-1], keys[-1]
        for _name, vk, scan, ext in mods:
            _send_key(vk, scan, ext, up=False)
            time.sleep(0.03)
        _send_key(last[1], last[2], last[3], up=False)
        time.sleep(0.08)
        _send_key(last[1], last[2], last[3], up=True)
        time.sleep(0.03)
        for _name, vk, scan, ext in reversed(mods):
            _send_key(vk, scan, ext, up=True)
        mode_note = " (vk模式)" if _INJECT_VK_ONLY else ""
        print(f"[key] 注入 {spec}{mode_note}  ({label})")
        return True

    def _release_should_stop(self):
        """UP 松开时是否应注入停录动作。

        优先: 若当前是 CDP 录音中(如 TRAE), 松手必须停录(点 ✓ 完成), 与前台
        窗口无关 —— CDP 路线本就不依赖焦点。
        否则: per-app 覆盖优先(apps[].stop_on_release), 再回落全局。
        注意 exe 匹配(TRAE 标题不含 'Trae', 只有进程名 'Trae CN.exe' 才稳)。
        """
        if getattr(self, "_cdp_active", False):
            return True
        hwnd, title = get_foreground_window_title()
        exe = get_foreground_process_name() if hwnd else ""
        app = self._match_app(title, exe) if hwnd else None
        if app and isinstance(app.get("stop_on_release"), bool):
            return app["stop_on_release"]
        return self.stop_on_release

    def _schedule_cdp(self, action):
        """把 CDP 语音动作丢进事件循环异步跑(CDP 是 async 客户端)。

        返回 True=已调度; False=事件循环未就绪(由调用方回退键盘注入)。
        """
        if self.loop is None:
            print("[cdp] 事件循环未就绪, 回退键盘注入")
            return False
        asyncio.ensure_future(self._trae_voice(action), loop=self.loop)
        return True

    async def _trae_voice(self, action):
        """CDP 路线: 点 TRAE 聊天框麦克风(开录)/完成(停录并转写), 不碰焦点。

        实测(2026-10-14): button.rtcVoicePluginButton=麦克风开录;
        button.rtcVoiceToolbarBtnFinish=录音工具栏 "✓ 完成"(转写落进输入框)。
        """
        on = action.startswith("开始")
        try:
            ok = await self.cdp.ensure()
            if not ok:
                print("[cdp] TRAE 未以调试端口启动 → 回退键盘注入(请用桌面"
                      "「启动TRAE(调试端口).cmd」打开 TRAE 以启用 CDP)")
                self._cdp_keyboard_fallback(action)
                return
            try:
                await self.cdp._cmd("Page.bringToFront", {})
            except Exception:
                pass
            if on:
                res = await self.cdp.voice_start()
                self._cdp_active = bool(res.get("ok"))
                if res.get("ok"):
                    print("[cdp] TRAE 语音: 已点麦克风 button.rtcVoicePluginButton"
                          " → 开始录音")
                else:
                    print(f"[cdp] TRAE 麦克风未点成功: {res}; 回退键盘注入")
                    self._cdp_keyboard_fallback(action)
            else:
                res = await self.cdp.voice_finish()
                self._cdp_active = False
                if res.get("ok"):
                    print("[cdp] TRAE 语音: 已点 ✓ 完成 rtcVoiceToolbarBtnFinish"
                          " → 停止录音并转写进输入框")
                else:
                    # 不在录音时会找不到完成键; 这里不回落键盘(否则又重新开录)
                    print(f"[cdp] TRAE 完成键未点成功(可能本就没在录): {res}")
            st = await self.cdp.state()
            print(f"[cdp] 状态: {st}")
        except Exception as e:
            print(f"[cdp] 异常: {e}")

    def _cdp_keyboard_fallback(self, action):
        """CDP 不可用/找不到麦克风时, 回退到键盘注入。

        复用与主路径完全相同的确定性找回(_recover_agent): 前台被抢焦点时
        切回用户最近在用的 Agent 窗口 + UIA 恢复输入框焦点, 再注入快捷键;
        用户本来就在 Agent 里时不动焦点(手动点进输入框的场景)。
        """
        app = self.cdp_app
        if not (app and (app.get("voice_key")
                         or app.get("voice_key_rules") is not None)):
            return
        try:
            hwnd, title = get_foreground_window_title()
            exe = get_foreground_process_name() if hwnd else ""
            matched = self._match_app(title, exe) if hwnd else None
            if not (hwnd and matched):
                hwnd, title = self._recover_agent(app)
                if not hwnd:
                    print("[cdp] 回退注入失败: 找不回 Agent 窗口")
                    return
                exe = _hwnd_exe_path(hwnd)  # 用找回窗口自己的 exe 判版本
            elif matched is not app:
                exe = ""  # 前台是别的 Agent, 别拿它的 exe 判版本
            vk = self._resolve_voice_key(app, exe or "")
            if not vk:
                print("[cdp] 回退注入失败: 无生效语音热键")
                return
            self._tap_key(vk, action)
            print(f"[cdp] 已回退键盘注入 {vk}")
        except Exception as e:
            print(f"[cdp] 回退键盘注入失败: {e}")

    def _recover_agent(self, app):
        """确定性找回目标 Agent 窗口并恢复其输入框焦点(治本路径, 不依赖 CDP)。

        顺序(2026-10-15 重构):
          ① 焦点观察器记下的"用户最近所在的 Agent 窗口"(校验窗口仍存活且
             进程仍匹配) —— 焦点被任何程序抢走都能找对家;
          ② 否则按面积选该 Agent 最大的窗口(避开悬浮球小窗陷阱);
          ③ 切前台 + UIA 把光标塞回输入框(窗口级聚焦不够, TRAE 的 Alt+V
             只认输入框聚焦)。
        返回 (hwnd, title), 找不到返回 (None, "")。
        """
        user32 = ctypes.windll.user32
        hwnd = None
        last = getattr(self, "_last_agent_hwnd", None)
        if last and user32.IsWindow(last):
            tl = (get_window_text(last) or "").lower()
            el = (_window_process_name(last) or "").lower()
            nds = [(app.get("title_contains") or "").lower(),
                   (app.get("exe_contains") or "").lower()]
            nds += [str(x).lower() for x in (app.get("exe_aliases") or [])]
            nds = [n for n in nds if n]
            if nds and any(n in tl or n in el for n in nds):
                hwnd = last
        if hwnd is None:
            wins = find_app_windows([app.get("title_contains"),
                                     app.get("exe_contains")]
                                    + list(app.get("exe_aliases") or []))
            if wins:
                hwnd = wins[0][0]
        if not hwnd:
            return (None, "")
        if not switch_to_window(hwnd):
            print("[voice-key] 警告: 切前台未确认成功, 仍尝试注入")
        time.sleep(0.25)  # 等焦点稳定
        t0 = time.monotonic()
        try:
            uia_ok = _focus_input_box(hwnd)
        except Exception:
            uia_ok = False
        print(f"[voice-key] UIA 输入框焦点恢复: "
              f"{'OK' if uia_ok else '失败(继续窗口级注入)'} "
              f"({(time.monotonic() - t0) * 1000:.0f}ms)")
        return (hwnd, get_window_text(hwnd))

    async def _focus_watcher(self):
        """焦点观察器: 每 0.7s 记录最近处于前台的已配置 Agent 窗口。

        治本关键(2026-10-15): 用户在 TRAE 里开发时, 焦点随时会被被跑的任务
        (终端/浏览器/被开发程序自身窗口)抢走。按键时"前台是谁"已不可信;
        以"用户最近一次所在 Agent 窗口"为找回锚点, 才能保证任何场景下
        按设备键 = 对准用户正在用的那个 Agent, 与用户在开发什么无关。
        """
        while True:
            try:
                await asyncio.sleep(0.7)
                hwnd, title = get_foreground_window_title()
                if not hwnd:
                    continue
                exe = get_foreground_process_name()
                app = self._match_app(title, exe)
                if app:
                    self._last_agent_hwnd = hwnd
                    self._last_agent_app = app
            except Exception:
                pass  # 观察器永不因单次异常退出

    def _local_name_set(self):
        """本机全部名字(小写集合): 计算机名 ∪ DeskFlow 屏幕名。

        焦点日志只写屏幕名, 而"是不是本机"必须两个名字都认 —— 只认计算机名会
        把"切回本机"误判成"焦点机不在线", 甚至同名误投(见 __init__ 注释)。
        """
        names = {socket.gethostname().strip().lower()}
        scr = str(getattr(self, "local_screen", "") or "").strip().lower()
        if scr:
            names.add(scr)
        return {n for n in names if n}

    def _route_target(self):
        """方案a: 返回本次触发应去的机器 ip; None = 本机注入。

        依据 fwd.focus_screen(DeskFlow 日志尾随实时维护): 焦点=本机屏幕名
        → None; 焦点=客户机 → 从 beacon 表(discovered, 30s TTL)按名字查 ip;
        查不到 → 兜底 None 走本机。

        🔴 名字匹配必须同时认两个字段(2026-11-30 客服机事故):
          - `screen`: B 机在 DeskFlow 里的**屏幕名**(v0.4.6 起 beacon 携带);
          - `host`:   B 机在 Windows 里的**计算机名**。
        两者只有在"默认配置"下才相等 —— 客服机的屏幕名是 `guestservis`、
        计算机名是 `WIN-20261110IRL`, 于是永远匹配不上, 焦点判定静默失效,
        按键全落在本机, A 机一个字节都不发给别人(抓包三次零个 0x21)。
        联调那台能跑纯属巧合: 它的屏幕名恰好等于计算机名。
        """
        screen = str(getattr(self, "focus_screen", "") or "").strip()
        if not screen or screen.lower() in self._local_name_set():
            return None
        now = time.monotonic()
        cands = []
        online = []
        for ip, info in (self.discovered or {}).items():
            if now - info.get("last", 0) >= 30:
                continue
            host = str(info.get("host") or "").strip()
            scr = str(info.get("screen") or "").strip()
            if host:
                online.append(f"{host}({ip})")
            # 屏幕名优先(它是"人看到的那台机"), 计算机名兜底(旧版 B 没有 screen 字段)
            if screen.lower() not in {s.lower() for s in (scr, host) if s}:
                continue
            # 同一主机可能有多块网卡(有线/热点/VPN)各报一条: 探测通的优先,
            # 其次取最新 beacon。旧版 B 不应答探测(ok=None), 排序结果与旧版一致。
            cands.append((info.get("ok") is True, info.get("last", 0), ip))
        if cands:
            cands.sort(reverse=True)
            return cands[0][2]
        # 兜底1: 用户配的别名表(screen_map: DeskFlow 屏幕名 → IP/计算机名)
        alias = getattr(self, "_screen_map", {}) or {}
        want = str(alias.get(screen.lower()) or "").strip().lower()
        if want:
            for ip, info in (self.discovered or {}).items():
                if now - info.get("last", 0) >= 30:
                    continue
                if want in (ip.lower(), str(info.get("host") or "").strip().lower()):
                    print(f"[route] 焦点机 {screen} 经 screen_map 别名 → {ip} (已发)")
                    return ip
        # 匹配失败 → 静默兜底是最坏的失败方式(用户只看到"没反应")。
        # 这里把"焦点屏幕名"和"在线机的所有名字"一起打出来, 让差异一眼可见。
        print(f"[route] 焦点机 {screen} 不在线(30s 内无 beacon), 兜底本机注入")
        print(f"[route]   本机: {socket.gethostname()} / DeskFlow 屏幕名 "
              f"{str(getattr(self, 'local_screen', '') or '') or '未读到'}")
        if online:
            print(f"[route]   在线条目: {', '.join(online)}")
            print(f"[route]   ⚠ 焦点名与上面任何名字都不一致 = 跨机路由失效的根因"
                  f"(DeskFlow 屏幕名 ≠ Windows 计算机名)。按代价从小到大处理:")
            print(f"[route]     ① 确认 B 机是 v1.0.0(它会宣告 DeskFlow 屏幕名)")
            print(f"[route]     ② 在 voice-config.json 的 cross_trigger.screen_map "
                  f"里加一条别名(只改配置, 不动 DeskFlow)")
            print(f"[route]     ③ 最后才考虑改 B 机 DeskFlow 屏幕名 —— 改了必须同步"
                  f"改服务端布局表, 否则 DeskFlow 自己会连不上")
        return None

    def press_agent_voice_key(self, action):
        """通用 Agent 模式: 向目标 Agent 注入它的语音快捷键(键盘, 非鼠标)。

        用窗口标题/进程 exe 匹配 apps 配置里的 voice_key(如 WorkBuddy=ctrl+d /
        Trae=alt+v); 该键是 toggle 语义(按一次开/再按一次关), 故:
          UP 按下  → 注入一次 = 开始语音(由 Agent 自己录音+转写)
          UP 松开  → 再注入一次 = 停止语音
        AI Passport 的声音已通过 VB-Cable 作为系统默认麦克风送达,
        所以 Agent 录到的就是你说的话。无需任何鼠标坐标/校准。

        目标判定(2026-10-15 治本): 前台是 Agent → 直接注(用户焦点本来就在,
        不动它); 前台被抢(用户在开发任何东西时都会发生) → 焦点观察器锚定
        "用户最近在用的 Agent"确定性找回, 与抢焦点者是谁无关。

        跟随焦点模式(方案a, 2026-10-28): 事件去向由 DeskFlow 当前焦点屏幕
        自动决定 —— 人用 DeskFlow 把键鼠切到哪台电脑, 设备语音就落到哪台机。
        焦点在本机 → 本机注入(铁律: 本地永远可用); 焦点在客户机 → UDP 直通
        该机助手(btrigger)本地注入, 前台判定由它把关。焦点机不在线(30s 内
        无 beacon)或 DeskFlow 未跑 → 兜底本机注入。不再有手动配对/切换,
        也不再有「跨机独占本机」的互斥。
        """
        phase = "stop" if ("停止" in action or "松开" in action) else "start"
        # 开录因勾选栏禁用而静默跳过过 → 停录也跳过(成对), 否则会出现
        # "开录没注入/停录却注入" 把别人的语音键 toggle 成开。与前台无关。
        if phase == "stop" and getattr(self, "_disabled_skipped", False):
            self._disabled_skipped = False
            print("[voice-key] 停录跳过: 开录时命中禁用应用未注入")
            return
        tgt = self._route_target()
        if tgt:
            self.cross.target = tgt  # send() 每包读 self.target, 热改零成本
            ok = self.cross.send({"event": "voice_key", "phase": phase})
            print(f"[route] 焦点 {getattr(self, 'focus_screen', '?')} → "
                  f"直通 {tgt} ({'已发' if ok else '发送失败'})")
            return
        # 本机注入(焦点在本机, 或焦点机不在线兜底)
        # 长按型语音键(WorkBuddy 5.8.3 "长按 Alt"): 停录=抬起即可, 无需找回
        # 窗口 —— 抬键是全局键盘状态, 与前台是谁无关, 抢先处理避免多余动作。
        if getattr(self, "_vk_held", None) and ("停止" in action or "松开" in action):
            self._release_held_voice_key(action)
            return
        hwnd, title = get_foreground_window_title()
        exe = get_foreground_process_name()
        app = self._match_app(title, exe) if hwnd else None
        # 勾选栏禁用(v0.4.8.1 修): 开录命中的应用被禁用 → 静默跳过,
        # 既不注入它的专属键, 也不落入全局键兜底/确定性找回(否则微信这类
        # 认 Ctrl+Win 的应用会被兜底重新唤醒, 等于禁用失效)。停录不在此
        # 拦截 —— 开录正常时停止键必须成对注入, 而开录跳过的情况已由函数
        # 开头的 _disabled_skipped 成对检查处理。
        if app is not None and phase == "start":
            _dn = str(app.get("name") or app.get("title_contains") or "")
            if _dn and self._app_enabled.get(_dn, True) is False:
                self._disabled_skipped = True
                print(f"[voice-key] 前台 {title!r} 命中应用 {_dn!r} "
                      f"但勾选栏已禁用; 静默跳过(不兜底/不找回)")
                return
        fg_app = app  # 前台命中时 app 即它; 找回场景 app 会被换成目标 Agent
        # === CDP 快速路径(可选优化, 非依赖): 直接点麦克风, 不必切窗口/抢焦点 ===
        # 触发条件: ①前台就是配了 cdp_port 的应用; ②上一拍正是 CDP 开录的
        # (保证"松手停录"也走 CDP, 哪怕松手瞬间用户焦点已在别处)。
        # CDP 选页已严格化(只认工作台页), 连不上/连错自动落到下方键盘主路径。
        cdp_app = (app if (app and app.get("cdp_port"))
                   else (self.cdp_app if getattr(self, "_cdp_active", False)
                         else None))
        if self.cdp_port and cdp_app and self._schedule_cdp(action):
            return
        if not app or not app.get("voice_key"):
            thief = exe.rsplit(chr(92), 1)[-1] if exe else "?"
            # v0.4.31 用户拍板: 名单外软件(浏览器/记事本等未适配软件)说话不再
            # 兜底注入、也不做确定性找回 —— 直接静默跳过。名单外不属于本工具
            # 的服务范围, 既不注入全局键让它录音, 也不切回 WorkBuddy 打字。
            # 名单内标了 use_fallback 的软件(微信/豆包无专属键)仍用兜底键,
            # 它们属于服务范围内, 不受此改动影响。
            if not app:
                print(f"[voice-key] 前台 {title!r}(进程 {thief!r}) "
                      f"非名单软件; 静默跳过(不兜底/不找回)")
                return
            # 名单内 use_fallback 软件(微信/豆包): 继续用兜底键注入。
            # 被勾选栏禁用的应用已在上方 start 分支静默跳过, 不会走到这里。
            use_fb = (self.voice_fallback_enabled
                      and bool(app.get("use_fallback")))
            if use_fb:
                # 🔴 每个 app 可自带 fallback_key/fallback_mode(微信 ctrl+win、
                # 豆包 space), 缺省才回落全局 voice_fallback。v0.4.23 把全局
                # 兜底改成豆包 space 后, 微信曾因此注错键 —— 与 B 机
                # resolve_app_injection 同构, 两端都从 app 读自己的键。
                vk_fb = str(app.get("fallback_key")
                            or self.voice_fallback_key)
                md_fb = str(app.get("fallback_mode")
                            or self.voice_fallback_mode)
                if md_fb == "hold":
                    self._press_hold_voice_key(vk_fb, action)
                else:
                    self._tap_key(vk_fb, action)
                print(f"[voice-key] 前台 {title!r} → 兜底键 {vk_fb} "
                      f"({md_fb}, 开录, app 自带={'fallback_key' in app})")
                return
            print(f"[voice-key] 前台 {title!r}(进程 {thief!r}) "
                  f"不是已配置 Agent, 确定性找回...")
            # ① 焦点观察器锚定的"用户最近在用的 Agent"(名单外已在上游静默跳过)
            target = getattr(self, "_last_agent_app", None)
            if target is not None:
                wins = find_app_windows([target.get("title_contains"),
                                         target.get("exe_contains")]
                                        + list(target.get("exe_aliases") or []))
                if not wins:
                    target = None
            # ② 保底: 按配置顺序找第一个有窗口的 Agent
            if target is None:
                for a in (self.apps or []):
                    if a.get("voice_key") and find_app_windows(
                            [a.get("title_contains"), a.get("exe_contains")]
                            + list(a.get("exe_aliases") or [])):
                        target = a
                        break
            if target is None:
                subs = ", ".join(repr(a.get("title_contains")) for a in self.apps)
                print(f"[voice-key] 找不到任何已配置 Agent 窗口"
                      f"(已配置: {subs}); 跳过注入")
                return
            app = target
            hwnd, title = self._recover_agent(app)
            if not hwnd:
                print(f"[voice-key] Agent {app.get('title_contains')!r} "
                      f"窗口找回失败; 跳过注入")
                return
            # 找回的若是 CDP 应用, 仍优先试 CDP 点麦克风(不碰焦点更稳)
            if self.cdp_port and app.get("cdp_port"):
                if self._schedule_cdp(action):
                    return
            print(f"[voice-key] 前台原本是其他窗口(被 {thief!r} 抢焦点), "
                  f"已确定性切回 {title!r}")
            # TRAE 这类 Agent 的语音快捷键可能只监听聊天输入框(webview)内的按键,
            # 光切窗口不够 → 可选 focus_key: 先注入唤起/聚焦聊天框的快捷键
            fk = app.get("focus_key")
            if fk:
                print(f"[voice-key] 先注入聊天聚焦键 {fk}")
                self._tap_key(fk, "聚焦聊天输入框")
                time.sleep(0.35)
        # 版本感知热键(2026-10-16): WorkBuddy 5.8.3+ 默认热键改为单独 alt。
        # 找回场景必须用目标 Agent 自己窗口的 exe 判版本(前台可能是抢焦点者)。
        exe_for_ver = exe if app is fg_app else _hwnd_exe_path(hwnd)
        vk = self._resolve_voice_key(app, exe_for_ver)
        if not vk:
            print(f"[voice-key] Agent {app.get('title_contains')!r} "
                  f"无生效语音热键; 跳过注入")
            return
        mode = self._resolve_voice_key_mode(app, exe_for_ver)
        if mode == "hold":
            self._press_hold_voice_key(vk, action)
            return
        print(f"[voice-key] 前台={title!r} → 注入 {vk}")
        self._tap_key(vk, action)

    def _press_hold_voice_key(self, vk, action):
        """长按型语音键: 开录=按下保持不放, 停录=抬起(见 _release_held_voice_key)。"""
        if "停止" in action or "松开" in action:
            self._release_held_voice_key(action)
            return
        if getattr(self, "_vk_held", None):
            return  # 已按住(漏收停录的兜底), 不重复按下
        keys = resolve_key_spec(vk)
        mods, last = keys[:-1], keys[-1]
        attach_to_default_desktop()
        for _n, v, s, e in mods:
            _send_key(v, s, e, up=False)
            time.sleep(0.03)
        _send_key(last[1], last[2], last[3], up=False)
        self._vk_held = (mods, last, vk)
        print(f"[key] {vk} 按住(长按型语音键, 开录; 设备松手后抬起)")

    def _release_held_voice_key(self, action=""):
        """抬起按住中的长按型语音键。断链/退出时也须调用, 防 Alt 卡死。"""
        held = getattr(self, "_vk_held", None)
        if not held:
            return
        mods, last, vk = held
        attach_to_default_desktop()
        _send_key(last[1], last[2], last[3], up=True)
        for _n, v, s, e in reversed(mods):
            _send_key(v, s, e, up=True)
        self._vk_held = None
        print(f"[key] {vk} 抬起(长按型语音键, {action or '停录'})")

    def on_event(self, payload):
        try:
            ev = json.loads(payload.decode("utf-8").strip())
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        if not isinstance(ev, dict):
            return
        name = ev.get("event", "")
        # v0.4.8.1 诊断: 每条设备事件都留痕, 定位"按键即退出"。
        print(f"[DIAG] on_event: {name} phase={ev.get('phase','')}")
        if name == "voice.start":
            if self.active:
                print("[evt] voice.start 被忽略: active 状态残留(上次 voice.end 未正常收尾), 已强制复位")
                self.active = False
            if self.sink is not None and not self.sink.enabled:
                print("[evt] voice.start 被忽略: 音频桥未启用(sink.enabled=False)")
                return
            print("[evt] 设备开始说话(voice.start)")
            if self.trigger_mode == "mic":
                # 通用 Agent 模式: 注入前台 Agent 的语音快捷键(它自己录音+转写)
                self.press_agent_voice_key("开始语音(UP按下)")
            else:
                # 旧模式: 聚焦目标窗口 + 用右Shift 调起微信输入法(WeType)注入文字
                if self.target_title:
                    focus_window_by_title(self.target_title, self.focus_click)
                self.injector.start()
            self.audio_blocks = 0
            self.last_seq = None
            self.last_audio_at = time.monotonic()
            if self.sink:
                self.sink.clear()
            self.active = True
        elif name == "voice.end":
            print(f"[evt] 设备结束说话(voice.end),收到音频块={self.audio_blocks}")
            if self.trigger_mode == "mic":
                # 停音频; 若配置了 stop_on_release, 再注入一次语音键停录(不发送)。
                # stop_on_release 支持全局或 per-app 覆盖: apps[].stop_on_release 优先。
                self.finish(drain=True)
                if self._release_should_stop():
                    self.press_agent_voice_key("停止语音(UP松开)")
            else:
                self.finish(drain=True)
                if self.auto_enter:
                    time.sleep(0.15)
                    self.enter_injector.click()
                    print("[evt] 自动回车发送(auto_enter)")
        elif name == "device.hello":
            # 心跳降噪(2026-10-15 二机实测反馈): 设备每秒回一个 hello, 逐条打印
            # 会把日志刷成千行噪音。只在线状态变化时记"上线", 其余每 30s 汇总一次。
            now = time.monotonic()
            gap = now - getattr(self, "_last_hello_at", -1e9)
            self._last_hello_at = now
            self._hello_count = getattr(self, "_hello_count", 0) + 1
            if gap > 5.0:
                self._hello_summary_base = self._hello_count
                self._last_hello_summary_at = now
                print("[evt] 设备上线(device.hello)")
            elif now - getattr(self, "_last_hello_summary_at", 0) > 30.0:
                self._last_hello_summary_at = now
                print(f"[evt] 设备在线正常(心跳累计 "
                      f"{self._hello_count - self._hello_summary_base} 次)")
            # 跨网配置推送: 配置了 remote_endpoint(穿透隧道地址)时, 趁设备在线
            # 把 隧道地址+配对令牌 下发存进设备 NVS —— 设备出门后据此直连,
            # 无需任何设备端配置 UI。在家(局域网)模式下此推送无副作用。
            if self.remote_endpoint:
                asyncio.ensure_future(self._push_udp_cfg())
        elif name == "key.action" and ev.get("action") == "enter":
            now = time.monotonic()
            if now - self.last_enter_at < ENTER_DEBOUNCE_SECONDS:
                print("[evt] 忽略重复的下键回车")
                return
            self.last_enter_at = now
            if self.trigger_mode == "mic":
                # 方案a(2026-10-28): 回车与语音键同走焦点路由 —— 焦点在客户机
                # → 直通该机助手; 焦点在本机/兜底 → 本机注入。旧 `cross is not
                # None` 判断在 cross 常驻化后恒真, 曾把本机回车全发去空地址。
                tgt = self._route_target()
                if tgt:
                    self.cross.target = tgt
                    ok = self.cross.send({"event": "enter"})
                    print(f"[route] 焦点 {getattr(self, 'focus_screen', '?')} → "
                          f"回车直通 {tgt} ({'已发' if ok else '发送失败'})")
                    return
                # 治本(2026-10-15): DOWN 发送也必须确定性对准 Agent —— 前台
                # 被抢(用户在开发别的东西)时, 先找回用户最近在用的 Agent 再
                # 发回车, 避免回车打进无关窗口。
                fh, ft = get_foreground_window_title()
                fe = get_foreground_process_name() if fh else ""
                if not (fh and self._match_app(ft, fe)):
                    t_app = getattr(self, "_last_agent_app", None)
                    if t_app is None:
                        for a in (self.apps or []):
                            if a.get("voice_key") and find_app_windows(
                                    [a.get("title_contains"),
                                     a.get("exe_contains")]):
                                t_app = a
                                break
                    if t_app is not None:
                        print("[evt] 下键时前台非 Agent, 确定性找回后发送")
                        self._recover_agent(t_app)
                # 通用模式: 下键=确认发送。若语音.end 丢失导致仍"在录",先兜底停录
                if self.active:
                    print("[evt] 下键对账: 先结束残留录音状态")
                    self.finish(drain=False)
                    self.press_agent_voice_key("停止残留语音")
                self.enter_injector.click()
            else:
                if self.auto_enter:
                    print("[evt] auto_enter 已开启, 下键回车由松手自动发送(忽略本次)")
                    return
                stale_voice = self.active or self.injector._held or self.injector._active
                if stale_voice:
                    print("[evt] 下键对账: 先结束残留语音状态")
                self.finish(drain=False)
                if stale_voice:
                    time.sleep(0.05)
                self.enter_injector.click()
        # status/agent.* 等其余事件与本程序无关,忽略

    def on_audio(self, payload):
        # 载荷 = [seq][0x80] + 804B ADPCM block;去掉 2B 帧头再解码
        # --no-audio 模式下电脑使用自己的麦克风，设备音频包直接丢弃。
        if self.active and len(payload) == 806 and payload[1] == 0x80:
            seq = payload[0]
            if self.last_seq is not None and not 0 < ((seq - self.last_seq) & 255) < 128:
                return
            self.last_seq = seq
            self.last_audio_at = time.monotonic()
            if self.sink is not None:
                self.sink.write_block(payload[2:])
            self.audio_blocks += 1
            if self.audio_blocks == 1:
                print("[audio] 已收到设备首个音频块并写入 VB-Cable")

    async def _push_udp_cfg(self):
        """把 隧道地址+令牌 推给设备存 NVS(cfg.udp 下行, 固件侧同步实现)。"""
        ep = self.remote_endpoint
        host, _, port_s = ep.partition(":")
        if not host:
            return
        port = int(port_s) if port_s.strip().isdigit() else 33333
        msg = {"type": "cfg.udp", "host": host, "port": port}
        if self.pair_token:
            msg["token"] = self.pair_token
        line = (json.dumps(msg) + "\n").encode()
        try:
            await self._transport.write_gatt_char(EVENT_UUID, line)
            print(f"[cfg] 已向设备推送跨网配置: {host}:{port}"
                  f"{', 含配对令牌' if self.pair_token else ''}(存设备 NVS)")
        except Exception as e:
            print(f"[cfg] 跨网配置推送失败(设备下次上线重试): {e}", file=sys.stderr)

    def on_disconnect(self):
        print("[link] 设备断开,热键复位;等待 beacon 自动重连...")
        self.finish()                 # 链路死了热键必须抬起来

    async def run(self):
        self.loop = asyncio.get_event_loop()
        # 焦点观察器(2026-10-15 治本): 持续锚定"用户最近在用的 Agent 窗口",
        # 保证按键找回与"用户此刻在开发什么/焦点被谁抢"完全无关。
        asyncio.ensure_future(self._focus_watcher())
        while True:
            try:
                transport = UdpTransport(port=self.args.port,
                                         device_wait_timeout=10 ** 9,
                                         device_ip=self.args.device_ip,
                                         pair_token=getattr(self, "pair_token", ""),
                                         auto_recover=False)
            except UdpError as e:
                # 端口被占=有残留转发器进程: 精准清理后重绑(不再借道 PowerShell,
                # 那条路在本机挂死过, 见 kill_stale_instances docstring)
                print(f"[guard] UDP {self.args.port} 绑定失败({e}), "
                      f"清理占用端口的残留进程后 3s 重试...")
                try:
                    kill_stale_instances(self.args.port)
                except Exception as ge:
                    print(f"[guard] 清理异常(忽略): {ge}")
                await asyncio.sleep(3)
                continue
            status_task = None
            # 链路断开信号:on_disconnect 由读线程经 call_soon_threadsafe 在
            # 事件循环线程里调用,这里 set asyncio.Event 唤醒下方 wait。
            # 修(2026-09-13):原 `await asyncio.Event().wait()` 等的是永远没人
            # set 的匿名事件 —— 设备静默 6s 判定断开后读线程退出、beacon 照发,
            # 本协程却永远卡死 → forwarder 变成"会发 beacon 但聋了"的僵尸,
            # 再也收不到设备(实测复现)。
            link_down = asyncio.Event()

            def on_disconnect():
                self.on_disconnect()
                link_down.set()

            try:
                await transport.scan_for_device(None, None)
                self._transport = transport
                await transport.connect("udp://",
                                        on_disconnect=on_disconnect)
                await transport.start_notify(EVENT_UUID, self.on_event)
                await transport.start_notify(AUDIO_UUID, self.on_audio)
                print("[link] 就绪: 等待设备按键/音频(设备上打开「AI语音」, "
                      "按住 UP 说话)")

                async def status():
                    last_status = 0.0
                    announced_status = None
                    while True:
                        self.check_health()
                        now = time.monotonic()
                        if now - last_status >= 1.0:
                            last_status = now
                            try:
                                current_status = self.pc_status()
                                await transport.write_gatt_char(EVENT_UUID,
                                    (json.dumps(current_status) + "\n").encode())
                                if current_status != announced_status:
                                    announced_status = current_status
                                    print("[link] PC 就绪状态已发送: "
                                          f"audio={current_status['audioReady']} "
                                          f"hotkey={current_status['hotkeyReady']}")
                            except Exception as e:
                                print(f"[link] PC 状态回报失败: {e}",
                                      file=sys.stderr)
                                self.finish()
                                link_down.set()
                                return
                        await asyncio.sleep(0.2)

                status_task = asyncio.create_task(status())
                await link_down.wait()   # 直到链路断(on_disconnect 已 set)
                link_down.clear()
            except UdpError as e:
                print(f"[link] {e};10s 后重试", file=sys.stderr)
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                return
            finally:
                if status_task:
                    status_task.cancel()
                    try:
                        await status_task
                    except asyncio.CancelledError:
                        pass
                self.finish()
                try:
                    await transport.disconnect()
                except Exception:
                    pass
            await asyncio.sleep(0.5)


def load_local_config():
    """Portable config beside the executable/source; never needs the ASR GUI.

    加载优先级(确保「即插即用、零配置」):
      voice-config.json  >  config.local.json  >  voice-config.example.json(出厂默认)
    前两者被 .gitignore 忽略(用户私有), 发布包只含 example; 若用户未放真配置,
    自动回退 example 让程序开箱即用, 而非空配置空跑。
    """
    base = os.path.dirname(sys.executable if getattr(sys, "frozen", False)
                           else os.path.abspath(__file__))
    candidates = ["voice-config.json", "config.local.json", "voice-config.example.json"]
    # onedir 冻结版: example 由 datas 打进 _internal/; PyInstaller 重建 dist 会
    # 清掉 exe 旁的用户配置, 这里兜底到 _MEIPASS 保证「开箱即用」不空跑
    search_bases = [base, getattr(sys, "_MEIPASS", "")]
    used = None
    for name in candidates:
        for b in search_bases:
            if not b:
                continue
            p = os.path.join(b, name)
            if os.path.isfile(p):
                used = p
                break
        if used:
            break
    if used is None:
        print("[config] 未找到任何配置文件(含出厂 example), 程序将以空配置运行; "
              "如需自定义请复制 voice-config.example.json 为 voice-config.json")
        return {}
    try:
        with open(used, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        if os.path.basename(used) == "voice-config.example.json":
            print("[config] 未找到 voice-config.json, 已回退使用出厂默认配置(example); "
                  "如需自定义请另存为 voice-config.json 后修改")
        return cfg if isinstance(cfg, dict) else {}
    except Exception as e:
        print(f"[config] 读取 {used} 失败: {e}, 回退空配置")
        return {}


def list_audio_devices():
    try:
        import sounddevice as sd
    except (ImportError, OSError) as e:
        print(f"sounddevice 不可用: {e}")
        return
    for i, d in enumerate(sd.query_devices()):
        kind = "播放" if d["max_output_channels"] > 0 else "录音"
        print(f"  [{i}] {kind} {d['name']}")
    print("提示: 找名字含 'CABLE Input' 的播放设备 = 虚拟声卡已安装。")


def _config_path():
    base = os.path.dirname(sys.executable if getattr(sys, "frozen", False)
                           else os.path.abspath(__file__))
    return os.path.join(base, "voice-config.json")


def _is_our_process(pname):
    """占用端口的进程是否"自己人"(可被安全清理)。

    🔴 v0.4.9 打包版闪退修复(2026-12-10)：旧逻辑只认进程名含 python —— 源码模式
    没问题, 但打包成 exe 后进程名是 AI-Passport-Voice-vX.exe(不含 python),
    用户双击新版时旧版 exe 占着 33333, 安全阀判"不是自己人"不清理 →
    新进程永远绑不上端口 → 表现为"闪退/起不来"。打包版必须认得自己的 exe。
    仍保留安全阀: 只认本项目的转发器/助手进程名, 恰好抢端口的其它软件不动。
    """
    n = (pname or "").lower()
    if not n:
        return False
    return ("python" in n
            or "ai-passport-voice" in n       # 旧名兼容(升级期残留进程)
            or "ai-passport-btrigger" in n
            or "voicebridge" in n)            # 新名: 声桥 VoiceBridge


def kill_stale_instances(port=33333):
    """杀掉占用 UDP 端口的残留转发器进程(纯 ctypes 查系统 UDP 表, 精准按 PID)。

    历史(2026-10-14 19:23 事故): 曾用 PowerShell Get-CimInstance 方案且放在
    启动必经路径上同步执行 —— 本机环境下 subprocess 挂死(20s 超时都不返回),
    两次启动全卡死在横幅之后、端口从未绑定 → 设备"联不上"。
    教训: ①启动关键路径上绝不 spawn 外部进程; ②只在端口真被占时才动手。
    现方案: GetExtendedUdpTable 查谁占着 port → 校验进程名是自己人(源码 python
    或打包 exe) → Terminate。自己人判定见 _is_our_process(v0.4.9 打包版修复)。
    """
    import ctypes
    my_pid = os.getpid()
    AF_INET = 2
    UDP_TABLE_OWNER_PID = 1
    iphlpapi = ctypes.windll.iphlpapi
    kernel32 = ctypes.windll.kernel32

    class MIB_UDPROW_OWNER_PID(ctypes.Structure):
        _fields_ = [("dwLocalAddr", ctypes.c_uint32),
                    ("dwLocalPort", ctypes.c_uint32),
                    ("dwOwningPid", ctypes.c_uint32)]

    size = ctypes.c_uint32(0)
    # 第一次调用取所需缓冲区大小(返回 122=ERROR_INSUFFICIENT_BUFFER)
    iphlpapi.GetExtendedUdpTable(None, ctypes.byref(size), False,
                                 AF_INET, UDP_TABLE_OWNER_PID, 0)
    if not size.value:
        print(f"[guard] 查询 UDP 表失败(缓冲区大小=0), 跳过清理")
        return
    buf = ctypes.create_string_buffer(size.value)
    if iphlpapi.GetExtendedUdpTable(buf, ctypes.byref(size), False,
                                    AF_INET, UDP_TABLE_OWNER_PID, 0) != 0:
        print("[guard] 查询 UDP 表失败, 跳过清理")
        return
    n_entries = ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint32))[0]
    rows = ctypes.cast(ctypes.byref(buf, 4),
                       ctypes.POINTER(MIB_UDPROW_OWNER_PID))
    port_net = ((port & 0xFF) << 8) | ((port >> 8) & 0xFF)  # htons(port)
    victims = []
    for i in range(n_entries):
        row = rows[i]
        if (row.dwLocalPort & 0xFFFF) == port_net and row.dwOwningPid != my_pid:
            victims.append(row.dwOwningPid)
    if not victims:
        print(f"[guard] 端口 {port} 无残留占用, 无需清理")
        return
    for pid in set(victims):
        # 安全阀: 只杀进程名含 python 的(避免误杀恰好抢了端口的其他软件)
        name_buf = ctypes.create_unicode_buffer(512)
        h = kernel32.OpenProcess(0x1000 | 0x0001, False, pid)  # QUERY_LIMITED|TERMINATE
        pname = ""
        if h:
            ln = ctypes.c_uint32(512)
            if kernel32.QueryFullProcessImageNameW(h, 0, name_buf,
                                                   ctypes.byref(ln)):
                pname = name_buf.value
        if not _is_our_process(pname):
            print(f"[guard] 端口 {port} 被 PID {pid}({pname or '未知'})占用, "
                  f"不是本转发器进程, 不动它")
            if h:
                kernel32.CloseHandle(h)
            continue
        if kernel32.TerminateProcess(h, 1):
            print(f"[guard] 已清理残留转发器: PID {pid}")
        else:
            print(f"[guard] 清理 PID {pid} 失败(忽略)")
        kernel32.CloseHandle(h)


# VBAN 推流实时状态(托盘菜单读取): target=目标地址, ok=发送端是否已拉起,
# proc=Popen 句柄(存活检测), mode=自研/兜底
_VBAN_STATE = {"target": None, "ok": False, "proc": None, "mode": "",
               "alive": None}  # alive=None=按 proc.poll 判; 跟随模式由循环直接给结论


def _vban_status_line():
    """托盘用: 一行 VBAN 推流状态(未配置=不显示)。"""
    st = _VBAN_STATE
    if not st["target"]:
        return None
    alive = st.get("alive")
    if alive is None:
        alive = False
        proc = st.get("proc")
        if proc is not None:
            try:
                alive = proc.poll() is None
            except Exception:
                alive = False
    if not st["ok"]:
        return f"音频串流: 未启动 ({st['target']})"
    tag = st.get("mode") or "发送端"
    return f"音频串流: {'推送中' if alive else '已停止'} → {st['target']} ({tag})"


def _maybe_start_vban(cfg):
    """多机场景: 自动拉起 VBAN 发送端, 把 Passport 声音推给其他电脑。

    发送端优先用本项目自研 vban_sender.py —— 按 VBAN 协议正确拼包头,
    修复第三方 VBANServer.exe 把 byte[6](声道数-1)错填 0xFF(=256 声道)
    导致官方 VBAN Receptor 一选流就闪退的问题。

    - 源码模式: 用 sys.executable 跑 vban_sender.py;
    - 冻结模式: 复用主 exe 自派发(sys.executable --vban-sender), 免去单独解释器;
    - 找不到 vban_sender.py 时, 回退旧 VBANServer.exe(有声道 bug, 仅兜底);
    - 目标 IP 从 voice-config.json 的 "vban": {"target","port","samplerate","channels"}
      读取, target 为空 = 不推流(纯单机); 无控制台窗口, 子进程也 CREATE_NO_WINDOW。
    """
    base = APP_DIR
    vban = cfg.get("vban") or {}
    target = str(vban.get("target") or "").strip()
    if not target:
        # 单机用户: 不要求必须存在发送端, 静默跳过
        _VBAN_STATE.update(target=None, ok=False, proc=None, mode="")
        return None
    _VBAN_STATE["target"] = target
    port = str(vban.get("port") or 6980)
    samplerate = str(vban.get("samplerate") or 48000)
    channels = str(vban.get("channels") or 2)

    import subprocess
    frozen = getattr(sys, "frozen", False)

    # 1) 优先自研发送端(修复 255 声道字节 bug)
    sender_script = os.path.join(base, "vban_sender.py")
    if frozen:
        # 冻结 exe: vban_sender 已随 hiddenimports 打进包里, 用 --vban-sender
        # 自派发即可 —— 不要求磁盘上有 vban_sender.py(onedir 里没有这个 .py,
        # 之前按文件判断导致打包版永远"未找到发送端, 跳过推流", 2026-10-26 修复)
        cmd = [sys.executable, "--vban-sender",
               "--target", target, "--port", port,
               "--samplerate", samplerate, "--channels", channels]
    elif os.path.isfile(sender_script):
        cmd = [sys.executable, sender_script,
               "--target", target, "--port", port,
               "--samplerate", samplerate, "--channels", channels]
        try:
            proc = subprocess.Popen(cmd, cwd=base,
                             stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _VBAN_STATE.update(ok=True, proc=proc, mode="自研发送端")
            print(f"[vban] 音频串流已启动(自研发送端): CABLE → {target}:{port} "
                  f"({samplerate}Hz/{channels}ch, 修复声道字节)")
            return target
        except Exception as e:
            print(f"[vban] 自研发送端启动失败({e}); 尝试回退 VBANServer.exe")

    # 2) 旧 VBANServer.exe 兜底(有声道字节 bug, 仅当无自研发送端时)
    exe = os.path.join(base, "vban", "VBANServer", "VBANServer.exe")
    if os.path.isfile(exe):
        try:
            probe = subprocess.run(["tasklist", "/FI", "IMAGENAME eq VBANServer.exe"],
                                   capture_output=True, text=True,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if "VBANServer" in (probe.stdout or ""):
                print("[vban] VBANServer 已在运行, 不重复启动")
                _VBAN_STATE.update(ok=True, proc=None, mode="旧VBANServer(已在运行)")
                return "already"
        except Exception:
            pass
        try:
            proc = subprocess.Popen(
                [exe, "--device", "CABLE", "--samplerate", samplerate,
                 "--channels", channels, "--target", target, "--port", port],
                cwd=os.path.join(base, "vban", "VBANServer"),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _VBAN_STATE.update(ok=True, proc=proc, mode="旧VBANServer兜底")
            print(f"[vban] 音频串流已启动(旧VBANServer兜底): CABLE → {target}:{port}")
            return target
        except Exception as e:
            print(f"[vban] VBANServer 启动失败({e}); 仅影响多机音频, 不影响本机")
            return None
    print("[vban] 未找到任何发送端(vban_sender.py / VBANServer.exe), 跳过推流")
    return None


def _local_ips():
    """本机全部局域网 IPv4(集合, 排除回环)。

    2026-11-30 教训: 旧实现只用 `connect(("8.8.8.8", 80))` 取"默认路由源地址",
    多网卡(有线 + 热点/VPN)时只回报其中一个 —— 用它判"这条 beacon 是不是我
    自己发的"会漏判, 用自己的另一个地址当目标推流。判定本机必须用全集。
    """
    ips = set()
    try:
        for fam, _, _, _, sa in socket.getaddrinfo(
                socket.gethostname(), None, socket.AF_INET):
            if sa and sa[0]:
                ips.add(sa[0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))   # 不发包, 只问路由表选哪个源地址
            ips.add(s.getsockname()[0])
        finally:
            s.close()
    except Exception:
        pass
    return {ip for ip in ips if ip and not ip.startswith("127.")}


def _local_ip():
    """本机局域网 IP(单值, 兼容旧调用: 优先默认路由那个)。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        ips = _local_ips()
        return sorted(ips)[0] if ips else ""


def _start_vban_follow(cfg, fwd):
    """方案a·音频跟随(2026-10-28): 向所有在线机自动推流, 下线自动停。

    触发跟随 DeskFlow 焦点(只发一台), 音频则广播给所有在线机 —— 音频本身
    不触发录音, 只有收到触发的机器才会录, 故多推无副作用, 还免去切屏瞬间
    的建流延迟。vban.target 显式配置时维持旧静态推流, 不做跟随(高级用户)。
    """
    vban = cfg.get("vban") or {}
    if str(vban.get("target") or "").strip():
        print("[vban] 检测到显式 vban.target, 维持静态推流(不做跟随)")
        return
    port = str(vban.get("port") or 6980)
    samplerate = str(vban.get("samplerate") or 48000)
    channels = str(vban.get("channels") or 2)
    import subprocess
    frozen = getattr(sys, "frozen", False)
    base = APP_DIR
    sender_script = os.path.join(base, "vban_sender.py")

    def _spawn(ip):
        if frozen:
            cmd = [sys.executable, "--vban-sender", "--target", ip,
                   "--port", port, "--samplerate", samplerate,
                   "--channels", channels]
        elif os.path.isfile(sender_script):
            cmd = [sys.executable, sender_script, "--target", ip,
                   "--port", port, "--samplerate", samplerate,
                   "--channels", channels]
        else:
            return None
        try:
            return subprocess.Popen(
                cmd, cwd=base, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            print(f"[vban] 推流 {ip} 启动失败: {e}")
            return None

    def _loop():
        procs = {}
        myips = set()
        while True:
            time.sleep(5)
            try:
                now = time.monotonic()
                myips = _local_ips() or myips
                fresh = {ip: info for ip, info in (fwd.discovered or {}).items()
                         if now - info.get("last", 0) < 30 and ip not in myips}
                # 探测确认「不可达」的地址不推流(B 机重启/换 IP 后旧条目还在 TTL 内);
                # 一条都不通时退回全推 —— 旧版 B 不应答探测, 不能因探测缺失而停流。
                reach = {ip for ip, i in fresh.items() if i.get("ok") is not False}
                online = reach or set(fresh)
                for ip in list(procs):
                    if ip not in online:
                        try:
                            procs[ip].terminate()
                        except Exception:
                            pass
                        del procs[ip]
                        print(f"[vban] {ip} 已下线, 停止推流")
                for ip in online - set(procs):
                    p = _spawn(ip)
                    if p:
                        procs[ip] = p
                        print(f"[vban] 音频跟随推流 → {ip}:{port} "
                              f"({samplerate}Hz/{channels}ch)")
                # 托盘二级菜单的副机详情要读这个(以前跟随模式从没写 _VBAN_STATE,
                # 所以"音频推流"永远不显示)。跟随有多个目标, target 用逗号串接。
                targets = ", ".join(sorted(procs))
                _VBAN_STATE.update(target=targets or None, ok=bool(procs),
                                   alive=bool(procs), proc=None, mode="跟随")
            except Exception:
                pass  # 跟随线程永不退出

    threading.Thread(target=_loop, daemon=True).start()


def main():
    # 自派发: 冻结 exe 以 --vban-sender 复用自身运行 VBAN 发送端子进程,
    # 免去单独解释器/打包 python 的复杂度(详见 _maybe_start_vban)
    if "--vban-sender" in sys.argv:
        sys.argv.remove("--vban-sender")
        try:
            import vban_sender
            vban_sender.main()
        except Exception:
            import traceback
            try:
                with open(os.path.join(APP_DIR, "vban_sender.log"), "a",
                          encoding="utf-8") as _f:
                    _f.write(traceback.format_exc() + "\n")
            except Exception:
                pass
        return

    # pythonw 静默运行(托盘模式)时 stdout/stderr 为 None, 后面任何 print
    # 都会崩, 先兜底重定向; 日志稍后统一切到 forwarder.log
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    cfg = load_local_config()
    default_key = str(cfg.get("hotkey_key") or "right-shift")
    default_mode = str(cfg.get("hotkey_mode") or "hold")
    default_target_title = str(cfg.get("target_title") or "")
    default_auto_enter = bool(cfg.get("auto_enter", False))
    default_trigger_mode = str(cfg.get("trigger_mode") or "mic")
    default_apps = cfg.get("apps") or []
    default_send_key = str(cfg.get("send_key") or "enter")
    default_stop_on_release = bool(cfg.get("stop_on_release", True))

    ap = argparse.ArgumentParser(
        description="声桥 VoiceBridge 热键+麦克风转发器(配置见 voice-config.json, "
                    "命令行参数优先)")
    ap.add_argument("--key", default=default_key,
                    help="注入的热键: 单键(right-shift/f6/h/1...)或组合键"
                         "(win+h / ctrl+shift+space);缺省取配置 hotkey_key")
    ap.add_argument("--mode", default=default_mode,
                    choices=["tap", "hold"],
                    help="hold=长按式触发(按住说话，松手结束，推荐); "
                         "tap=点击式触发(按一次开启，再按一次结束)")
    ap.add_argument("--port", type=int,
                    default=int(cfg["udp_port"]) if str(cfg.get("udp_port") or "").strip().isdigit() else 33333)
    ap.add_argument("--output-substr",
                    default=str(cfg.get("output_substr") or "CABLE Input"),
                    help="虚拟声卡播放设备名包含的子串")
    ap.add_argument("--device-ip",
                    default=str(cfg.get("device_ip") or ""),
                    help="设备目标IP(如 192.168.5.6,防路由器AP隔离阻断广播)")
    ap.add_argument("--pair-token",
                    default=str(cfg.get("pair_token") or ""),
                    help="配对令牌(跨网模式安全底线): 非空则校验设备上行包令牌尾,"
                         " beacon 携带 t 字段; 留空=局域网遗留模式全放行")
    ap.add_argument("--remote-endpoint",
                    default=str(cfg.get("remote_endpoint") or ""),
                    help="跨网隧道公网地址 host:port(如 SunnyNgrok/frp 给的地址);"
                         " 非空时 device.hello 后自动推送 cfg.udp 存进设备 NVS")
    ap.add_argument("--no-audio", action="store_true", help="只做热键转发")
    ap.add_argument("--b-discover-port", type=int, default=33335,
                    help="监听 B 机助手 beacon 端口(默认 33335, 用于自动发现/配对; 0=关闭)")
    ap.add_argument("--target-title", default=default_target_title,
                    help="[text模式] 自动聚焦的窗口标题子串(留空=不聚焦)")
    ap.add_argument("--auto-enter", action="store_true", default=default_auto_enter,
                    help="[text模式] 松手后自动回车发送")
    ap.add_argument("--focus-click", default=str(cfg.get("focus_click") or ""),
                    help="[text模式] 聚焦后点击坐标 x,y(定位输入框)")
    ap.add_argument("--trigger-mode", default=default_trigger_mode,
                    choices=["mic", "text"],
                    help="mic=通用Agent模式(注入Agent自带语音快捷键, Agent自转录, 推荐); "
                         "text=旧模式(微信输入法WeType注入文字)")
    ap.add_argument("--test-key", metavar="SPEC",
                    help="隔离测试: 3 秒倒计时后向前台窗口注入一次快捷键(如 --test-key \"alt+v\"), "
                         "用于排查某 Agent 的语音键注入是否有效, 不启动转发器")
    ap.add_argument("--inject-mode", default="scan", choices=["scan", "vk"],
                    help="scan=扫描码事件(默认, 最接近真实键盘); vk=纯VK事件(备用, "
                         "scan 注入无效时试这个)")
    ap.add_argument("--send-key", default=default_send_key,
                    help="下键发送的按键, 默认 enter(回车)")
    ap.add_argument("--stop-on-release", action="store_true",
                    default=default_stop_on_release,
                    help="松手时自动再注入一次语音键停录(推荐)")
    ap.add_argument("--list-keys", action="store_true",
                    help="列出全部可用键名后退出")
    ap.add_argument("--list-devices", action="store_true",
                    help="列出本机声卡后退出")
    ap.add_argument("--diagnose", action="store_true",
                    help="检查依赖、声卡与端口，不模拟按键、不录音")
    args = ap.parse_args()
    # 跨机直通配置(事件簿 §11.3): 仅配置文件提供, 不设命令行入口(做减法)。
    # {"target": "192.168.110.209", "port": 33334, "token": ""} → target 非空启用。
    args.cross_trigger = cfg.get("cross_trigger") or {}
    # 路线A·全局键兜底(v0.4.8): 仅配置文件提供, 不设命令行入口(做减法)。
    args.voice_fallback = cfg.get("voice_fallback") or {}

    if args.diagnose:
        from diagnose_voice import main as diagnose
        raise SystemExit(diagnose())

    global _INJECT_VK_ONLY
    _INJECT_VK_ONLY = (args.inject_mode == "vk")

    # 文件日志: 黑窗口打印的内容同步追加到 forwarder.log, 便于远程诊断
    class _Tee:
        def __init__(self, *streams):
            self.streams = streams

        def write(self, data):
            for s in self.streams:
                try:
                    s.write(data)
                except Exception:
                    pass

        def flush(self):
            for s in self.streams:
                try:
                    s.flush()
                except Exception:
                    pass

    _log_path = os.path.join(APP_DIR, "forwarder.log")
    try:
        _log_f = open(_log_path, "a", encoding="utf-8", buffering=1)
        sys.stdout = _Tee(sys.stdout, _log_f)
        sys.stderr = _Tee(sys.stderr, _log_f)
        print(f"\n===== 启动 {time.strftime('%Y-%m-%d %H:%M:%S')} =====")
        print("[ver] v1.0.0 (首个正式版: 8 应用全通 + A/B 双机联动; 千问 tap / Kimi hold; 详见 CHANGELOG)")
        print(f"[log] 日志同步写入: {_log_path}")
    except OSError as e:
        print(f"[log] 警告: 无法写日志文件({e}), 仅控制台输出")

    # 单实例守卫: 端口守卫(kill_stale_instances)依赖"旧实例已绑定端口",
    # 同一秒内双击两次时有竞态窗口(新实例还没绑端口就被查表), 这里用
    # 命名互斥体兜底 —— 持有者退出前, 任何重复启动直接自行退出
    try:
        _mutex = ctypes.windll.kernel32.CreateMutexW(
            None, False, "VoiceBridgeMutex")
        if ctypes.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            print("[guard] 检测到转发器已在运行(看右下角托盘), 本次重复启动退出")
            time.sleep(2)
            return
    except Exception as _guard_err:
        print(f"[guard] 单实例守卫不可用({_guard_err}), 继续启动")

    make_console_unfocusable()

    # 多机音频串流: 有 vban/VBANServer 且配置了 vban.target 时自动拉起
    _maybe_start_vban(cfg)

    if args.test_key:
        fwd_probe = Forwarder.__new__(Forwarder)
        print("=" * 60)
        print("           快捷键注入隔离测试")
        print("=" * 60)
        print(f"目标键: {args.test_key}   注入模式: {args.inject_mode}")
        print("请在 5 秒内把光标点进目标窗口(如 TRAE 聊天输入框)...")
        for i in range(5, 0, -1):
            print(f"  {i}...")
            time.sleep(1)
        ok = fwd_probe._tap_key(args.test_key, "隔离测试")
        if ok:
            hwnd, title = get_foreground_window_title()
            print(f"已注入。当前前台窗口: {title!r}")
            print("观察目标 App 是否有反应; 若无反应可试: "
                  f'--test-key "{args.test_key}" --inject-mode vk')
        raise SystemExit(0 if ok else 1)

    if args.list_keys:
        print("可用键名(组合键用 + 连接,如 win+h):")
        names = sorted(KEY_MAP)
        width = max(len(n) for n in names) + 2
        for i in range(0, len(names), 6):
            print("  " + "".join(n.ljust(width) for n in names[i:i + 6]))
        print("修饰键: ctrl/alt/shift/win (left-/right- 前缀区分左右)")
        return

    if args.list_devices:
        list_audio_devices()
        return

    try:
        resolve_key_spec(args.key)
    except ValueError as e:
        ap.error(f"{e};用 --list-keys 查看全部键名")

    if getattr(args, "focus_click", ""):
        try:
            _fx, _fy = (int(v) for v in str(args.focus_click).split(","))
            args.focus_click = (_fx, _fy)
        except Exception:
            args.focus_click = None
    else:
        args.focus_click = None
    args.apps = default_apps
    global fwd  # P1: 托盘回调(_on_cfg/_on_scan/_tray_menu)为模块级函数, 需经全局 fwd 访问运行态
    fwd = Forwarder(args)
    _start_vban_follow(cfg, fwd)  # 方案a: 音频跟随在线机自动推流
    print("=" * 66)
    print("           声桥 VoiceBridge · 随身语音入口服务已启动")
    print("=" * 66)
    if fwd.trigger_mode == "mic":
        print(" [通用 Agent 模式 mic · 键盘注入, 非鼠标点按钮]")
        print("   1. 硬件: AI Passport 进「随身 AI 语音」, 与电脑同一局域网")
        print("   2. 系统麦克风: 设为 CABLE Output (VB-Audio) —— Agent 录到的就是你")
        print("      通过 AI Passport 说的话")
        print("   3. 光标停在已配置的 Agent 输入框(WorkBuddy/Trae...),")
        _app_sum = " / ".join(
            f"{a.get('title_contains') or a.get('exe_contains')}="
            f"{a.get('voice_key')}"
            for a in (fwd.apps or []) if a.get("voice_key")) or "见配置"
        print(f"      UP 键按下 → 注入该 Agent 语音快捷键开始录({_app_sum}, Agent 自转录)")
        print("      注: 内置版本自适应 —— WorkBuddy 5.8.3+ 默认热键自动改注 alt;")
        print("         在应用里改过热键的, 配置该应用加 \"voice_key_rules\": [] 关闭适配")
        print("   4. 松开 UP → 再注入一次该语音键停录(不发送); 核对文字后按设备 DOWN 键回车发送")
        print("   5. 无需校准坐标; 只要前台窗口是已配置 Agent 即可(应用标题含 WorkBuddy / Trae)")
    else:
        print(" [旧模式 text / 微信输入法注入]")
        print("   1. 硬件: 开机并进入「随身 AI 语音」(或「AI语音」)")
        print("   2. 输入法: 语音识别麦克风选择 CABLE Output (VB-Audio)")
        print("   3. 说话: 鼠标点进电脑输入框，长按设备 UP 键说话，松手出字")
        print("   4. 松开 UP 结束语音；核对文字后，单击 DOWN 发送回车")
    print(" [提示] 保持此窗口开启即可使用；按 Ctrl+C 或关闭此窗口退出")
    print("=" * 66)
    print(f"模式: {fwd.trigger_mode}  发送键: {fwd.send_key}  "
          f"音频: {'关闭' if args.no_audio else ('→ ' + fwd.sink.device_name if fwd.sink.enabled else '未就绪(装 VB-Cable 后重启本程序)')}")
    # 系统托盘(可选): 右下角常驻图标, 显示运行状态, 菜单 = 状态/日志/退出
    _t0 = time.time()

    def _tray_status():
        """返回实时状态行(list[str]), 托盘菜单逐行显示, 第一行进 tooltip。"""
        lines = []
        try:
            if _device_link_ok():
                lines.append("设备: 在线 ✓")
            else:
                lines.append("设备: 未连接 ✗")
        except Exception:
            pass
        try:
            vline = _vban_status_line()
            if vline:
                lines.append(vline)
        except Exception:
            pass
        try:
            mins = int((time.time() - _t0) // 60)
            lines.append(f"已运行 {mins} 分钟 · 模式 {fwd.trigger_mode}")
        except Exception:
            pass
        return lines or ["运行中"]

    # 系统托盘(可选): 结构化菜单(P1) = 状态三段 + 配置/扫描动作 + 可配对 B 机列表
    try:
        from tray_icon import start_tray

        def _on_tray_quit():
            # v0.4.8.1 诊断: 退出必须留痕, 否则"静默闪退"无法区分是用户点了
            # 退出 / 菜单项被误触 / 真崩溃。日志同步写 forwarder.log。
            print("[exit] 托盘退出回调触发(on_tray_quit)")
            try:
                fwd.injector.stop()
            except Exception:
                pass
            os._exit(0)  # 转发器无状态(UDP+注入线程), 停注入器后硬退出

        _ico = os.path.join(APP_DIR, "passport-voice.ico")
        if not os.path.isfile(_ico) and getattr(sys, "frozen", False):
            # onedir 模式 datas 打进 _internal/, APP_DIR(=exe 目录)里没有;
            # sys._MEIPASS 在 onedir 下指向 _internal, 兜底找一遍
            _cand = os.path.join(getattr(sys, "_MEIPASS", ""),
                                 "passport-voice.ico")
            if _cand and os.path.isfile(_cand):
                _ico = _cand
        if start_tray(_ico, log_path=_log_path, on_quit=_on_tray_quit,
                      menu_fn=_tray_menu,
                      callbacks={"cfg": _on_cfg, "scan": _on_scan,
                                 "toggle": _on_toggle_app,
                                 "detect": _on_detect, "engine": _on_engine,
                                 "guide": _on_guide},
                      balloon=("AI 护照语音已启动",
                               "按住设备 UP 键说话, 松开自动变成文字打进电脑。"
                               "点右下角图标看能不能用、改设置。")):
            print("[tray] 托盘图标已启动: 点图标看状态, 进「改设置」改配置")
        else:
            print("[tray] 托盘不可用(缺 passport-voice.ico 或非 Windows), 仅后台运行")
    except Exception as _tray_err:
        print(f"[tray] 托盘启动失败({_tray_err}), 继续无托盘运行")
    try:
        asyncio.run(fwd.run())
    except KeyboardInterrupt:
        print("\n退出")
        fwd.injector.stop()


# ---------- 跨机自动发现 / 配对(P1) ----------
BEACON_EVT_TYPE = 0x22   # 与 btrigger_daemon 广播 beacon 同型
PROBE_TYPE = 0x23        # A→B 可达性探测(v0.4.5): 2B 随机数
PONG_TYPE = 0x24         # B→A 探测应答: 原样回显那 2B
BEACON_TTL = 30.0        # beacon 条目存活期(秒)
BEACON_DROP = 180.0      # 条目彻底删除(远大于 TTL, 留给重复发现)
PROBE_EVERY = 5.0        # 同一地址探测间隔
PROBE_DEAD = 15.0        # 超过这么久无应答 → 判定不可达
DEFAULT_BTRIGGER_PORT = 33334


def _start_beacon_listener(fwd, port):
    """A 机监听 B 机助手 beacon(0x22), 维护 discovered 表(带 TTL)。

    🔴 寻址铁律(v0.4.5, 2026-11-30 重启换网事故根治):
    **只用 UDP 包来源地址 addr[0] 作为目标 IP**, beacon 自报的 "ip" 仅作诊断。
    实测证据: B 机重启后 WiFi 抢到默认路由, beacon 自报 192.168.31.154,
    而真实可达的包来源是 192.168.110.209 —— 旧版信任自报值, 结果音频推流和
    按键直通全发进黑洞, 托盘还理直气壮显示那个错地址。
    这也是 sd01 / entree-beacon / network_discovery 等实现的通行做法:
    谁能把这个包送到我这里, 谁就是能收我回包的地址。

    可达性自检: 每条目每 5s 发 PROBE(0x23+2B 随机数), B 回 PONG(0x24) 回显。
    通的条目 ok=True 优先路由/推流; **曾经通、现在 15s 不通**的 ok=False 暂停推流。
    从来没回过包的(旧版 B 不认识 0x23)保持 ok=None = 未知, 行为与旧版完全一致:
    A 新 + B 旧 不会因为探测缺失而停流, 也不会显示满屏假故障。
    """
    import os as _os
    import select as _select
    import socket as _s

    fwd._beacon_stop = threading.Event()
    stop = fwd._beacon_stop

    def _loop():
        bs = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)
        try:
            bs.setsockopt(_s.SOL_SOCKET, _s.SO_REUSEADDR, 1)
        except Exception:
            pass
        try:
            bs.bind(("0.0.0.0", port))
        except OSError as e:
            print(f"[beacon] 监听 {port} 失败: {e}", file=sys.stderr)
            return
        bs.setblocking(False)

        ps = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)   # 探测发送 + 收 PONG
        try:
            ps.bind(("0.0.0.0", 0))
            ps.setblocking(False)
        except OSError:
            pass
        try:
            probe_port = ps.getsockname()[1]
        except OSError:
            probe_port = 0
        print(f"[beacon] 监听 B 机发现信号 0.0.0.0:{port} "
              f"(可达性探测端口 {probe_port})")

        pending = {}   # nonce(2B) -> (ip, 发出时刻)
        warned = {}    # ip -> 上次「自报≠来源」告警时刻

        def _on_beacon(data, addr):
            src = str(addr[0])
            try:
                info = json.loads(data[1:].decode("utf-8"))
            except Exception:
                return
            if not isinstance(info, dict) or info.get("role") != "btrigger":
                return
            rep = str(info.get("ip") or "")
            host = str(info.get("host") or src)
            try:
                bport = int(info.get("port") or DEFAULT_BTRIGGER_PORT)
            except (TypeError, ValueError):
                bport = DEFAULT_BTRIGGER_PORT
            ent = fwd.discovered.get(src)
            if ent is None:
                ent = {"ok": None, "pong_at": 0.0, "probed": 0.0, "ever": False}
                fwd.discovered[src] = ent
                scr = str(info.get("screen") or "")
                print(f"[beacon] 发现 B 机助手 {host} @ {src}"
                      + (f" (DeskFlow 屏幕名: {scr})" if scr else
                         " (未宣告 DeskFlow 屏幕名, 只能按计算机名匹配)")
                      + (f" (自报 {rep}, 以来源地址为准)" if rep and rep != src
                         else ""))
            ent["host"] = host
            ent["screen"] = str(info.get("screen") or "")
            ent["port"] = bport
            ent["last"] = time.monotonic()
            ent["rep"] = rep or ent.get("rep") or ""
            ent["src"] = src
            if rep and rep != src and time.time() - warned.get(src, 0) > 300:
                warned[src] = time.time()
                print(f"[beacon] ⚠ {host} 自报 IP {rep} ≠ 包来源 {src}; "
                      f"按来源寻址(B 机多网卡/重启换网时自报值不可信)")

        def _on_pong(data, addr):
            nonce = data[1:3]
            hit = pending.pop(nonce, None)
            if not hit:
                return
            ip = hit[0]
            ent = fwd.discovered.get(ip)
            if ent is None:
                return
            ent["pong_at"] = time.monotonic()
            ent["ever"] = True      # 曾经通: 只有这种条目才允许被判"不可达"
            if ent.get("ok") is not True:
                ent["ok"] = True
                print(f"[probe] {ip} 可达 ✓"
                      + ("" if str(addr[0]) == ip else f" (回包源 {addr[0]})"))
            elif str(addr[0]) != ip and time.time() - warned.get("pong:" + ip, 0) > 300:
                warned["pong:" + ip] = time.time()
                print(f"[probe] ⚠ 发往 {ip} 的探测, 回包来自 {addr[0]} "
                      f"(路径上存在地址改写/NAT)")

        def _send_probes():
            now = time.monotonic()
            for ip, ent in list(fwd.discovered.items()):
                if now - ent.get("last", 0) > BEACON_TTL:
                    continue
                if now - ent.get("probed", 0) < PROBE_EVERY:
                    continue
                # 只把「曾经通过、现在不通」判成不可达。从来没回过包的(旧版 B 不认
                # 0x23, 或探测被单向拦)保持 ok=None = 未知, 绝不误判成故障 ——
                # 否则 A 新 + B 旧 会显示满屏 ✗ 而实际音频正常, 反而制造恐慌。
                if (ent.get("ever") and now - ent.get("pong_at", 0) > PROBE_DEAD
                        and ent.get("ok") is not False):
                    ent["ok"] = False
                    print(f"[probe] {ip} 曾可达, 已 {int(PROBE_DEAD)}s 无应答 → "
                          f"判定不可达(暂停推流/路由; 仍会继续探测)")
                nonce = _os.urandom(2)
                pending[nonce] = (ip, now)
                ent["probed"] = now
                try:
                    ps.sendto(bytes((PROBE_TYPE,)) + nonce,
                              (ip, int(ent.get("port") or DEFAULT_BTRIGGER_PORT)))
                except Exception:
                    pass
            for k in [k for k, (_, t) in pending.items() if now - t > 10]:
                pending.pop(k, None)
            # 清理长期不再出现的条目(换 IP 后的旧条目), 避免无限增长
            for k in [k for k, v in fwd.discovered.items()
                      if now - v.get("last", 0) > BEACON_DROP]:
                fwd.discovered.pop(k, None)

        while not stop.is_set():
            try:
                rd, _, _ = _select.select([bs, ps], [], [], 1.0)
            except Exception:
                break
            for sk in rd:
                while True:
                    try:
                        data, addr = sk.recvfrom(1024)
                    except (BlockingIOError, _s.timeout, OSError):
                        break
                    if not data:
                        continue
                    if sk is bs and data[0] == BEACON_EVT_TYPE:
                        _on_beacon(data, addr)
                    elif sk is ps and data[0] == PONG_TYPE and len(data) >= 3:
                        _on_pong(data, addr)
            _send_probes()
    threading.Thread(target=_loop, daemon=True).start()


# ---------- 方案a: 跟随 DeskFlow 焦点(2026-10-28) ----------
def _deskflow_log_path():
    p = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                     "Deskflow", "deskflow-daemon.log")
    return p if os.path.isfile(p) else None


def _start_deskflow_watch(fwd):
    """尾随 DeskFlow daemon 日志, 实时维护 fwd.focus_screen(焦点所在屏幕名)。

    日志样例: [..] INFO: switch from "A" to "B" at x,y
    🔴 日志里的 A/B 是**DeskFlow 屏幕名**, 不是 Windows 计算机名。两者只有在
    "安装时没改过名字"时才相等 —— 旧注释曾写死"本机屏幕名=gethostname()",
    客服机(屏幕名 guestservis / 计算机名 WIN-20261110IRL)就是被这条假设坑的。
    现在本机名 = {计算机名, DeskFlow 屏幕名}(见 Forwarder._local_name_set)。
    焦点在本机 → 本机注入; 焦点在客户机 → 触发直通(beacon 表 host/screen→ip)。
    DeskFlow 未安装/未跑 → focus_screen 恒为本机名, 行为=纯本机模式(铁律)。
    """
    path = _deskflow_log_path()
    local = socket.gethostname()
    scr = deskflow_name.local_screen_name()
    fwd.local_screen = scr
    fwd.focus_screen = local  # 先给铁律兜底值, 随后用日志尾部纠偏
    if scr and scr.lower() != local.lower():
        print(f"[deskflow] 本机屏幕名={scr} ≠ 计算机名={local}: 两个都当本机, 不会误投")
    elif not scr:
        print("[deskflow] 未读到本机 DeskFlow 屏幕名, 本机判定只用计算机名")
    if not path:
        print("[deskflow] 未找到 DeskFlow 日志, 恒为本机注入")
        return
    import re as _re
    pat = _re.compile(r'switch from "([^"]+)" to "([^"]+)"')
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 65536))
            ms = pat.findall(f.read())
        if ms:
            fwd.focus_screen = ms[-1][1]  # 日志里最后一次切换 = 当前焦点
        print(f"[deskflow] 跟随焦点已启动: 本机={local} "
              f"当前焦点={fwd.focus_screen}")
    except OSError as e:
        print(f"[deskflow] 读日志失败({e}), 恒为本机注入")
        return

    def _loop():
        while True:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    f.seek(0, os.SEEK_END)  # 只跟启动之后的新事件
                    while True:
                        line = f.readline()
                        if not line:
                            time.sleep(0.3)
                            continue
                        m = pat.search(line)
                        if m and m.group(2) != fwd.focus_screen:
                            fwd.focus_screen = m.group(2)
                            print(f"[deskflow] 焦点 → {fwd.focus_screen}")
            except FileNotFoundError:
                time.sleep(2)  # 日志轮转/被清, 稍后重开
            except OSError:
                time.sleep(2)

    threading.Thread(target=_loop, daemon=True).start()


def _on_cfg():
    """托盘「打开配置文件」: 打开 voice-config.json(VBAN 目标/热键等)。"""
    cfg_path = os.path.join(APP_DIR, "voice-config.json")
    if os.path.isfile(cfg_path):
        try:
            os.startfile(cfg_path)
        except Exception:
            pass


def _on_toggle_app(idx):
    """勾选栏点击: 切换 apps[idx].enabled, 内存即时生效 + 写回配置文件。

    索引与 _tray_menu 的 apps 枚举一致。写回时保留配置其他字段; 若用户用的是
    出厂 example(无 voice-config.json), 则先落一份完整配置再改, 避免下次启动
    又回退 example 丢失勾选状态。
    """
    try:
        apps = getattr(fwd, "apps", []) or []
        if idx < 0 or idx >= len(apps):
            return
        app = apps[idx]
        nm = str(app.get("name") or app.get("title_contains") or f"应用{idx+1}")
        new_val = not fwd._app_enabled.get(nm, True)
        app["enabled"] = new_val
        fwd._app_enabled[nm] = new_val
        print(f"[tray] 应用 {nm!r} → {'允许唤醒' if new_val else '禁用'}")
        cfg_path = _config_path()
        cfg = {}
        if os.path.isfile(cfg_path):
            try:
                with open(cfg_path, encoding="utf-8-sig") as f:
                    cfg = json.load(f) or {}
            except Exception:
                cfg = {}
        cfg_apps = cfg.get("apps")
        if isinstance(cfg_apps, list) and idx < len(cfg_apps):
            cfg_apps[idx]["enabled"] = new_val
        else:
            cfg["apps"] = apps  # 之前无用户配置, 落一份含全部勾选态的
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[tray] 切换应用勾选失败: {e}")


def _on_scan():
    """托盘"重新扫描": 清空 discovered, 重新监听 beacon。"""
    if getattr(fwd, "discovered", None) is not None:
        fwd.discovered.clear()
    print("[scan] 已清空可配对列表, 重新监听 beacon")


def _load_cfg():
    """读 voice-config.json；不存在/损坏返回 {}（不抛，托盘回调不能崩主程序）。"""
    cfg_path = _config_path()
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, encoding="utf-8-sig") as fh:
                return json.load(fh) or {}
        except Exception:
            return {}
    return {}


def _save_cfg(cfg):
    """写回 voice-config.json（保留调用方传入的完整结构）。"""
    with open(_config_path(), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)


def _run_detect():
    """跑一次检测配对，结果缓存到 fwd。返回 results（失败返回 []）。"""
    try:
        import pair_detect as pd
        ctx = pd.build_context(engine=getattr(fwd, "voice_engine", ""))
        results = pd.detect_all(ctx)
        fwd._pair_results = results
        # 引导项: 待配且有设置页的软件(如豆包); 不支持的只给建议无页面
        fwd._pair_guides = [(r["name"], r["setup_url"]) for r in results
                            if r["state"] == pd.SETUP and r.get("setup_url")]
        print("[detect] 检测完成: " + ", ".join(
            f"{r['name']}={pd.STATUS_LABEL[r['state']]}" for r in results))
        return results
    except Exception as e:
        print(f"[detect] 检测失败: {e}")
        return []


def _on_detect():
    """托盘「检测配对」: 重新扫描本机已装软件/版本/声卡, 刷新状态行。"""
    _run_detect()


def _on_engine():
    """托盘「切换兜底引擎」: doubao → wechat → winh 循环, 键与 mode 自动对齐。"""
    try:
        import pair_detect as pd
        engines = list(pd.ENGINES.keys())
        cur = getattr(fwd, "voice_engine", "doubao")
        idx = engines.index(cur) if cur in engines else -1
        nxt = engines[(idx + 1) % len(engines)]
        spec = pd.ENGINES[nxt]
        # 内存即时生效: 兜底键与语义随引擎走, 不必用户再去改 json
        fwd.voice_engine = nxt
        fwd.voice_fallback_key = spec["key"]
        fwd.voice_fallback_mode = spec["mode"]
        fwd.voice_fallback_enabled = True
        print(f"[tray] 兜底引擎 → {spec['label']} (键 {spec['key']}, {spec['mode']})")
        # 写回配置
        cfg = _load_cfg()
        fb = cfg.setdefault("voice_fallback", {})
        fb["engine"] = nxt
        fb["key"] = spec["key"]
        fb["mode"] = spec["mode"]
        fb["enabled"] = True
        fb["note"] = f"兜底引擎={spec['label']}; " + spec["hint"]
        _save_cfg(cfg)
    except Exception as e:
        print(f"[tray] 切换引擎失败: {e}")


def _on_guide(idx):
    """托盘「配置引导」: 打开待配软件的设置页 + 提示我方兜底键已对齐。"""
    try:
        import pair_detect as pd
        guides = getattr(fwd, "_pair_guides", []) or []
        if idx < 0 or idx >= len(guides):
            return
        name, url = guides[idx]
        print(f"[tray] 引导 {name}: 打开设置页 {url}")
        try:
            os.startfile(url)
        except Exception as e:
            print(f"[tray] 打开设置页失败(可手动复制地址): {url} — {e}")
        # 豆包引导 → 我方引擎自动切到豆包并对齐键, 用户只在豆包设一次键
        if "豆包" in name:
            spec = pd.ENGINES["doubao"]
            if getattr(fwd, "voice_engine", "") != "doubao":
                cfg = _load_cfg()
                fb = cfg.setdefault("voice_fallback", {})
                fb.update({"engine": "doubao", "key": spec["key"],
                           "mode": spec["mode"], "enabled": True,
                           "note": "兜底引擎=豆包; " + spec["hint"]})
                _save_cfg(cfg)
                fwd.voice_engine = "doubao"
                fwd.voice_fallback_key = spec["key"]
                fwd.voice_fallback_mode = spec["mode"]
                fwd.voice_fallback_enabled = True
                print(f"[tray] 已自动对齐兜底键 → {spec['key']} (随豆包)")
    except Exception as e:
        print(f"[tray] 引导失败: {e}")


def _device_link_ok():
    """设备"连没连上"的唯一判据(v0.4.15): 链路层 PING, 不是应用层 hello。

    🔴 信号源铁律(2026-12-10 用户审计抓到): AI Passport 只要开着、同一局域网,
    就每 2s 发 0x04 PING, UDP 层 `_transport._device_last` 持续刷新; 而
    `device.hello` 是进「AI语音」模式才发的应用层事件。用户设备常开着但没进
    语音模式 → hello 不来, 用 hello 判会假"设备没连上"(实测 23:44 启动后整段
    无 hello、也无"设备静默 12s"告警 = 链路在线)。故判据改用链路层时间戳,
    阈值与 udp_transport.LINK_TIMEOUT 同源(12s), 不在这里写死魔数。

    fallback: transport 还没建好(启动窗口)/测试桩没有 _transport 时, 退回旧的
    `_last_hello_at`, 避免启动瞬间闪一下"没连上"。monotonic 与事件侧同源。
    """
    try:
        tr = getattr(fwd, "_transport", None)
        last = getattr(tr, "_device_last", None) if tr is not None else None
        if isinstance(last, (int, float)) and last > 0:
            return (time.monotonic() - last) < LINK_TIMEOUT
    except Exception:
        pass
    # fallback: 没有链路层时间戳时退回 hello(与事件侧同一 monotonic 时钟)
    try:
        return 0 <= (time.monotonic() - getattr(fwd, "_last_hello_at", -1e9)) < LINK_TIMEOUT
    except Exception:
        return False


def _tray_status_lines():
    """设备/跟随/在线机/声音 详细状态(人话版, 供首屏改写与调试复用)。

    v0.4.15: 设备在线改走 `_device_link_ok()`(链路层 PING), 不再用 hello。
    v0.4.14: 时钟与 device.hello 统一为 time.monotonic(), 不再用 time.time()。
    v0.4.13 起不再分左右键/状态卡, 这份只作为 `_tray_headline()` 的真源之一。
    """
    status = []
    try:
        if _device_link_ok():
            status.append("设备: 已连上 ✓")
        else:
            status.append("设备: 没连上 ✗（看看设备开没开）")
    except Exception:
        pass
    try:
        scr = str(getattr(fwd, "focus_screen", "") or "")
        # 本机判定 = 计算机名 ∪ DeskFlow 屏幕名(与 _route_target 同一真源)
        names = (fwd._local_name_set() if hasattr(fwd, "_local_name_set")
                 else {socket.gethostname().strip().lower()})
        if not scr or scr == "?" or scr.lower() in names:
            # 焦点未知/在本机 → 就是打到这台; 不把"?"暴露给用户
            status.append("打字: 打到这台电脑")
        else:
            tgt = fwd._route_target()
            if tgt:
                status.append(f"打字: 打到 {scr} 那台")
            else:
                status.append(f"打字: {scr} 那台不在线, 先打这台")
    except Exception:
        pass
    try:
        now = time.monotonic()
        online = []
        for ip, info in (fwd.discovered or {}).items():
            if now - info.get("last", 0) >= BEACON_TTL:
                continue
            # ✓/✗ = 探测结论; ? = 对端未应答探测(旧版 B)。括号里恒为**实际
            # 寻址地址**(包来源地址), 自报值不一致时才额外标注出来。
            tag = ("✓" if info.get("ok") is True
                   else "✗" if info.get("ok") is False else "?")
            rep = str(info.get("rep") or "")
            extra = (" 自报" + rep) if (rep and rep != ip) else ""
            online.append(f"{info.get('host', '?')}({ip} {tag}){extra}")
        if online:
            status.append("其他电脑: " + "  ".join(online))
    except Exception:
        pass
    try:
        status.append("声音: " + ("通道就绪" if (fwd.sink and fwd.sink.enabled)
                                   else "通道没就绪"))
    except Exception:
        pass
    return status


def _tray_live_peers():
    """TTL 内还活着的副机列表 [(ip, info)]; 脏数据/过期条目直接跳过。"""
    now = time.monotonic()
    out = []
    for ip, info in (getattr(fwd, "discovered", {}) or {}).items():
        if not isinstance(info, dict):
            continue
        try:
            if now - float(info.get("last", 0)) >= BEACON_TTL:
                continue
        except Exception:
            continue
        out.append((ip, info))
    return out


def _tray_target_app_note():
    """第二行行尾的"打到哪个软件": 只写缓存里读得到的, 不猜。"""
    fallback = ("通用语音键" if getattr(fwd, "voice_fallback_enabled", False)
                else "未确定软件")
    try:
        app = getattr(fwd, "_last_agent_app", None)
        if not isinstance(app, dict):
            return fallback
        nm = str(app.get("name") or app.get("title_contains") or "").strip()
        if not nm:
            return fallback
        # 用户取消勾选后走兜底, 不能再写"打到它"
        if getattr(fwd, "_app_enabled", {}).get(nm, True) is False:
            return fallback
        try:
            import pair_detect as pd
            st = pd.target_status_map(
                getattr(fwd, "_pair_results", []) or []).get(nm, "")
            # 非就绪就带精确短标(版本过低/未安装/无语音键/未运行/待配), 让用户一眼知原因
            if st and st != "就绪":
                return f"{nm}·{st}"
        except Exception:
            pass
        return nm
    except Exception:
        return fallback


def _tray_peer_summary_line():
    """首屏第三行: 副机在线/可达 + 当前焦点关系; 不暴露内部端口。"""
    peers = _tray_live_peers()
    if not peers:
        return "副机：没发现其他电脑"
    ok_n = sum(1 for _ip, info in peers if info.get("ok") is True)
    head = f"副机：{len(peers)} 台在线 · {ok_n} 台可达"
    scr = str(getattr(fwd, "focus_screen", "") or "").strip()
    try:
        names = (fwd._local_name_set() if hasattr(fwd, "_local_name_set")
                 else {socket.gethostname().strip().lower()})
    except Exception:
        names = set()
    if not scr or scr.lower() in names:
        return head + " · 当前用本机"
    low = scr.lower()
    for _ip, info in peers:
        candidate = {str(info.get("host") or "").strip().lower(),
                     str(info.get("screen") or "").strip().lower()}
        if low in candidate:
            shown = str(info.get("screen") or info.get("host") or _ip)
            return head + f" · 当前打到 {shown}"
    return head + f" · 焦点 {scr} 不在其中"


def _tray_device_tree_lines():
    """首屏副机文字树(v0.4.16): 主机为根, 副机为枝, 标从属+通断+当前焦点。

    对齐 Deskflow 的"主机—副机"从属心智: 声音没有上下左右方位, 不能画
    网格方位图(那是编造), 但可以画"本机是通信中心, 副机挂在它下面"。
    🔴 每个符号都对应真数据, 不虚构:
      - 主机行 = 本机; 焦点在本机时行尾标"当前"。
      - 副机名 = info.screen(Deskflow 屏名, 与用户在 Deskflow 看到的一致),
        没有则用 host, 再无则用 IP。
      - 通断: ok is True→"通 ✓", False→"断 ✗", 其余(含 None 未探测)→"?",
        未探测不报断, 免得吓人。
      - TTL 已由 _tray_live_peers() 过滤, 过期副机不列出。
    """
    lines = []
    try:
        names = (fwd._local_name_set() if hasattr(fwd, "_local_name_set")
                 else {socket.gethostname().strip().lower()})
    except Exception:
        names = set()
    scr = str(getattr(fwd, "focus_screen", "") or "").strip()
    low = scr.lower()
    peers = _tray_live_peers()

    # 当前焦点落在哪台: local / 某个 peer 的 ip / 无
    focus_ip = None
    focus_local = False
    if not scr or low in names:
        focus_local = True
    else:
        for ip, info in peers:
            cand = {str(info.get("host") or "").strip().lower(),
                    str(info.get("screen") or "").strip().lower()}
            if low in cand:
                focus_ip = ip
                break

    root_mark = " · 当前" if focus_local else ""
    lines.append(f"本机 ● 主机{root_mark}")
    if not peers:
        lines.append("  └─ 没发现副机")
        return lines
    for i, (ip, info) in enumerate(peers):
        branch = "└─" if i == len(peers) - 1 else "├─"
        name = (str(info.get("screen") or "").strip()
                or str(info.get("host") or "").strip() or ip)
        ok = info.get("ok")
        if ok is True:
            tag = "通 ✓"
        elif ok is False:
            tag = "断 ✗"
        else:
            tag = "未探测 ?"
        mark = " · 当前" if ip == focus_ip else ""
        lines.append(f"  {branch} {name} · {tag}{mark}")
    return lines


def _tray_headline():
    """首屏状态(v0.4.16): AI Passport 连没连上 + 话打到哪 + 副机从属树。

    🔴 信号源铁律(2026-12-10): 第一行直接回答用户的问题"AI Passport 连没连上",
    判据走 `_device_link_ok()`(链路层 PING)。旧版用 device.hello 会把"设备开着
    但没进语音模式"误判成"没连上", 且第一行绕去说"能不能说话"没正面回答。
    🔴 v0.4.16: 第三行由"副机：N台在线"改为从属文字树(主机为根、副机为枝、
    标通断与当前焦点), 对齐 Deskflow 的主机—副机心智。副机 IP/推流详情仍在
    二级菜单。检测不在这里跑。
    """
    lines = []
    try:
        dev_ok = _device_link_ok()
    except Exception:
        dev_ok = False
    try:
        snd_ok = bool(fwd.sink and fwd.sink.enabled)
    except Exception:
        snd_ok = False
    sound = "声音通道就绪" if snd_ok else "声音通道没就绪"
    if dev_ok:
        lines.append(f"✓ AI Passport 已连上 · {sound}")
    else:
        lines.append(f"✗ AI Passport 没连上 · {sound}")
    # 第二行: 话打到哪台 + 哪个软件(读不到就写"未确定软件", 不虚构)
    for s in _tray_status_lines():
        if s.startswith("打字:"):
            body = s[len("打字: "):].strip()
            if body.startswith("打到"):
                body = body[len("打到"):].strip()
            note = _tray_target_app_note()
            if note:
                body += " · " + note
            if not dev_ok:
                body += "（设备连上后）"
            lines.append("话会打到：" + body)
            break
    try:
        lines.extend(_tray_device_tree_lines())
    except Exception:
        pass
    return lines


def _tray_menu():
    """极简托盘菜单(v0.4.16): 首屏状态(含副机从属树) + 一个"改设置"子菜单入口。

    交互逻辑 = "菜单即状态, 不是配置台": 点开就知道能不能用、话去哪、
    副机在不在; 想改东西才点"改设置"往里走一层(原生级联菜单, 符合肌肉记忆)。
    所有勾选/引擎/检测/副机详情/配置文件收进 groups, 点完即关。
    """
    # 顶层无普通动作项 —— 级联子菜单自己就显示为"改设置、换软件 ▶"入口。
    # 检测结果缓存在 fwd._pair_results, 只在首次构建时跑一次, 不因重绘重复枚举。
    return {
        "status": _tray_headline(),
        "actions": [],
        "groups": [("改设置、换软件", _settings_items())],
        "pairs": [],
    }


def _tray_peer_detail_lines():
    """二级菜单里的副机详情: 主机名/IP/可达性 + 推流(仅发送端)状态。"""
    from tray_icon import IDM_STATUS
    lines = []
    peers = _tray_live_peers()
    if not peers:
        lines.append((IDM_STATUS, "　副机：没发现其他电脑（点「找其他电脑」重扫）"))
    else:
        for ip, info in peers:
            host = str(info.get("host") or "?").strip()
            screen = str(info.get("screen") or "").strip()
            if info.get("ok") is True:
                tag = "可达 ✓"
            elif info.get("ok") is False:
                tag = "不可达 ✗"
            else:
                tag = "未探测 ?"
            extra = (f" / DeskFlow {screen}" if screen
                     and screen.lower() != host.lower() else "")
            lines.append((IDM_STATUS, f"　副机 {host}({ip}) · {tag}{extra}"))
    try:
        vline = _vban_status_line()
        if vline:
            note = ("（发送端状态，不代表对方已收到）"
                    if "推送中" in vline else "")
            lines.append((IDM_STATUS, "　" + vline.replace("音频串流:", "音频推流:")
                          + note))
    except Exception:
        pass
    return lines


def _settings_items():
    """二级"改设置"的内容: 软件勾选(按通信/AI 分组) + 副机详情 + 语音键 + 检查。

    v0.4.17: 勾选名单补齐到 10 项(通信4+AI6), 按 APP_CATEGORY 分组显示;
    🔴 toggle id 用 apps 原始索引, 分组不改 id, 保证写回配置勾对软件。
    首次进入时才惰性跑一次检测(右键菜单首屏不跑, 保证秒弹)。
    """
    from tray_icon import (IDM_CFG, IDM_SCAN, IDM_DETECT, IDM_ENGINE,
                           IDM_GUIDE_BASE, IDM_TOGGLE_BASE, IDM_STATUS,
                           MENU_SEPARATOR)
    try:
        if getattr(fwd, "_pair_results", None) is None:
            _run_detect()
    except Exception:
        pass
    items = []
    khints = {}  # v0.4.28 改键引导(建议设成 X); 检测失败时保持空, 不影响勾选行
    cmarks = {}  # v0.4.29 出厂默认撞键角标(⚠右Alt撞键); 检测失败时保持空
    # 软件勾选(v0.4.17): ✓=允许唤醒, 行尾贴检测短标; 按通信/AI 两组显示。
    # 🔴 toggle id 必须用 apps 原始索引 i —— 分组只改"显示顺序", 不改 id,
    #    否则 _on_toggle_app(idx) 写回 cfg_apps[idx] 会勾错软件(索引错位)。
    try:
        import pair_detect as pd
        _results = getattr(fwd, "_pair_results", []) or []
        smap = pd.target_status_map(_results)
        # v0.4.29 角标+建议并存:
        #   ⚠撞键角标 = 出厂默认键(legacy_key)推导, 提醒"没改之前这四个默认都抢右Alt";
        #   → 建议设成 X = 钦定注入键(key_setup_hints), 告诉用户具体改成什么。
        #   两者一个说问题一个说解法, 只加在"可用且勾选"的软件行尾, 不覆盖勾选/状态。
        #   勾选态作参数 —— 取消勾选的软件角标和建议当场一起消失。
        khints = pd.key_setup_hints(_results, getattr(fwd, "_app_enabled", None))
        cmarks = pd.legacy_conflict_marks(_results, getattr(fwd, "_app_enabled", None))
        buckets = {c: [] for c in pd.CATEGORY_ORDER}
        for i, a in enumerate(getattr(fwd, "apps", []) or []):
            if not isinstance(a, dict):
                continue
            nm = str(a.get("name") or a.get("title_contains") or f"应用{i+1}")
            cat = pd.category_of(nm)
            mark = "✓" if fwd._app_enabled.get(nm, True) else "✗"
            st = smap.get(nm, "")
            label = f"{mark} {nm}" + (f" · {st}" if st else "")
            # 出厂默认撞键角标: 状态后先加 ⚠右Alt撞键
            if nm in cmarks and st == "可用":
                label += f" ⚠{cmarks[nm]}撞键"
            # 改键引导: 角标后再加 → 建议设成 X（设置路径）
            if nm in khints and st == "可用":
                label += f" → {khints[nm]}"
            buckets.setdefault(cat, []).append((IDM_TOGGLE_BASE + i, label))
        for cat in pd.CATEGORY_ORDER:
            grp = buckets.get(cat) or []
            if not grp:
                continue  # 空分组不显示标题, 免得留个空壳
            items.append((IDM_STATUS, f"── {cat} ──"))
            items.extend(grp)
    except Exception:
        pass
    if items:
        items.append((0, MENU_SEPARATOR))
    # 副机详情(灰字, 不可点): IP/可达性/推流状态。避免首屏过长又想看细节。
    try:
        items.extend(_tray_peer_detail_lines())
        items.append((0, MENU_SEPARATOR))
    except Exception:
        pass
    # v0.4.28: 撞键组说明/独立 advice 灰字段已删除 —— 引导改为行尾内联(见上),
    #   菜单更短, 不再有底部一大坨说明。key_conflicts 仍保留供静态分析/测试用。
    # v0.4.31: 名单外兜底切换已砍(用户拍板不需要在没适配的软件里说话) → 删掉
    # 「语音键切换」按钮。底层 ENGINES/_on_engine 保留(豆包配置引导仍要用)。
    # 「检查哪些软件能用」保留, 用户说留待以后迭代。
    try:
        items.append((IDM_DETECT, "检查哪些软件能用"))
        for i, (nm, _url) in enumerate(getattr(fwd, "_pair_guides", []) or []):
            items.append((IDM_GUIDE_BASE + i, f"配置 {nm}…（打开设置页）"))
    except Exception:
        pass
    items.append((0, MENU_SEPARATOR))
    items.append((IDM_CFG, "打开配置文件…"))
    items.append((IDM_SCAN, "找其他电脑"))
    return items


if __name__ == "__main__":
    main()
