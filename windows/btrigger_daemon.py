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
import tray_icon      # noqa: E402  (v0.1.0 B 机托盘, 纯标准库; 顶层静态 import 保证 PyInstaller 收进 exe)

CROSS_EVT_TYPE = 0x21
DEFAULT_PORT = 33334
RECV_BUF = 1024
BEACON_TYPE = 0x22            # B 机助手广播 beacon: A 机据此自动发现, 与设备 0x01-0x04 / 触发 0x21 区分
DEFAULT_BEACON_PORT = 33335
PROBE_TYPE = 0x23             # A→B 可达性探测(v0.4.5): [0x23][2B 随机数]
PONG_TYPE = 0x24              # B→A 应答: [0x24][同一 2B 随机数]
LEARN_TTL = 120.0             # 学习来的来源 IP 超过这么久无有效报文 → 允许被新来源替换

# ---- v0.1.0 B 机托盘共享状态(主循环写, 托盘线程读) ----
# 用户最看重"话打到哪个软件", 其次"主机连没连上"。这些信号 B 机助手本来就有
# (注入前的 match_app/learned), 只做导出, 不新造数据、不显示假状态:
#   target   : 最近一次真正注入的目标(软件名, 或"系统语音键(兜底)")
#   target_at: 最近一次注入时刻(time.time(), 供"多久前"显示)
#   peer_ip  : 已配对的 A 机来源 IP(= learned)
#   peer_at  : 最近一次收到 A 机有效事件的时刻(= learned_at)
#   ident    : 本机身份标签(默认机器名; 显示时固定冠"分机", 绝不写"主机")
# 声音通断不在此列: 音频走 VBAN→CABLE 独立链路, 本助手只管按键那半边, 碰不到。
_tray_state = {"target": "", "target_at": 0.0,
               "peer_ip": "", "peer_at": 0.0, "ident": ""}


def tray_status_lines(state, now=None, role="分机"):
    """生成 B 机托盘状态行(纯函数, 可单测)。优先级按用户拍板:

    第 1 行 = 话打到哪个软件(P0, 最重要);
    第 2 行 = 分机视角设备树根: "本机 ● 分机 <id> · 当前"(固定"分机", 不能出现
              "主机"——B777 里显示主机是错的), 对齐 A 机"本机 ● 主机 · 当前";
    第 3 行 = └─ 主机连通(P1, 用真实 learned/learned_at, 不造假二态)。

    设备树只有两行(B 机只收 A 机一个上级、不挂副机); 主机显示 IP 因 A 机
    发包不带机器名。state 缺字段/空值都能安全显示, 不抛异常(托盘线程里异常会被吞)。
    """
    state = state if isinstance(state, dict) else {}
    now = time.time() if now is None else now

    def _age(ts):
        if not ts:
            return ""
        s = max(0, int(now - float(ts)))
        if s < 1:
            return "刚刚"
        if s < 60:
            return f"{s} 秒前"
        if s < 3600:
            return f"{s // 60} 分钟前"
        return f"{s // 3600} 小时前"

    lines = []
    tgt = str(state.get("target") or "").strip()
    if tgt:
        lines.append(f"话打到 → {tgt}" + (f" · {_age(state.get('target_at'))}"
                                        if state.get("target_at") else ""))
    else:
        lines.append("话打到 → —（还没说过话）")

    # 分机视角设备树(对齐 A 机"本机 ● 主机 · 当前"画面): 本机是根、标"当前"
    # 因为话确实打在本机(target 取自本机前台窗口), 主机作为唯一上级挂在下面。
    # 🔴 B 机只收 A 机一个上级、下面不挂副机, 所以树只有两行(画多就是编造)。
    # 🔴 主机行显示 IP 而非机器名: A 机发包只带 event/phase, 不带自己的名字。
    ident = str(state.get("ident") or "").strip()
    lines.append(f"本机 ● {role} {ident} · 当前".rstrip())

    peer = str(state.get("peer_ip") or "").strip()
    peer_at = state.get("peer_at") or 0
    if peer:
        lines.append(f"└─ 主机 {peer} · 最近触发 {_age(peer_at) or '刚刚'}")
    else:
        lines.append("└─ 主机 · 未连接（还没收到触发）")
    return lines


def note_tray_target(state, target=None, fallback_key=""):
    """注入成功后记下"话打到哪"(纯函数式写 state, 供主循环调用)。"""
    if not isinstance(state, dict):
        return
    if target and not target.get("_fallback"):
        name = str(target.get("name") or target.get("title_contains")
                   or target.get("exe_contains") or "").strip()
        if not name:
            return
        state["target"] = name
    elif fallback_key:
        state["target"] = f"系统语音键({fallback_key})"
    else:
        return
    state["target_at"] = time.time()


# ---- v0.1.0 托盘完整菜单(1:1 复刻 A 机前端, B 机有真实数据才显示) ----
# A 机菜单结构 = 首屏状态行 + "改设置、换软件 ▸" 级联 + 打开日志。B 机照搬这套
# 形态, 但只放自己有真实数据源的项:
#   - 软件勾选栏: 来自 voice-config.json 的 apps + enabled(可点击写回配置)
#   - 每行状态/⚠撞键/→建议: 来自 pair_detect(纯标准库, B 机可真跑, 不破坏零依赖)
#   - 检查哪些软件能用: 真跑 pair_detect.detect_all 刷新
#   - 配置 XX…: state=需配置 且有 setup_url 的软件, 打开设置页
#   - 打开配置文件: 打开 voice-config.json
#   - 找其他电脑: B 机没有 A 机那套 beacon 发现表, 这里显示"分机无需找电脑"
#     而不是造假入口(点击无反应的按钮比没有更糟)。
# 🔴 不搬 A 机的"设备连没连/音频推流/副机树": 那是主机职责, B 机看不到, 显示即假。
_btray_ctx = {"results": None, "guides": [], "apps": [], "cfg_path": ""}


