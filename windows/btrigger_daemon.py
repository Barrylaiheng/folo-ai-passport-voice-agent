#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B 机触发助手(btrigger_daemon): 接收 A 机跨机直通的触发事件, 在 B 机本地注入。

背景(联调事件簿 §11.3, 2026-10-27): 双机场景原路径 = A 机注入 Ctrl+D →
DeskFlow 按光标转发, 光标状态/焦点脱节时 Passport 触发失灵。根治 = A 机转发器
把触发事件经本助手直通到 B 机本地注入, 按键路径与光标所在屏幕解耦。
音频链路(VBAN → CABLE)不变, 本助手只管"按键"这半边。

协议(与 hotkey_forwarder.py 的 CrossTriggerSender 契约一致, 改一侧必须同步另一侧):
    UDP 0.0.0.0:33334(A 机默认目标端口, 独立于设备通道 33333 / VBAN 6980)
    报文 = [0x21][UTF-8 JSON 行][4B FNV-1a 令牌尾(仅 token 非空时存在)]
    事件:
      {"event":"voice_key","phase":"start"} → 注入一次语音键(开始录音, toggle)
      {"event":"voice_key","phase":"stop"}  → 再注入一次(停止录音)
      {"event":"enter"}                     → 注入回车(确认发送)

安全:
    - --token 非空时校验 4B 令牌尾(与 A 机 cross_trigger.token 一致), 不匹配丢弃;
    - 来源白名单: --allow IP 锁死; 否则学习首个通过校验的来源, 之后仅收该来源;
    - 误注入防线: 多 App 路由表(voice-config.json 的 apps, 与 A 机同构)匹配
      前台才注入; 未命中则确定性找回已配置 App(见下)。

v0.4.4 多 App 跟随焦点(2026-11-02, 根治「光标在 TRAE 按键被拽去 WorkBuddy」):
    旧版只认 --app-substr 单 App 且未命中就强激活 WorkBuddy —— 光标在 TRAE
    里按 AI Passport 会被整体拽走。新版与 A 机 hotkey_forwarder 的 apps 表
    同构: 前台命中谁 → 注入谁的语音键(不动焦点); 未命中 → 找回上次会话
    App(锚点) 或配置顺序第一个有窗口的; 停录(stop)永远回到开录的那个 App
    (即使松手前焦点已被别处抢走)。回车事件同样跟随, 附 1.2s 去抖。

v0.4.5 重启/换网自愈(2026-11-30, 根治「重启后 A 端显示的 IP 对不上、按键
和音频同时失灵」):
    ① beacon 改为**按网卡逐个绑定发送**, 报文里的 "ip" 恒等于该包源地址,
       多网卡(有线/热点/VPN)时每块网卡各发一份, 不再只报默认路由那个;
    ② 新增探测应答 0x23 → 0x24(原样回显 2B 随机数), 供 A 机判断"到底通不通";
    ③ 学习来的来源白名单不再永久锁死: 带令牌时令牌对即改认新来源, 无令牌时
       旧来源静默超过 LEARN_TTL(120s) 后改认 —— A 机换 IP 不再静默丢按键。

用法(B 机, 纯标准库零依赖):
    python btrigger_daemon.py                          # 自动加载同目录 voice-config.json
    python btrigger_daemon.py --token mysecret --allow 192.168.110.127
    python btrigger_daemon.py --dry-run                # 只解析打印, 不注入(自测)
    python btrigger_daemon.py --install-startup        # 写登录自启脚本并退出
