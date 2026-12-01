# -*- coding: utf-8 -*-
"""DeskFlow 名字工具(单一真源): A 机(hotkey_forwarder)与 B 机(btrigger)共用。

为什么单独成模块(2026-11-30 客服机事故):
    两个名字空间各读各的 —— A 机从 DeskFlow 日志拿到的是**屏幕名**, B 机
    beacon 宣告的是**计算机名**, 只有"默认配置"下两者才相等。客服机屏幕名
    `guestservis` / 计算机名 `WIN-20261110IRL` → 永远匹配不上 → 焦点判定静默
    失效 → 按键全落本机。读法散落两处、谁也说不清"本机到底叫什么", 是根因。

定名规则(严禁混用):
    host      = Windows 计算机名       显示与核对 —— 人和 AI 都用它, `hostname` 可查
    screen    = DeskFlow 屏幕名        别名 —— A 机焦点日志里只可能是这个
    身份判定  = host + screen 双匹配    当前就靠这两个名字都认, 不依赖单一标识
    路由      = 包来源 IP             以 UDP 包来源地址为准, 不在此模块

本模块只回答"叫什么", 不参与路由决策(路由在 hotkey_forwarder._route_target)。
读不到一律返回空串, 由调用方回退到计算机名 —— 绝不猜、绝不编。
"""
import glob
import os
import re

# DeskFlow 1.27 主配置: `%APPDATA%\Deskflow\Deskflow.conf`。其中
#   [core]
#   computerName=WINatrongde     ← DeskFlow 自己记的"本机屏幕名", 最权威
#   [computer_WINatrongde]       ← 每个屏幕一个段, 本机段名与之相同
# 2026-11-30 本机实测: computerName = WINatrongde = 本机 hostname; 同文件的
# `[internalConfig] screens\N\name` 列表首项也是它。这不是启发式, 是软件自己
# 存的值 —— 客服机当年只差这一条就能自动匹配。
_CORE_CONF_NAMES = ("Deskflow.conf", "deskflow.conf")

# 权威布局表: DeskFlow **服务端**配置。第一段 `section: links` 的第一个名字
# 就是服务端自己(本机)的屏幕名(本机实测同样是 WINatrongde)。core 配置读不到
# 时用它兜底。
_SERVER_CONF_NAMES = ("deskflow-server.conf",)

# daemon 日志里屏幕名的出现形式: switch from "A" to "B" / jump from "A" to "B"
_LOG_SWITCH = re.compile(r'(?:switch|jump) (?:from|to) "([^"]+)"')

# 客户端配置(DeskFlow client)里的屏幕名键。strong 组是 Synergy/DeskFlow 传统键名;
# 弱匹配 `name =` 是启发式(旧配置只有它), 放最后且仅在没有 strong 键时使用。
_PAT_SCREEN_STRONG = re.compile(
    r"^\s*(screen-?name|screenName)\s*=\s*(.+?)\s*$", re.I | re.M)
_PAT_SCREEN_WEAK = re.compile(r"^\s*name\s*=\s*(.+?)\s*$", re.I | re.M)

# `[core] computerName=`(只认 core 段内的那个, 别被 [computer_xxx] 段名误导)
_PAT_CORE_SECTION = re.compile(r"^\s*\[core\]\s*$", re.I | re.M)
_PAT_COMPUTER_NAME = re.compile(r"^\s*computerName\s*=\s*(.*?)\s*$", re.I | re.M)


def _read(path):
    """读文本配置。编码按 UTF-8/GBK 依次尝试, 失败返回 None(不抛)。"""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with open(path, "r", encoding=enc, errors="strict") as f:
                return f.read()
        except UnicodeError:
            continue
        except OSError:
            return None
    return None


def _dedup(seq):
    out, seen = [], set()
    for x in seq:
        k = os.path.normcase(os.path.abspath(x))
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


def core_conf_candidates():
    """DeskFlow 1.27 主配置候选路径(`[core] computerName` 在里面)。"""
    out = []
    for env in ("APPDATA", "LOCALAPPDATA", "ProgramData"):
        root = os.environ.get(env)
        if not root:
            continue
        for d in ("Deskflow", "DeskFlow"):
            for n in _CORE_CONF_NAMES:
                out.append(os.path.join(root, d, n))
    return _dedup(out)


def server_conf_candidates():
    """DeskFlow 服务端配置候选路径(本机做 server 时才有)。"""
    out = []
    for env in ("ProgramData", "APPDATA", "LOCALAPPDATA"):
        root = os.environ.get(env)
        if not root:
            continue
        for d in ("Deskflow", "DeskFlow"):
            for n in _SERVER_CONF_NAMES:
                out.append(os.path.join(root, d, n))
    return _dedup(out)