def btray_detect(ctx, engine=""):
    """跑一次静态兼容性检测(真数据), 结果缓存进 ctx。失败留空, 不造假。"""
    try:
        import pair_detect as pd
        results = pd.detect_all(pd.build_context(engine=engine))
        ctx["results"] = results
        ctx["guides"] = [(r["name"], r.get("setup_url", ""))
                         for r in results
                         if r.get("state") == pd.SETUP and r.get("setup_url")]
        return results
    except Exception as e:
        vlog(f"[tray] 检测软件兼容性失败({e})")
        ctx["results"] = []
        ctx["guides"] = []
        return []


def btray_headline(state, ctx=None, now=None, role="分机"):
    """首屏状态行: 与 A 机同构——第1行话去向, 第2行身份, 第3行主机连通。

    v0.1.0 保持 P0/P1 三行不变(用户拍板的优先级), 只在末尾按需追加一行
    "检测到 N 个待配置软件"提示(真来自 pair_detect, 检测到才有)。
    """
    lines = tray_status_lines(state, now=now, role=role)
    ctx = ctx if isinstance(ctx, dict) else {}
    results = ctx.get("results")
    if isinstance(results, list) and results:
        try:
            import pair_detect as pd
            need = sum(1 for r in results
                       if isinstance(r, dict) and r.get("state") == pd.SETUP)
            if need:
                lines.append(f"检测到 {need} 个软件待配置（改设置里看）")
        except Exception:
            pass
    return lines


def split_apps_for_display(full_apps):
    """配置 apps → (可注入子集, 展示全集)。

    🔴 v0.4.10 修复: 托盘勾选栏必须显示配置里**全部**软件, 包括走全局键兜底、
    没有 voice_key 的微信/豆包。但真正发按键只能用有 voice_key 的子集
    (注入路径 `tap_key(target["voice_key"])` 直接取键, 无键软件塞进去会 KeyError)。

    原先菜单错用了注入子集 → 微信/豆包(voice_key=None)在勾选栏消失。
    这两张表职责不同, 必须显式拆开:
      - inject = [a for a in full if a.voice_key]   ← 发按键/窗口找回用
      - display = full                              ← 勾选栏显示/写回用(全集)

    返回值都是入参里的同一批 dict 引用(不改对象), 保证勾选写回 enabled 后
    注入子集里同一对象也同步生效。
    """
    full = [a for a in (full_apps or []) if isinstance(a, dict)]
    inject = [a for a in full if str(a.get("voice_key") or "").strip()]
    return inject, full


def btray_settings_items(ctx):
    """二级"改设置"内容: 与 A 机同构的软件勾选/检测/配置引导/打开配置。"""
    from tray_icon import (IDM_CFG, IDM_SCAN, IDM_DETECT, IDM_GUIDE_BASE,
                           IDM_TOGGLE_BASE, IDM_STATUS, MENU_SEPARATOR)
    ctx = ctx if isinstance(ctx, dict) else {}
    apps = ctx.get("apps") or []
    results = ctx.get("results")
    if results is None:
        btray_detect(ctx)            # 首次进入菜单才惰性跑一次, 保证秒弹
        results = ctx.get("results") or []

    items = []
    try:
        import pair_detect as pd
        smap = pd.target_status_map(results)
        khints = pd.key_setup_hints(results)
        cmarks = pd.legacy_conflict_marks(results)
        buckets = {c: [] for c in pd.CATEGORY_ORDER}
        for i, a in enumerate(apps):
            if not isinstance(a, dict):
                continue
            nm = str(a.get("name") or a.get("title_contains")
                     or a.get("exe_contains") or f"应用{i+1}")
            cat = pd.category_of(nm)
            mark = "✓" if a.get("enabled", True) else "✗"
            st = smap.get(nm, "")
            label = f"{mark} {nm}" + (f" · {st}" if st else "")
            if nm in cmarks and st == "可用":
                label += f" ⚠{cmarks[nm]}撞键"
            if nm in khints and st == "可用":
                label += f" → {khints[nm]}"
            buckets.setdefault(cat, []).append((IDM_TOGGLE_BASE + i, label))
        for cat in pd.CATEGORY_ORDER:
            grp = buckets.get(cat) or []
            if not grp:
                continue
            items.append((IDM_STATUS, f"── {cat} ──"))
            items.extend(grp)
    except Exception as e:
        vlog(f"[tray] 构造勾选栏失败({e})")
    if items:
        items.append((0, MENU_SEPARATOR))
    items.append((IDM_DETECT, "检查哪些软件能用"))
    for i, (nm, _url) in enumerate(ctx.get("guides") or []):
        items.append((IDM_GUIDE_BASE + i, f"配置 {nm}…（打开设置页）"))
    items.append((0, MENU_SEPARATOR))
    items.append((IDM_CFG, "打开配置文件…"))
    items.append((IDM_SCAN, "找其他电脑（见主机托盘）"))
    return items