日志: 同目录 btrigger.log(直写文件, 兼容窗口化运行)。
"""
import argparse
import ctypes
import json
import os
import socket
import sys
import threading
import time

# 同目录公共模块(DeskFlow 名字的单一真源): A 机与 B 机必须用同一套读法,
# 否则又会出现"一边读到屏幕名、一边只报计算机名"的静默失效(2026-11-30)。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import deskflow_name  # noqa: E402

CROSS_EVT_TYPE = 0x21
DEFAULT_PORT = 33334
RECV_BUF = 1024
BEACON_TYPE = 0x22            # B 机助手广播 beacon: A 机据此自动发现, 与设备 0x01-0x04 / 触发 0x21 区分
DEFAULT_BEACON_PORT = 33335
PROBE_TYPE = 0x23             # A→B 可达性探测(v0.4.5): [0x23][2B 随机数]
PONG_TYPE = 0x24              # B→A 应答: [0x24][同一 2B 随机数]
LEARN_TTL = 120.0             # 学习来的来源 IP 超过这么久无有效报文 → 允许被新来源替换


def _deskflow_screen_name():
    """本机在 DeskFlow 里的屏幕名, 供 beacon 宣告(读法见 deskflow_name 模块)。

    2026-11-30 客服机事故根因: A 机拿"DeskFlow 屏幕名"去匹配 beacon 里的
    "Windows 计算机名", 两者只有在默认配置下才相等。客服机屏幕名
    `guestservis`、计算机名 `WIN-20261110IRL` → 永远匹配不上 → 焦点判定静默
    失效 → 按键全在本机注入 → A 机一个 0x21 都不发(抓包三次零包)。

    v0.4.7 读法收敛到 deskflow_name(单一真源), 优先级:
      Deskflow.conf [core] computerName > server.conf links 首名 > client ini
    并补齐 %LOCALAPPDATA% 与 Deskflow.conf(1.27 主配置, 旧实现只 glob *.ini
    等于在 1.27 上完全读不到)。读不到返回空串: 旧版 A 仍能按计算机名匹配。
    """
    try:
        return deskflow_name.local_screen_name()
    except Exception as e:      # 名字读不到不能拖垮 beacon 广播
        vlog(f"[beacon] 读 DeskFlow 屏幕名失败({e}), 本次只宣告计算机名")
        return ""


def _local_ipv4s():
    """本机全部局域网 IPv4(排除回环, 去重保序)。

    2026-11-30 事故: 旧实现只 `connect(("8.8.8.8", 80))` 取默认路由源地址,
    B 机重启后 WiFi 抢到默认路由 → 自报 192.168.31.154, 而 A 机在同一条
    192.168.110.x 网段上, 两者根本不通 → A 机推流/按键全进黑洞。
    多网卡机器必须把所有网卡都宣告出去(以各网卡自身为源发广播)。
    """
    ips = []
    try:
        for fam, _, _, _, sa in socket.getaddrinfo(
                socket.gethostname(), None, socket.AF_INET):
            if sa and sa[0] and sa[0] not in ips:
                ips.append(sa[0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))   # 不发包, 只问路由表选哪个源地址
            ip = s.getsockname()[0]
            if ip and ip not in ips:
                ips.append(ip)
        finally:
            s.close()
    except Exception:
        pass
    return [ip for ip in ips if ip and not ip.startswith("127.")]


def get_local_ip():
    """本机局域网 IPv4(单值, 兼容旧调用: 默认路由那个, 无则取第一个)。"""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        ips = _local_ipv4s()
        return ips[0] if ips else "127.0.0.1"

def may_relearn(tail, data, learned_at, now=None):
    """A 机换 IP 后, 是否允许把「学习来的来源」改认到新来源 IP。

    带令牌(tail 非空): 令牌尾匹配即可**立即**改认 —— 令牌才是身份, IP 只是
    路由; A 机重启换网令牌不变, 立即恢复。无令牌: 只有旧来源静默超过
    LEARN_TTL 才改认, 避免"局域网里谁先来谁顶替"。
    """
    now = time.time() if now is None else now
    if tail:
        return len(data) > 5 and data[-4:] == tail
    return (now - learned_at) > LEARN_TTL


# ---------------------------------------------------------------- 日志 ------

_LOG = None


def _app_dir():
    """程序所在目录: 冻结后 __file__ 指向 _internal/, 日志/配置必须落在 exe 旁边。

    2026-11-30 实测: onedir 冻结版 `__file__` = `<dist>/_internal/btrigger_daemon.py`,
    于是 btrigger.log 被写进 _internal/(用户和文档都去 exe 同目录找, 找不到)。
    冻结态一律以 sys.executable 所在目录为准。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def vlog(msg):
    """直写文件日志(窗口化/无控制台运行时 stdout 是黑洞, 教训见 vban_sender)。"""
    global _LOG
    line = time.strftime("[%Y-%m-%d %H:%M:%S] ") + str(msg)
    try:
        print(line)
    except Exception:
        pass
    if _LOG is None:
        try:
            _LOG = open(os.path.join(_app_dir(), "btrigger.log"), "a",
                        encoding="utf-8")
        except Exception:
            return
    try:
        _LOG.write(line + "\n")
        _LOG.flush()
    except Exception:
        pass