def client_config_candidates():
    """DeskFlow 客户端配置候选路径。

    2026-11-30 两处教训:
      ① 旧实现只找 %APPDATA% 与 Program Files, 漏 %LOCALAPPDATA% —— 新版把
         配置放 LocalAppData 时读不到屏幕名, beacon 的 screen 恒空;
      ② DeskFlow 1.27 主配置是 `Deskflow.conf`(不是 .ini), 旧实现只 glob
         `*.ini`, 在 1.27 上等于完全读不到。两种后缀都要扫。
    """
    out = []
    for env in ("APPDATA", "LOCALAPPDATA", "ProgramData"):
        root = os.environ.get(env)
        if not root:
            continue
        for d in ("DeskFlow", "Deskflow"):
            base = os.path.join(root, d)
            out += glob.glob(os.path.join(base, "*.ini"))
            out += glob.glob(os.path.join(base, "*.conf"))
            out += glob.glob(os.path.join(base, "**", "*.ini"), recursive=True)
    for pf in (r"C:\Program Files\DeskFlow", r"C:\Program Files (x86)\DeskFlow",
               r"C:\Program Files\Deskflow", r"C:\Program Files (x86)\Deskflow"):
        out += glob.glob(os.path.join(pf, "*.ini"))
        out += glob.glob(os.path.join(pf, "*.conf"))
    return _dedup(out)


def deskflow_log_candidates():
    """DeskFlow daemon 日志候选路径(A 机焦点跟随读它)。"""
    out = []
    for env in ("ProgramData", "APPDATA", "LOCALAPPDATA"):
        root = os.environ.get(env)
        if not root:
            continue
        for d in ("Deskflow", "DeskFlow"):
            out.append(os.path.join(root, d, "deskflow-daemon.log"))
    return _dedup(out)


def parse_core_computer_name(text):
    """取 `[core] computerName=` —— DeskFlow 自己记的"本机屏幕名"。

    只解析 core 段(切到下一个 `[段]` 就停), 避免把 `[computer_XXX]` 段名或
    `screens\\N\\name` 之类的键误当成本机名。解析失败返回 ""。
    """
    if not text:
        return ""
    m = _PAT_CORE_SECTION.search(text)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^\s*\[[^\]]+\]\s*$", rest, re.M)
    body = rest[:nxt.start()] if nxt else rest
    m2 = _PAT_COMPUTER_NAME.search(body)
    if m2 and m2.group(1).strip():
        return m2.group(1).strip()
    return ""


def parse_server_conf_screen(text):
    """从 server 配置里取"本机屏幕名": `section: links` 之后的第一个 `名字:` 行。

    DeskFlow server 布局第一项恒为服务端自己(本机实测 2026-11-30)。
    解析失败返回空串 —— 不猜。
    """
    if not text:
        return ""
    m = re.search(r"^\s*section:\s*links\s*$", text, re.I | re.M)
    if not m:
        return ""
    m2 = re.search(r"^[ \t]*([^\s:#][^:]*?):[ \t]*$", text[m.end():], re.M)
    return m2.group(1).strip() if m2 else ""


def parse_client_screen_name(text):
    """从客户端 ini 取屏幕名。先 `screen-name`, 再弱匹配 `name =`。"""
    if not text:
        return ""
    m = _PAT_SCREEN_STRONG.search(text)
    if m and m.group(2).strip():
        return m.group(2).strip()
    m = _PAT_SCREEN_WEAK.search(text)
    if m and m.group(1).strip():
        return m.group(1).strip()
    return ""


def local_screen_name():
    """本机在 DeskFlow 里的屏幕名; 读不到返回 ""(调用方回退计算机名)。

    优先级(从"软件自己存的值"到"启发式"):
      ① Deskflow.conf 的 [core] computerName —— GUI 里写的"屏幕名", 最权威;
      ② server.conf `section: links` 首名 —— 服务端布局里的本机项;
      ③ 客户端 ini/conf 的 screen-name —— 旧版/CLI 配置;
    读不到就返回 "", 由调用方把计算机名当唯一名字 —— 绝不猜。
    """
    for p in core_conf_candidates():
        n = parse_core_computer_name(_read(p))
        if n:
            return n
    for p in server_conf_candidates():
        n = parse_server_conf_screen(_read(p))
        if n:
            return n
    for p in client_config_candidates():
        n = parse_client_screen_name(_read(p))
        if n:
            return n
    return ""


def explain_local_names():
    """诊断用: [(来源路径, 解析出的名字)] —— 只取证, 不决策。"""
    rows = []
    for p in core_conf_candidates():
        if not os.path.isfile(p):
            continue
        rows.append((p + " [core]", parse_core_computer_name(_read(p))))
    for p in server_conf_candidates():
        if not os.path.isfile(p):
            continue
        rows.append((p + " [server]", parse_server_conf_screen(_read(p))))
    for p in client_config_candidates():
        if not os.path.isfile(p):
            continue
        rows.append((p + " [client]", parse_client_screen_name(_read(p))))
    return rows


def names_in_log(limit=400):
    """日志尾部出现过的屏幕名(去重保序), **仅供诊断**, 绝不用于自动匹配。

    用法: 匹配失败时告诉用户"日志里其实出现过这几个名字", 让人一眼看出
    自己 DeskFlow 里叫什么, 而不必去翻配置。
    """
    for p in deskflow_log_candidates():
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 65536))
                tail = f.read()
        except OSError:
            continue
        out = []
        for n in _LOG_SWITCH.findall(tail):
            if n not in out:
                out.append(n)
        return out[-limit:]
    return []