def btray_menu(state, ctx):
    """完整托盘菜单 dict(1:1 A 机形态)。"""
    from tray_icon import MENU_SEPARATOR
    return {
        "status": btray_headline(state, ctx),
        "actions": [],
        "groups": [("改设置、换软件", btray_settings_items(ctx))],
        "pairs": [],
    }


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
    # 通用修饰键: 保留原键值一字不动 —— 微信 ctrl+win / QQ win+alt / WorkBuddy
    # ctrl+d / Trae alt+v 已在 B 机真机通过, 改键值等于拿已验证功能冒险。
    "ctrl": (0x11, 0x1D, False), "control": (0x11, 0x1D, False),
    "alt": (0x12, 0x38, False), "shift": (0x10, 0x2A, False),
    "win": (0x5B, 0x5B, True),
    "enter": (0x0D, 0x1C, False), "return": (0x0D, 0x1C, False),
    "d": (0x44, 0x20, False), "v": (0x56, 0x2F, False), "h": (0x48, 0x23, False),
    "f6": (0x75, 0x40, False),
    # v0.4.12 补全: 豆包 space / 飞书 right-alt / 千问 f11 / Kimi f10 此前不在
    # 表中, resolve_key_spec 抛 ValueError 未捕获 → 进程崩、托盘消失(事件簿 §25)。
    # 键值与 A 机 hotkey_forwarder 的 VK_SCAN + _KEY_EXTRA 同源(PS/2 set-1)。
    "space": (0x20, 0x39, False),
    "right-alt": (0xA5, 0x38, True), "alt-gr": (0xA5, 0x38, True),
    "left-alt": (0xA4, 0x38, False), "right-ctrl": (0xA3, 0x1D, True),
    "left-ctrl": (0xA2, 0x1D, False), "right-shift": (0xA1, 0x36, False),
    "left-shift": (0xA0, 0x2A, False), "left-win": (0x5B, 0x5B, True),
    "right-win": (0x5C, 0x5C, True),
    "tab": (0x09, 0x0F, False), "escape": (0x1B, 0x01, False),
    "backspace": (0x08, 0x0E, False), "caps": (0x14, 0x3A, False),
}
# F1-F12: 与 A 机同构, setdefault 保证不动上面已定义的 f6。
for _i, _scan in enumerate([0x3B, 0x3C, 0x3D, 0x3E, 0x3F, 0x40,
                            0x41, 0x42, 0x43, 0x44, 0x57, 0x58]):
    VK_SCAN.setdefault(f"f{_i + 1}", (0x70 + _i, _scan, False))
# 字母/数字键(组合键主键备用), 与 A 机同构。
for _ch, _scan in zip("qwertyuiopasdfghjklzxcvbnm",
                      [0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17,
                       0x18, 0x19, 0x1E, 0x1F, 0x20, 0x21, 0x22, 0x23,
                       0x24, 0x25, 0x26, 0x2C, 0x2D, 0x2E, 0x2F, 0x30,
                       0x31, 0x32]):
    VK_SCAN.setdefault(_ch, (0x41 + (ord(_ch) - 97), _scan, False))
for _i in range(10):
    _d = (_i + 1) % 10
    VK_SCAN.setdefault(str(_d), (0x30 + _d, 0x02 + _i, False))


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


# ---- 注入通道(两种, 按 app 配置选择; 默认 keybd 保已通过的 6 个不动) ----
# keybd = keybd_event(VK 方式), §14 定案, 微信/QQ/WorkBuddy/Trae/飞书/豆包 均靠它真机通过。
# sendinput = SendInput+扫描码, 屏幕键盘/真人按键同款事件(事件簿 §30: 千问/Kimi
# 真人按 Ctrl+F11/F10 进录音、keybd_event 注入不进 → 这两个改走 sendinput)。
# 两套结构定义与 A 机 hotkey_forwarder 同源(PS/2 set-1 扫描码)。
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
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]


def _do_send_key_si(vk, scan, extended, up):
    """SendInput 扫描码注入(屏幕键盘同款)。异常降级 keybd_event 兜底。"""
    flags = (KEYEVENTF_SCANCODE
             | (KEYEVENTF_EXTENDEDKEY if extended else 0)
             | (KEYEVENTF_KEYUP if up else 0))
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0,
                        dwExtraInfo=None)
    try:
        ret = ctypes.windll.user32.SendInput(1, ctypes.byref(inp),
                                             ctypes.sizeof(INPUT))
        if ret != 1:
            ctypes.windll.user32.keybd_event(vk & 0xFF, scan & 0xFF, flags, 0)
    except Exception:
        ctypes.windll.user32.keybd_event(vk & 0xFF, scan & 0xFF, flags, 0)


def resolve_inject_method(app):
    """app 该用哪条注入通道: 仅显式 sendinput 走 SendInput, 其余一律 keybd。

    v0.4.13(事件簿 §31): 千问/Kimi 真人按进录音、keybd_event 注入不进 →
    这两个在配置里标 inject_method=sendinput; 别的 app 不带该字段 → keybd,
    已真机通过的 6 个键值与通道一个字不动。
    """
    if isinstance(app, dict):
        m = str(app.get("inject_method") or "keybd").strip().lower()
        if m in ("sendinput", "si", "scancode"):
            return "sendinput"
    return "keybd"