# ------------------------------------------------- 令牌(与发送端同构) -------

def _fnv1a4(token):
    """令牌字符串 → 4 字节校验尾(FNV-1a 32bit, 与 udp_transport 同构)。"""
    h = 0x811C9DC5
    for ch in str(token).encode("utf-8"):
        h ^= ch
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h.to_bytes(4, "little")


# ------------------------------------------------ 按键注入(ctypes) ---------

# VK + 扫描码(标准 PS/2 set 1)。只需修饰键(ctrl/alt/shift/win)+ 常用主键。
VK_SCAN = {
    "ctrl": (0x11, 0x1D, False), "control": (0x11, 0x1D, False),
    "alt": (0x12, 0x38, False), "shift": (0x10, 0x2A, False),
    "win": (0x5B, 0x5B, True),
    "enter": (0x0D, 0x1C, False), "return": (0x0D, 0x1C, False),
    "d": (0x44, 0x20, False), "v": (0x56, 0x2F, False), "h": (0x48, 0x23, False),
    "f6": (0x75, 0x40, False),
}


def resolve_key_spec(spec):
    """\"ctrl+d\" → [(name, vk, scan, extended)] 序列(修饰键在前, 主键最后)。"""
    keys = [k.strip().lower() for k in str(spec).split("+") if k.strip()]
    out = []
    for k in keys:
        if k not in VK_SCAN:
            raise ValueError(f"未知键名: {k} (支持: {', '.join(sorted(VK_SCAN))})")
        vk, scan, ext = VK_SCAN[k]
        out.append((k, vk, scan, ext))
    return out


def _send_key(vk, scan, extended, up):
    """VK 方式注入(2026-10-28 v0.4.2, 联调事件簿 §14 定案)。

    旧版用 SendInput+KEYEVENTF_SCANCODE(扫描码, 最接近真实键盘)——B 机
    实证 17:12 三对注入全部到达但 WorkBuddy 录音键不激活; 同机打补丁改
    keybd_event(VK 方式)后立即可用。WorkBuddy 的热键处理对扫描码注入
    不敏感(疑似按 VK/低级钩子过滤), 故本助手固定 keybd_event。
    注意: A 机 hotkey_forwarder 自身注入不动(本机直注路径实证可用)。
    """
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_EXTENDEDKEY = 0x0001
    flags = KEYEVENTF_EXTENDEDKEY if extended else 0
    if up:
        flags |= KEYEVENTF_KEYUP
    ctypes.windll.user32.keybd_event(vk, scan, flags, 0)


def tap_key(spec, action=""):
    """完整按下一组键再抬起(toggle 语义: WorkBuddy 按一次开/再按一次关)。"""
    keys = resolve_key_spec(spec)
    for _n, vk, scan, ext in keys:
        _send_key(vk, scan, ext, up=False)
        time.sleep(0.02)
    for _n, vk, scan, ext in reversed(keys):
        _send_key(vk, scan, ext, up=True)
    vlog(f"[key] 注入 {spec} ({action})")


# 全局键兜底(路线A)用长按型: 开录按下保持, 停录抬起(与 A 机 _press_hold 对齐)。
_held_key = {"keys": None, "spec": ""}


def press_hold_key(spec, action=""):
    """按下并保持一组键(微信 Ctrl+Win 等"按住说话"全局语音键)。"""
    if _held_key["keys"] is not None:
        return  # 已按住, 防重复(漏收停录兜底)
    keys = resolve_key_spec(spec)
    for _n, vk, scan, ext in keys[:-1]:
        _send_key(vk, scan, ext, up=False)
        time.sleep(0.02)
    _n, vk, scan, ext = keys[-1]
    _send_key(vk, scan, ext, up=False)
    _held_key["keys"] = keys
    _held_key["spec"] = spec
    vlog(f"[key] {spec} 按住(全局键兜底, 开录; {action})")


def release_hold_key(action=""):
    """抬起按住中的全局语音键(停录/断链/退出都须调用, 防组合键卡死)。"""
    keys = _held_key["keys"]
    if not keys:
        return
    _n, vk, scan, ext = keys[-1]
    _send_key(vk, scan, ext, up=True)
    for _n, vk, scan, ext in reversed(keys[:-1]):
        _send_key(vk, scan, ext, up=True)
    spec = _held_key["spec"]
    _held_key["keys"] = None
    _held_key["spec"] = ""
    vlog(f"[key] {spec} 抬起(全局键兜底, {action or '停录'})")


# ------------------------------------------------ 前台窗口判定 --------------

def get_foreground_title():
    """前台窗口标题 + 进程 exe 名(判 app 匹配用; 失败返回 ("",""))。"""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "", ""
        buf = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(hwnd, buf, 256)
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        try:
            k32 = ctypes.windll.kernel32
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False,
                                pid.value)
            if h:
                pbuf = ctypes.create_unicode_buffer(512)
                size = ctypes.c_ulong(512)
                if k32.QueryFullProcessImageNameW(h, 0, pbuf, ctypes.byref(size)):
                    exe = os.path.basename(pbuf.value)
                k32.CloseHandle(h)
        except Exception:
            pass
        return buf.value, exe
    except Exception:
        return "", ""


def app_matches(app_substr, title, exe):
    """前台标题或进程名包含 app_substr 即命中(大小写不敏感)。"""
    s = str(app_substr or "").strip().lower()
    if not s:
        return True
    return s in (title or "").lower() or s in (exe or "").lower()


def match_app(apps, title, exe):
    """apps 路由表匹配(与 A 机 hotkey_forwarder 同构): title_contains /
    exe_contains 任一命中即返回该 App(大小写不敏感, 按配置顺序取首个)。

    入参 apps 的元素就是 voice-config.json apps[] 原始 dict(cdp_port 等
    B 机用不到的字段原样保留、忽略), 返回值是列表内同一对象 —— 调用方
    可用 `is` 判"前台命中的就是目标 App"。
    """
    t = (title or "").lower()
    e = (exe or "").lower()
    for a in apps or []:
        tc = str(a.get("title_contains") or "").strip().lower()
        ec = str(a.get("exe_contains") or "").strip().lower()
        if (tc and tc in t) or (ec and ec in e):
            return a
    return None


# ------------------------------------------------ Agent 窗口找回/激活 -------
# v0.4.1(2026-10-28 B 机联调回执 13.3): 直通解决「按键跨机送达」后,
# 还剩「前台不是 Agent / Agent 窗口在后台」导致注入落空。
# v0.4.4(2026-11-02): 升级为多 App 版 —— 按 App 路由表(dict)找窗口/激活,
# 找回目标 = 上次会话 App(锚点) > 配置顺序第一个有窗口的。

def _hwnd_exe_name(hwnd):
    """窗口所属进程 exe 文件名(exe_contains 匹配用; 失败返回 "")。"""
    try:
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = ctypes.c_ulong(512)
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
        finally:
            k32.CloseHandle(h)
    except Exception:
        pass
    return ""


def find_app_window(app):
    """枚举顶层可见窗口, 返回第一个命中该 App(title_contains / exe_contains
    任一)的 hwnd(找不到 0)。"""
    tc = str(app.get("title_contains") or "").strip().lower()
    ec = str(app.get("exe_contains") or "").strip().lower()
    if not tc and not ec:
        return 0
    user32 = ctypes.windll.user32
    found = []

    def _cb(hwnd, _lparam):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            t = (buf.value or "").lower()
            if tc and tc in t:
                found.append(hwnd)
                return False
            if ec and ec in _hwnd_exe_name(hwnd).lower():
                found.append(hwnd)
                return False
        except Exception:
            pass
        return True

    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                              ctypes.c_void_p)(_cb)
    try:
        user32.EnumWindows(proc, 0)
    except Exception:
        pass
    return found[0] if found else 0


def activate_hwnd(hwnd):
    """激活窗口(最小化先还原; SetForegroundWindow 受前台锁限制, 先模拟一次
    ALT 按放解锁)。返回是否成功。"""
    user32 = ctypes.windll.user32
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)           # SW_RESTORE
            time.sleep(0.05)
        user32.keybd_event(0x12, 0, 0, 0)        # ALT down: 解前台锁
        user32.keybd_event(0x12, 0, 2, 0)        # ALT up
        ok = bool(user32.SetForegroundWindow(hwnd))
        time.sleep(0.08)
        return ok
    except Exception as e:
        vlog(f"[focus] 激活异常: {e}")
        return False