def _send_key(vk, scan, extended, up, method="keybd"):
    """按 method 选通道: keybd(VK, 默认) / sendinput(扫描码)。"""
    if method == "sendinput":
        _do_send_key_si(vk, scan, extended, up)
        return
    flags = KEYEVENTF_EXTENDEDKEY if extended else 0
    if up:
        flags |= KEYEVENTF_KEYUP
    ctypes.windll.user32.keybd_event(vk, scan, flags, 0)


def _resolve_keys_safe(spec, action=""):
    """解析键位; 未知键名只记日志不抛 —— 单个坏键不许杀掉守护进程(事件簿 §25)。

    v0.4.11 的教训: space/right-alt/f11/f10 不在键表 → resolve_key_spec 抛
    ValueError 未捕获 → PyInstaller 弹 traceback + 托盘消失 + 30 分钟重启 10 次。
    这里把异常收口成一条 [err] 日志并跳过本次注入, 进程继续活着。
    """
    try:
        keys = resolve_key_spec(spec)
    except ValueError as e:
        vlog(f"[err] 注入异常: {e} (action={action}) —— 跳过本次注入, 进程继续")
        return None
    if not keys:
        vlog(f"[err] 注入异常: 空键位 {spec!r} (action={action}) "
             f"—— 跳过本次注入, 进程继续")
        return None
    return keys


def tap_key(spec, action="", method="keybd"):
    """完整按下一组键再抬起(toggle 语义: WorkBuddy 按一次开/再按一次关)。"""
    keys = _resolve_keys_safe(spec, action)
    if keys is None:
        return
    for _n, vk, scan, ext in keys:
        _send_key(vk, scan, ext, up=False, method=method)
        time.sleep(0.02)
    for _n, vk, scan, ext in reversed(keys):
        _send_key(vk, scan, ext, up=True, method=method)
    vlog(f"[key] 注入 {spec} ({method}, {action})")


# ---- v0.4.14: A 机同款真人节奏手法(事件簿 §35, 只给千问/Kimi) ----
# §35 三方印证结论: A 机同版本千问/Kimi 真机进录音、B 机不进, 根因不是通道过滤
# (A 机同样用 SendInput), 而是"发键手法"—— A 机 _tap_key 用 30/80/30ms 真人节奏
# + 每次注入 attach 默认桌面 + UIA 聚焦输入框; B 机旧版 hold 硬按约 5s、无节奏、
# 无 attach、无聚焦。这里把 A 机那一套原样搬来, 仅 inject_style=agent 的 app 走,
# 其余 6 个(微信/QQ/WorkBuddy/Trae/飞书/豆包)的键值/通道/手势一个字不动。
def attach_to_default_desktop():
    """把当前线程挂到 WinSta0\\Default 交互桌面(与 A 机同源, 纯 ctypes)。

    服务/守护进程常跑在非交互桌面, SendInput 发到错误桌面会"注入成功但软件收不到"
    —— §35 里 A 机 _tap_key 每次注入前都调这个, B 机旧版完全没有。
    """
    if sys.platform == "win32":
        try:
            h_desk = ctypes.windll.user32.OpenDesktopW("Default", 0, False, 0x01FF)
            if h_desk:
                ctypes.windll.user32.SetThreadDesktop(h_desk)
        except Exception:
            pass


def _focus_foreground_input_box():
    """尽力 UIA 聚焦当前前台窗口的输入框(A 机 _focus_input_box 同款)。

    pywinauto 是可选依赖: B 包保持零依赖, 缺失/失败一律静默返回 False, 继续注入
    (与 A 机 import 失败 return False 的行为一致)。
    """
    try:
        import pywinauto  # noqa: F401
        from pywinauto.application import Application
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return False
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
                    if (c.is_editable() if hasattr(c, "is_editable") else True):
                        c.set_focus()
                        return True
                except Exception:
                    continue
    except Exception:
        pass
    return False


def resolve_inject_style(app):
    """app 用哪套发键手法: agent = A 机真人名节奏 tap+attach+聚焦; 缺省 = B 机原生。

    v0.4.14(事件簿 §35): 只在配置里给千问/Kimi 标 inject_style=agent; 其余 app
    不带该字段 → 走 B 机原生 tap_key/press_hold_key, 已真机通过的 6 个一个字不动。
    """
    if isinstance(app, dict):
        return "agent" if str(app.get("inject_style") or "").strip().lower() == "agent" else ""
    return ""


def agent_tap_key(spec, action="", method="keybd"):
    """A 机 _tap_key 同款: 30/80/30ms 真人节奏点按 + attach 默认桌面 + UIA 聚焦输入框。

    toggle 语义: 开录点一次、停录再点一次(与 A 机 press_agent_voice_key 一致)。
    修饰键↓ → 30ms → 主键↓ → 80ms → 主键↑ → 30ms → 修饰键↑; 零间隔的合成序列
    在 Chromium/Electron 里会被吞掉(TRAE Alt+V 实测), 真人节奏是 A 机的治本手法。
    """
    keys = _resolve_keys_safe(spec, action)
    if keys is None:
        return
    attach_to_default_desktop()
    _focus_foreground_input_box()
    mods, last = keys[:-1], keys[-1]
    for _n, vk, scan, ext in mods:
        _send_key(vk, scan, ext, up=False, method=method)
        time.sleep(0.03)
    _send_key(last[1], last[2], last[3], up=False, method=method)
    time.sleep(0.08)
    _send_key(last[1], last[2], last[3], up=True, method=method)
    time.sleep(0.03)
    for _n, vk, scan, ext in reversed(mods):
        _send_key(vk, scan, ext, up=True, method=method)
    vlog(f"[key] 注入 {spec} (agent_tap, {method}, 真人节奏30/80/30, {action})")


# ---- v0.4.15: Kimi 专属 agent_hold(事件簿 §38, 只给 Kimi) ----
# §38 真机结论: 千问=tap(点一下开/再点一下停), Kimi=hold(按住录音、松手停),
# 两家手势相反。v0.4.14 把两者一刀切 tap, 只修对千问; Kimi 手法对了但语义错了。
# 正解 = A 机那套 attach+UIA 聚焦+30ms 真人节奏, 叠加在 hold 语义上(照抄 A 机
# _press_hold_voice_key / _release_held_voice_key)。用独立状态, 不碰全局键兜底
# 的 _held_key —— 主循环"停录优先抬键"(1273 行)只认 _held_key, 两条互不干扰。
_agent_hold = {"keys": None, "spec": "", "method": "keybd"}


def agent_hold_press(spec, action="", method="keybd"):
    """A 机 _press_hold_voice_key 同款: attach+聚焦+30ms节奏, 按下保持(开录)。"""
    if _agent_hold["keys"] is not None:
        return  # 已按住(漏收停录兜底), 不重复按下
    keys = _resolve_keys_safe(spec, action)
    if keys is None:
        return
    attach_to_default_desktop()
    _focus_foreground_input_box()
    mods, last = keys[:-1], keys[-1]
    for _n, vk, scan, ext in mods:
        _send_key(vk, scan, ext, up=False, method=method)
        time.sleep(0.03)
    _send_key(last[1], last[2], last[3], up=False, method=method)
    _agent_hold["keys"] = keys
    _agent_hold["spec"] = spec
    _agent_hold["method"] = method
    vlog(f"[key] 注入 {spec} (agent_hold, {method}, 真人节奏30ms, 按住保持开录, {action})")


def agent_hold_release(action=""):
    """A 机 _release_held_voice_key 同款: attach+30ms节奏, 抬起(停录)。

    抬起通道取 _agent_hold 记录, 保证 sendinput 按下必 sendinput 抬起(否则卡键)。
    """
    keys = _agent_hold["keys"]
    if not keys:
        return
    method = _agent_hold.get("method") or "keybd"
    attach_to_default_desktop()
    _n, vk, scan, ext = keys[-1]
    _send_key(vk, scan, ext, up=True, method=method)
    time.sleep(0.03)
    for _n, vk, scan, ext in reversed(keys[:-1]):
        _send_key(vk, scan, ext, up=True, method=method)
    spec = _agent_hold["spec"]
    _agent_hold["keys"] = None
    _agent_hold["spec"] = ""
    _agent_hold["method"] = "keybd"
    vlog(f"[key] {spec} 抬起(agent_hold, {method}, 真人节奏30ms, {action or '停录'})")


# 全局键兜底(路线A)用长按型: 开录按下保持, 停录抬起(与 A 机 _press_hold 对齐)。
# method 记录按下时用的通道, 抬起必须用同一条(否则 sendinput 按下/keybd 抬起会卡键)。
_held_key = {"keys": None, "spec": "", "method": "keybd"}
# 开录因勾选栏禁用静默跳过 → 停录也跳过(与 A 机 _disabled_skipped 对齐)。
_disabled_skipped = {"on": False}


def press_hold_key(spec, action="", method="keybd"):
    """按下并保持一组键(微信 Ctrl+Win 等"按住说话"全局语音键)。"""
    if _held_key["keys"] is not None:
        return  # 已按住, 防重复(漏收停录兜底)
    keys = _resolve_keys_safe(spec, action)
    if keys is None:
        return
    for _n, vk, scan, ext in keys[:-1]:
        _send_key(vk, scan, ext, up=False, method=method)
        time.sleep(0.02)
    _n, vk, scan, ext = keys[-1]
    _send_key(vk, scan, ext, up=False, method=method)
    _held_key["keys"] = keys
    _held_key["spec"] = spec
    _held_key["method"] = method
    vlog(f"[key] {spec} 按住(全局键兜底, {method}, 开录; {action})")


def inject_resolved(key, mode, phase, action="", method="keybd", style=""):
    """按解析出的手势注入一个键(与 A 机 _resolve_voice_key_mode 同构)。

    - hold: 开录按下保持(停录由主循环"停录优先抬键"统一 release, 这里 stop
      也兜底 release, 没按下过则是安全 no-op)
    - tap:  toggle 语义, 开/停各注入一次完整点击
    - style=agent + mode=tap(v0.4.14, §35): 千问。A 机真人节奏 tap+attach+聚焦,
      toggle, 开/停各一次 agent_tap_key。真机已过, 冻结不许改。
    - style=agent + mode=hold(v0.4.15, §38): Kimi。A 机同款 attach+聚焦+30ms节奏
      的 hold: 开录按下保持, 停录抬起。独立 _agent_hold 状态, 不碰全局兜底键。
    - 缺省(无 style): 走原 tap_key/press_hold_key, 其余 6 个软件一个字不动。
    - method: 注入通道(keybd / sendinput), 由 app 的 inject_method 决定。
    """
    if style == "agent":
        if mode == "hold":
            # v0.4.15(§38): Kimi 是 hold 语义 —— A 机同款"带节奏/attach/聚焦的 hold"。
            # 独立状态 _agent_hold, 不碰全局 _held_key, 千问 tap 与其余 6 个零影响。
            if phase == "stop":
                agent_hold_release(action)
            else:
                agent_hold_press(key, action, method)
        else:
            agent_tap_key(key, f"{action} {phase}", method)
        return
    if mode == "hold":
        if phase == "stop":
            release_hold_key(action)
        else:
            press_hold_key(key, action, method)
    else:
        tap_key(key, action, method)