def resolve_voice_target(apps, last):
    """前台未命中时的确定性找回(与 A 机 _recover_agent 同语义):
    ① 上次会话 App(锚点, 窗口仍在才用); ② 按配置顺序第一个有窗口的。"""
    if last is not None and find_app_window(last):
        return last
    for a in apps:
        if a.get("voice_key") and find_app_window(a):
            return a
    return None


# ------------------------------------------------ 主循环 -------------------

def main():
    ap = argparse.ArgumentParser(description="B 机触发助手(接收 A 机直通事件并本地注入)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT,
                    help=f"监听端口(默认 {DEFAULT_PORT}, 须与 A 机 cross_trigger.port 一致)")
    ap.add_argument("--token", default="", help="配对令牌(与 A 机 cross_trigger.token 一致; 留空不校验)")
    ap.add_argument("--allow", default="", help="来源 IP 白名单(如 A 机 192.168.110.127); 留空=学习首个合法来源")
    ap.add_argument("--app-substr", default="WorkBuddy",
                    help="前台窗口/进程须包含此子串才注入语音键(默认 WorkBuddy)")
    ap.add_argument("--voice-key", default="ctrl+d",
                    help="语音键(默认 ctrl+d, 与 A 机 apps 配置一致)")
    ap.add_argument("--config", default="",
                    help="App 路由表 JSON 路径(默认自动找 exe 同目录 "
                         "voice-config.json; 其 apps 表存在时优先于 "
                         "--app-substr 单 App 兜底)")
    ap.add_argument("--enter-key", default="enter", help="回车事件注入的键(默认 enter)")
    ap.add_argument("--dry-run", action="store_true",
                    help="只解析事件并打印, 不真正注入(链路自测用)")
    ap.add_argument("--install-startup", action="store_true",
                    help="在启动文件夹写登录自启 .bat 后退出")
    ap.add_argument("--beacon-port", type=int, default=DEFAULT_BEACON_PORT,
                    help="广播 beacon 端口(默认 33335, 供 A 机自动发现; 0=关闭)")
    args = ap.parse_args()

    # ---- App 路由表: voice-config.json 的 apps(与 A 机同构) > 单 App 兜底 ----
    apps = []
    cfg_path = str(args.config or "").strip()
    if not cfg_path:
        cand = os.path.join(_app_dir(), "voice-config.json")
        if os.path.isfile(cand):
            cfg_path = cand
    if cfg_path and os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            for a in (cfg.get("apps") or []):
                if isinstance(a, dict) and str(a.get("voice_key") or "").strip():
                    apps.append(a)
            vlog(f"[cfg] App 路由表({len(apps)} 个, 来自 {cfg_path}): "
                 + ", ".join(f"{a.get('title_contains') or a.get('exe_contains')}"
                             f"→{a.get('voice_key')}" for a in apps))
        except Exception as e:
            vlog(f"[cfg] 解析 {cfg_path} 失败({e}); 落到单 App 兜底")
    if not apps:
        apps = [{"title_contains": args.app_substr, "exe_contains": args.app_substr,
                 "voice_key": args.voice_key}]
        vlog(f"[cfg] 无 App 路由表, 单 App 兜底: {args.app_substr!r} → "
             f"{args.voice_key!r}")
    # 路线A·全局键兜底(v0.4.8, 与 A 机同构): 前台未命中任何已启用 App 时注入。
    fb = {}
    if cfg_path and os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                fb = (json.load(f) or {}).get("voice_fallback") or {}
        except Exception:
            fb = {}
    fb_enabled = bool(fb.get("enabled", True)) if isinstance(fb, dict) else True
    fb_key = str((fb.get("key") or "ctrl+win") if isinstance(fb, dict) else "ctrl+win")
    fb_mode = str((fb.get("mode") or "hold") if isinstance(fb, dict) else "hold")
    vlog(f"[cfg] 全局键兜底: {'开' if fb_enabled else '关'} "
         f"key={fb_key} mode={fb_mode}")

    if args.install_startup:
        startup = os.path.join(os.environ.get("APPDATA", ""),
                               "Microsoft", "Windows", "Start Menu",
                               "Programs", "Startup")
        bat = os.path.join(startup, "btrigger_daemon.bat")
        os.makedirs(os.path.dirname(bat), exist_ok=True)   # 兜底: 启动目录不存在时先建
        if getattr(sys, "frozen", False):
            # 冻结 exe 自包含: 自启行只跑 exe 本身, 绝不写脚本位置参数
            # (否则 exe 启动时把这串 _internal/btrigger_daemon.py 当位置参数
            #  交给 argparse → "unrecognized arguments" → exit 2, 开机自启崩)
            prog = f'"{sys.executable}"'
        else:
            # 源码模式(python btrigger_daemon.py): 需要脚本位置参数
            prog = f'"{sys.executable}" "{os.path.abspath(__file__)}"'
        # 自启行只含运行时参数, 不得含 --install-startup(否则递归自启)
        with open(bat, "w", encoding="gbk", errors="replace") as f:
            f.write(f'@echo off\r\nstart "" /min {prog} '
                    f'--token "{args.token}" '
                    f'--allow "{args.allow}" --app-substr "{args.app_substr}" '
                    f'--voice-key "{args.voice_key}" --port {args.port}\r\n')
        print(f"已写登录自启: {bat}")
        return

    tail = _fnv1a4(args.token) if str(args.token).strip() else b""
    allow = str(args.allow).strip()
    learned = None        # 学习到的合法来源 IP
    learned_at = 0.0      # 该来源最后一次有效报文时刻(A 机换 IP 时据此自愈)
    bogus = 0
    last_ref = {"a": None}   # 上次语音会话的 App(停录/找回锚点, 停录必回它)
    last_enter = {"t": 0.0}  # 回车去抖

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("0.0.0.0", args.port))
    except OSError as e:
        vlog(f"绑定 UDP {args.port} 失败: {e} (助手是否已在运行?)")
        sys.exit(1)
    vlog(f"btrigger_daemon 启动: 监听 0.0.0.0:{args.port} "
          f"app={args.app_substr!r} voice_key={args.voice_key} "
          f"token={'开' if tail else '关'} allow={allow or '(学习首个来源)'} "
          f"dry_run={args.dry_run}")

    # ---- B 机助手 beacon 广播(供 A 机自动发现/配对, 免手填 IP) ----
    # 2026-11-30 重写: 原来只发一个包、自报默认路由地址, B 机多网卡时会报错
    # 网卡。现在按网卡逐个「绑定该网卡本地地址 → 发全局广播」, 这样每个包的
    # **源地址恒等于该网卡地址**, 报文里的 "ip" 也随之写该网卡地址, 与源地址
    # 永远一致(A 机新旧版本都不会被误导)。A 机侧仍以包源地址为准(v0.4.5)。
    _beacon_stop = threading.Event()
    if args.beacon_port and args.beacon_port > 0:
        _bp = args.beacon_port

        def _beacon_socks():
            """为每块网卡建一个绑定该网卡地址的广播 socket: {本地IP: sock}。"""
            out = {}
            for lip in (_local_ipv4s() or [""]):
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    if lip:
                        s.bind((lip, 0))   # 绑定 = 强制该包走这块网卡
                    out[lip] = s
                except Exception as e:
                    vlog(f"[beacon] 网卡 {lip or '(默认)'} 广播 socket 建立失败: {e}")
            return out

        def _beacon_loop():
            socks = {}
            last_scan = 0.0
            screen_cache = ("", 0.0)
            while not _beacon_stop.is_set():
                now = time.monotonic()
                if now - last_scan > 15:      # 网卡/IP 变了(重启换网)能自愈
                    last_scan = now
                    for s in socks.values():
                        try:
                            s.close()
                        except Exception:
                            pass
                    socks = _beacon_socks()
                    vlog(f"[beacon] 广播网卡: "
                         f"{', '.join(k or '(默认)' for k in socks) or '无'}")
                # DeskFlow 屏幕名读 ini, 缓存 60s 足够(配置很少变)
                if now - screen_cache[1] > 60:
                    screen_cache = (_deskflow_screen_name(), now)
                    if screen_cache[0]:
                        same = screen_cache[0].lower() == socket.gethostname().lower()
                        vlog(f"[beacon] 我的 DeskFlow 屏幕名: {screen_cache[0]}"
                             + ("" if same else
                                f" (≠ 计算机名 {socket.gethostname()}, 两个名字都宣告)"))
                    else:
                        vlog("[beacon] 未读到 DeskFlow 屏幕名(Deskflow.conf 的 "
                             "[core] computerName / server.conf / client ini 都没有)"
                             "—— 只能按 Windows 计算机名匹配, 两者不同则跨机路由失效")
                for lip, s in list(socks.items()):
                    pkt = (bytes((BEACON_TYPE,))
                           + json.dumps({"role": "btrigger",
                                         "host": socket.gethostname(),
                                         "screen": screen_cache[0],
                                         "ip": lip or get_local_ip(),
                                         "ips": list(socks),
                                         "port": args.port}).encode("utf-8"))
                    try:
                        s.sendto(pkt, ("255.255.255.255", _bp))
                    except Exception as e:
                        vlog(f"[beacon] 网卡 {lip or '(默认)'} 广播失败: {e}")
                _beacon_stop.wait(2.0)

        threading.Thread(target=_beacon_loop, daemon=True).start()

    sock.settimeout(5.0)
    while True:
        try:
            data, addr = sock.recvfrom(RECV_BUF)
        except socket.timeout:
            continue
        except OSError:
            break
        src = addr[0]
        if not data:
            continue
        # ---- 可达性探测(0x23): 只回显, 不执行任何动作 ----
        # 探测本身不构成危险动作(等价 ICMP echo), 故不受来源白名单限制:
        # A 机换了 IP 也能拿到"路通/不通"的真实结论, 而不是一片沉默。
        if data[0] == PROBE_TYPE and len(data) >= 3:
            try:
                sock.sendto(bytes((PONG_TYPE,)) + data[1:3], addr)
            except Exception as e:
                vlog(f"[probe] 应答 {src} 失败: {e}")
            continue
        # ---- 来源白名单(v0.4.5: 学习来的来源可自愈) ----
        if allow and src != allow:
            bogus += 1
            if bogus <= 3 or bogus % 50 == 0:
                vlog(f"[sec] 丢弃非白名单来源 {src} (累计 {bogus})"
                     f" —— 若 A 机 IP 已变, 请改 --allow 或留空改用学习模式")
            continue
        if not allow and learned is not None and src != learned:
            # A 机重启/DHCP 换 IP 后, 旧 learned 会让按键静默失效(音频走 VBAN
            # 不受影响, 极难察觉)。带令牌时只要令牌对就立即改认新来源; 无令牌
            # 时只在旧来源静默超过 LEARN_TTL 后才改认, 不放大被冒用风险。
            may = may_relearn(tail, data, learned_at)
            if may:
                vlog(f"[sec] 来源变更 {learned} → {src}, 重新学习"
                     f"({'令牌校验通过' if tail else '旧来源已静默超时'})")
                learned = src
                learned_at = time.time()
            else:
                bogus += 1
                if bogus <= 3 or bogus % 50 == 0:
                    vlog(f"[sec] 丢弃陌生来源 {src} (已锁定 {learned}, "
                         f"累计 {bogus})")
                continue
        # ---- 报文解析 ----
        if data[0] != CROSS_EVT_TYPE:
            bogus += 1
            continue
        body = data[1:]
        if tail:
            if len(body) <= 4 or body[-4:] != tail:
                bogus += 1
                if bogus <= 3 or bogus % 50 == 0:
                    vlog(f"[sec] 令牌不匹配来自 {src} (累计 {bogus})")
                continue
            body = body[:-4]
        try:
            ev = json.loads(body.decode("utf-8").strip())
        except (UnicodeDecodeError, json.JSONDecodeError):
            bogus += 1
            continue
        if not isinstance(ev, dict):
            continue
        if learned is None and not allow:
            learned = src
            learned_at = time.time()
            vlog(f"[sec] 已学习并锁定来源 {learned}")
        else:
            learned_at = time.time()   # 有效报文刷新"旧来源仍活跃"时间
        # ---- 事件执行 ----
        name = str(ev.get("event") or "")
        if name == "voice_key":
            phase = str(ev.get("phase") or "start")
            # 停录优先: 若开录走的是全局键兜底(hold 型), 抬键即停, 与前台是谁无关
            # —— 全局抬键是键盘状态操作, 抢先处理避免后续找回/注入多余动作。
            if _held_key["keys"] is not None and phase == "stop":
                release_hold_key(f"直通 {phase}")
                last_ref["a"] = None
                continue
            title, exe = get_foreground_title()
            fg = match_app(apps, title, exe)
            # 前台命中应用但被勾选栏禁用 → 不唤醒, 视为未命中
            if fg is not None:
                fn = str(fg.get("name") or fg.get("title_contains") or "")
                if fn and fg.get("enabled", True) is False:
                    fg = None
            # 停录永远回到开录的那个 App(松手前焦点被抢也不丢停录键);
            # 开录跟随前台(光标在谁那里就录进谁), 未命中才确定性找回。
            if phase == "stop" and last_ref["a"] is not None:
                target = last_ref["a"]
            elif fg is not None:
                target = fg
            else:
                target = resolve_voice_target(apps, last_ref["a"])
            if target is None:
                # 路线A·全局键兜底: 前台不属于任何已启用 App 且无找回目标时,
                # 注入系统级语音键(默认 ctrl+win, hold 型), 让软件自己转文字。
                if fb_enabled:
                    if phase == "stop":
                        release_hold_key(f"直通 {phase}")
                    else:
                        if fb_mode == "hold":
                            press_hold_key(fb_key, f"直通 {phase} 前台={title!r}")
                        else:
                            tap_key(fb_key, f"直通 {phase} 全局键兜底")
                        last_ref["a"] = {"_fallback": True, "voice_key": fb_key}
                    vlog(f"[evt] voice_key/{phase} → 全局键兜底 {fb_key}({fb_mode})")
                else:
                    vlog(f"[evt] voice_key/{phase} 跳过: 前台 {title!r} 未配置"
                         f"且全局键兜底已关闭")
                continue
            if target.get("_fallback"):
                # 开录时落在兜底、停录又没抢先抬键的兜底(如 stop 但 last_ref 指兜底)
                if phase == "stop":
                    release_hold_key(f"直通 {phase}")
                else:
                    press_hold_key(fb_key, f"直通 {phase}")
                last_ref["a"] = target
                continue
            if target is fg:
                if args.dry_run:
                    vlog(f"[dry] voice_key/{phase}: 前台 {title!r} 命中 "
                         f"{target.get('title_contains') or target.get('exe_contains')!r}"
                         f" → 注入 {target['voice_key']}(不动焦点)")
                    continue
                tap_key(target["voice_key"], f"直通 {phase} 前台={title!r}")
            else:
                if args.dry_run:
                    vlog(f"[dry] voice_key/{phase}: 前台 {title!r} 未命中 → "
                         f"找回 {target.get('title_contains')!r} → "
                         f"注入 {target['voice_key']}")
                    continue
                hwnd = find_app_window(target)
                if not hwnd or not activate_hwnd(hwnd):
                    vlog(f"[evt] voice_key/{phase} 跳过: "
                         f"{target.get('title_contains')!r} 窗口不存在或激活失败")
                    continue
                fk = str(target.get("focus_key") or "").strip()
                if fk:
                    # 光切窗口不够的 Agent(聊天框是 webview)需先聚焦输入框
                    time.sleep(0.2)
                    tap_key(fk, "聚焦聊天输入框(focus_key)")
                    time.sleep(0.3)
                tap_key(target["voice_key"],
                        f"直通 {phase} (找回 {target.get('title_contains')!r})")
            last_ref["a"] = target
        elif name == "enter":
            now = time.monotonic()
            if now - last_enter["t"] < 1.2:
                vlog("[evt] 忽略重复回车(1.2s 去抖)")
                continue
            last_enter["t"] = now
            title, exe = get_foreground_title()
            fg = match_app(apps, title, exe)
            target = fg if fg is not None else resolve_voice_target(apps,
                                                                    last_ref["a"])
            if target is None:
                vlog(f"[evt] enter 跳过: 前台 {title!r} 未配置且找不到"
                     f"任何已配置 App 窗口")
                continue
            if target is fg:
                if args.dry_run:
                    vlog(f"[dry] enter: 前台 {title!r} 命中 → 注入回车(不动焦点)")
                    continue
                tap_key(args.enter_key, f"直通回车 前台={title!r}")
            else:
                if args.dry_run:
                    vlog(f"[dry] enter: 前台 {title!r} 未命中 → 找回 "
                         f"{target.get('title_contains')!r} → 注入回车")
                    continue
                hwnd = find_app_window(target)
                if not hwnd or not activate_hwnd(hwnd):
                    vlog("[evt] enter 跳过: Agent 窗口不存在或激活失败")
                    continue
                tap_key(args.enter_key,
                        f"直通回车 (找回 {target.get('title_contains')!r})")
        else:
            vlog(f"[evt] 未知事件 {name!r} 来自 {src}, 忽略")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        vlog("btrigger_daemon 停止")