def release_hold_key(action=""):
    """抬起按住中的全局语音键(停录/断链/退出都须调用, 防组合键卡死)。

    抬起通道取 _held_key 记录的按下通道, 保证 sendinput 按下必 sendinput 抬起。
    """
    keys = _held_key["keys"]
    if not keys:
        return
    method = _held_key.get("method") or "keybd"
    _n, vk, scan, ext = keys[-1]
    _send_key(vk, scan, ext, up=True, method=method)
    for _n, vk, scan, ext in reversed(keys[:-1]):
        _send_key(vk, scan, ext, up=True, method=method)
    spec = _held_key["spec"]
    _held_key["keys"] = None
    _held_key["spec"] = ""
    _held_key["method"] = "keybd"
    vlog(f"[key] {spec} 抬起(全局键兜底, {method}, {action or '停录'})")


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


def app_needles(app):
    """该 app 用于前台/窗口匹配的全部子串: title_contains + exe_contains
    + exe_aliases。

    QQ 真机进程可能是 QQ.exe(旧版)而非 QQNT.exe(新版), 别名必须一并参与
    匹配, 否则落空→找回 WorkBuddy→注入 ctrl+d, 就是真机"点 QQ 跳 WorkBuddy"
    的假承诺。与 A 机 find_app_windows 的 `nd in title or nd in exe` 同构。
    """
    out = []
    for key in ("title_contains", "exe_contains"):
        s = str((app or {}).get(key) or "").strip().lower()
        if s:
            out.append(s)
    for alias in ((app or {}).get("exe_aliases") or []):
        s = str(alias or "").strip().lower()
        if s:
            out.append(s)
    return out


def resolve_app_injection(app, fb_key, fb_mode):
    """解析该 app 真正该注入的键与手势 → (key, mode, kind) 或 None。

    - 有 voice_key → 专属键, mode=voice_key_mode(缺省 tap)
    - 无 voice_key 但 use_fallback → 用该 app 自带的 fallback_key/fallback_mode
      (缺省才回落全局兜底)。微信走 ctrl+win、豆包走 space 各注各的键 ——
      v0.4.23 把全局兜底改成豆包 space 后, 微信曾因此注错键(见 CHANGELOG)。
    B 机与 A 机 hotkey_forwarder 的 use_fallback 分支同构。
    """
    if not isinstance(app, dict):
        return None
    vk = str(app.get("voice_key") or "").strip()
    if vk:
        return vk, str(app.get("voice_key_mode") or "tap").strip(), "dedicated"
    if app.get("use_fallback"):
        k = str(app.get("fallback_key") or fb_key or "").strip()
        m = str(app.get("fallback_mode") or fb_mode or "hold").strip()
        if k:
            return k, m, "fallback"
    return None


def match_app(apps, title, exe):
    """apps 路由表匹配(与 A 机 hotkey_forwarder 同构): title_contains /
    exe_contains / exe_aliases 任一命中即返回该 App(大小写不敏感, 按配置
    顺序取首个)。

    入参 apps 的元素就是 voice-config.json apps[] 原始 dict(cdp_port 等
    B 机用不到的字段原样保留、忽略), 返回值是列表内同一对象 —— 调用方
    可用 `is` 判"前台命中的就是目标 App"。
    🔴 调用方须传完整 apps(含微信/豆包这类 use_fallback 无键软件); 传可注入
    子集会让微信/豆包落空→"找回 WorkBuddy", 是 v0.4.10 之后的残留 bug。
    """
    t = (title or "").lower()
    e = (exe or "").lower()
    for a in apps or []:
        if any(nd in t or nd in e for nd in app_needles(a)):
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
    needles = app_needles(app)
    if not needles:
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
            exe = _hwnd_exe_name(hwnd).lower()
            if any(nd in t or nd in exe for nd in needles):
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
    ① 上次会话 App(锚点, 窗口仍在才用); ② 按配置顺序第一个有窗口的。
    🔴 找回候选只取有 voice_key 的专属键 App —— use_fallback 软件(微信/豆包)
    没有可找回的专属窗口语义, 它们命中前台即走各自兜底键, 不参与找回。"""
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
    ap.add_argument("--no-tray", action="store_true",
                    help="关闭托盘图标(默认开: 看话打到哪个软件/主机连接)")
    ap.add_argument("--role-label", default="",
                    help="托盘里本机身份名(默认 DeskFlow 屏幕名/计算机名; 显示固定冠\"分机\")")
    args = ap.parse_args()

    # ---- App 路由表: voice-config.json 的 apps(与 A 机同构) > 单 App 兜底 ----
    apps = []          # 可注入子集(有 voice_key), 发按键/窗口找回用
    full_apps = []     # 配置全集, 托盘勾选栏显示用(含走兜底的微信/豆包)
    cfg_path = str(args.config or "").strip()
    if not cfg_path:
        cand = os.path.join(_app_dir(), "voice-config.json")
        if os.path.isfile(cand):
            cfg_path = cand
    if cfg_path and os.path.isfile(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            # 🔴 显式拆成两张表: 注入表只收有键的; 展示表收全部(含 use_fallback 软件)。
            # 两者是同一批 dict 引用, 勾选写回 enabled 后注入侧同步生效。
            apps, full_apps = split_apps_for_display(cfg.get("apps") or [])
            vlog(f"[cfg] App 路由表({len(apps)} 个可注入/{len(full_apps)} 个展示, 来自 {cfg_path}): "
                 + ", ".join(f"{a.get('title_contains') or a.get('exe_contains')}"
                             f"→{a.get('voice_key') or '兜底'}" for a in full_apps))
        except Exception as e:
            vlog(f"[cfg] 解析 {cfg_path} 失败({e}); 落到单 App 兜底")
    if not apps:
        apps = [{"title_contains": args.app_substr, "exe_contains": args.app_substr,
                 "voice_key": args.voice_key}]
        full_apps = list(apps)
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

    # ---- v0.1.0 B 机托盘(P0: 话打到哪个软件) ----
    # 默认开(B 机用户明确要托盘), --no-tray 才关; 只有通知区图标, 不是窗口。
    # 身份固定"分机 + 名字", 绝不写"主机"(B777 里显示主机是错的)。
    _tray_state["ident"] = (str(args.role_label).strip()
                            or _deskflow_screen_name()
                            or socket.gethostname())
    if not args.no_tray and not args.dry_run:
        try:
            _ico = os.path.join(_app_dir(), "passport-voice.ico")
            if not os.path.isfile(_ico) and getattr(sys, "frozen", False):
                _ico = os.path.join(getattr(sys, "_MEIPASS", ""),
                                    "passport-voice.ico")

            # 1:1 复刻 A 机托盘: ctx 装真实数据源(apps/配置路径/检测缓存)
            # 🔴 勾选栏用 full_apps(全集, 含微信/豆包), 不能用过滤后的注入表 ——
            # 否则无 voice_key 的兜底软件会从托盘消失(v0.4.10 bug)。
            _btray_ctx["apps"] = full_apps
            _btray_ctx["cfg_path"] = cfg_path

            def _menu():
                return btray_menu(_tray_state, _btray_ctx)

            def _status():
                return btray_headline(_tray_state, _btray_ctx)

            def _quit():
                try:
                    os._exit(0)   # 助手无状态(UDP+注入), 与 A 机托盘退出一致
                except Exception:
                    pass

            def _on_toggle(idx):
                """软件勾选: 切 apps[idx].enabled, 内存即时生效 + 写回配置。"""
                try:
                    cur = _btray_ctx["apps"]
                    if idx < 0 or idx >= len(cur):
                        return
                    app = cur[idx]
                    nm = str(app.get("name") or app.get("title_contains")
                             or f"应用{idx+1}")
                    new = not app.get("enabled", True)
                    app["enabled"] = new
                    vlog(f"[tray] 应用 {nm!r} → {'允许唤醒' if new else '禁用'}")
                    path = _btray_ctx.get("cfg_path") or ""
                    if path and os.path.isfile(path):
                        with open(path, encoding="utf-8-sig") as f:
                            c = json.load(f) or {}
                        ca = c.get("apps")
                        if isinstance(ca, list) and idx < len(ca):
                            ca[idx]["enabled"] = new
                        else:
                            c["apps"] = cur
                        with open(path, "w", encoding="utf-8") as f:
                            json.dump(c, f, ensure_ascii=False, indent=2)
                except Exception as e:
                    vlog(f"[tray] 切换应用勾选失败({e})")

            def _on_detect():
                btray_detect(_btray_ctx)

            def _on_cfg():
                p = _btray_ctx.get("cfg_path") or ""
                if p and os.path.isfile(p):
                    try:
                        os.startfile(p)
                    except Exception:
                        pass

            def _on_guide(idx):
                guides = _btray_ctx.get("guides") or []
                if 0 <= idx < len(guides):
                    try:
                        os.startfile(guides[idx][1])
                    except Exception as e:
                        vlog(f"[tray] 打开设置页失败: {guides[idx][1]} — {e}")

            def _on_scan():
                # 分机不做主发现: 明确提示去处, 不留假按钮
                vlog("[tray] 找其他电脑请到主机托盘（分机被动接收, 无需发现）")

            if tray_icon.start_tray(
                    _ico, log_path=os.path.join(_app_dir(), "btrigger.log"),
                    on_quit=_quit, menu_fn=_menu, status_fn=_status,
                    callbacks={"cfg": _on_cfg, "scan": _on_scan,
                               "toggle": _on_toggle, "detect": _on_detect,
                               "guide": _on_guide},
                    tooltip=f"{_tray_state['ident']} · 分机语音"):
                vlog("[tray] 托盘图标已启动(完整菜单: 改设置/勾选/检测/配置)")
            else:
                vlog("[tray] 托盘不可用(缺图标或非 Windows), 仅后台运行")
        except Exception as e:
            vlog(f"[tray] 托盘启动失败({e}), 仅后台运行")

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
        # v0.1.0 托盘: 导出真实的主机会话来源/最近触发时刻(不造假二态)
        _tray_state["peer_ip"] = learned or ""
        _tray_state["peer_at"] = learned_at
        # ---- 事件执行 ----
        name = str(ev.get("event") or "")
        if name == "voice_key":
            phase = str(ev.get("phase") or "start")
            # 开录因勾选栏禁用静默跳过过 → 停录也跳过(成对), 与前台是谁无关。
            if phase == "stop" and _disabled_skipped["on"]:
                _disabled_skipped["on"] = False
                vlog("[evt] voice_key/stop 跳过: 开录时命中禁用应用未注入")
                continue
            # 停录优先: 若开录走的是全局键兜底(hold 型), 抬键即停, 与前台是谁无关
            # —— 全局抬键是键盘状态操作, 抢先处理避免后续找回/注入多余动作。
            if _held_key["keys"] is not None and phase == "stop":
                release_hold_key(f"直通 {phase}")
                last_ref["a"] = None
                continue
            title, exe = get_foreground_title()
            # 🔴 用 full_apps(完整 8 项)匹配, 不用 6 项可注入子集 —— 微信/豆包
            # (use_fallback 无 voice_key)必须在列, 否则落空→找回 WorkBuddy。
            fg = match_app(full_apps, title, exe)
            # 开录命中应用但被勾选栏禁用 → 静默跳过(v0.4.8.1 修): 不注入它的
            # 专属键, 也不落入全局键兜底/找回(否则微信这类认 Ctrl+Win 的应用
            # 会被兜底重新唤醒, 等于禁用失效)。停录不在此拦截 —— 开录正常时
            # 停止键必须成对注入, 开录跳过的情况已由上方成对检查处理。
            if fg is not None and phase == "start":
                fn = str(fg.get("name") or fg.get("title_contains") or "")
                if fn and fg.get("enabled", True) is False:
                    _disabled_skipped["on"] = True
                    vlog(f"[evt] voice_key/{phase}: 前台 {title!r} 命中 {fn!r} "
                         f"但勾选栏已禁用; 静默跳过(不兜底/不找回)")
                    continue
            # 停录永远回到开录的那个 App(松手前焦点被抢也不丢停录键);
            # 开录跟随前台(光标在谁那里就录进谁), 未命中才确定性找回。
            if phase == "stop" and last_ref["a"] is not None:
                target = last_ref["a"]
            elif fg is not None:
                target = fg
            else:
                target = resolve_voice_target(apps, last_ref["a"])
            # v0.1.0 托盘(P0): 记下这一轮真正打到了哪个软件(前台命中/找回/停录
            # 回到开录 App 都是 target)。只在真正注入前标记, 跳过/禁用不标记。
            if target is not None:
                note_tray_target(_tray_state, target)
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
                        note_tray_target(_tray_state, fallback_key=fb_key)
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
            # 🔴 用 resolve_app_injection 解析真正该注的键+手势: 专属键用它自己
            # 的 voice_key/voice_key_mode(hold), use_fallback 用它自己的
            # fallback_key/fallback_mode(微信 ctrl+win / 豆包 space)。绝不再直接
            # tap_key(target['voice_key']) —— 那对微信/豆包是 KeyError。
            inj = resolve_app_injection(target, fb_key, fb_mode)
            if inj is None:
                vlog(f"[evt] voice_key/{phase} 跳过: "
                     f"{target.get('name') or target.get('title_contains')!r} "
                     f"既无 voice_key 也未标 use_fallback")
                continue
            vk, vk_mode, vk_kind = inj
            # v0.4.13: 该 app 走哪条注入通道(千问/Kimi=sendinput, 其余=keybd)。
            vm = resolve_inject_method(target)
            # v0.4.14(§35): 该 app 用哪套发键手法(千问/Kimi=agent 真人节奏, 其余原生)。
            vs = resolve_inject_style(target)
            if target is fg:
                if args.dry_run:
                    vlog(f"[dry] voice_key/{phase}: 前台 {title!r} 命中 "
                         f"{target.get('title_contains') or target.get('exe_contains')!r}"
                         f" → 注入 {vk}({vk_mode},{vk_kind}; 不动焦点)")
                    continue
                inject_resolved(vk, vk_mode, phase,
                                f"直通 {phase} 前台={title!r}", vm, vs)
            else:
                # 找回 App 窗口(tap/hold 专属键才需找回; 前台命中的微信/豆包
                # 已在此前分支注入, 不会走这里)
                if args.dry_run:
                    vlog(f"[dry] voice_key/{phase}: 前台 {title!r} 未命中 → "
                         f"找回 {target.get('title_contains')!r} → "
                         f"注入 {vk}({vk_mode},{vk_kind})")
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
                inject_resolved(vk, vk_mode, phase,
                                f"直通 {phase} (找回 {target.get('title_contains')!r})", vm, vs)
            last_ref["a"] = target
        elif name == "enter":
            now = time.monotonic()
            if now - last_enter["t"] < 1.2:
                vlog("[evt] 忽略重复回车(1.2s 去抖)")
                continue
            last_enter["t"] = now
            title, exe = get_foreground_title()
            fg = match_app(full_apps, title, exe)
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
