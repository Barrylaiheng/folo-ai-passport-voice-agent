"""设备端「检测配对」逻辑（v0.4.9）

职责：只读系统能读到的信号（进程/窗口、exe 版本、声卡枚举），产出每个目标
软件的可用性状态，并给出最短引导。托盘菜单调用它显示"哪些能用、哪些不能"。

🔴 诚实边界（2026-12-09 真机踩坑定下的铁律，不可回退）：
   1. 只报"读得到的"：装没装（进程）、版本够不够（exe 版本）、CABLE 声卡在不在。
   2. 读不到的（快捷键设没设、麦克风选没选 CABLE）是各软件私有配置，Windows
      不给外部程序读 —— 一律标"待配/需用户确认"，绝不假装"检测到已就绪"。
      v0.4.23 起豆包改为内置空格语音(2.40+)，按版本门槛判"可用/版本过低"，
      不再是"需配置"（旧逻辑让用户设 Ctrl+M，最新版已不支持自定义）。
   3. 检测只说明"理论上能用"，真正验通必须真机说一句。文案禁用"已配对成功"。

依赖注入：build_context() 采集真实系统信息，detect_all() 是纯判定函数，
所有探针结果通过 context 传入 —— 不碰真机也能跑单测验证状态机。

来源：2026-12-09 十三款软件联网调研 + 用户真机截图，详见项目日志同日条目。
v0.4.18(2026-12-10)：状态词去口语化——"没开着"→"未运行"、笼统"用不了"改为
  精确 detail(微信版本过低 / 无语音键 / 未安装 / 未运行)。安装状态靠注册表卸载项
  真判(进程枚举分不出没装和没开)，读不到就保守不报"未安装"。
v0.4.20(2026-12-10)：🔴 纠正 v0.4.19 的误判——用户更新 Kimi 桌面版后真机截图显示
  「按住右 Alt 语音输入」+麦克风图标 → Kimi **有**语音键(right-alt/hold)，恢复入名单；
  反之 deepseek harness 桌面版输入框只有发送、无语音键 → DeepSeek 移除。两者互换，
  名单仍 9 项。教训：软件版本会变，语音键有无必须以**真机当前截图**为准，不拿旧调研下结论。
v0.4.21(2026-12-10)：🔴 修"Kimi 没开却显示就绪"——exe 名 kimi 子串匹配命中常驻后台
  服务 kimi-webbridge.exe(与桌面版主程序 Kimi.exe 无关)。忽略列表补 webbridge，
  避免所有"桥接/后台服务"类进程被当成主程序运行。负向验证见 test_pair_detect。
v0.4.22(2026-12-10)：🔴🔴 产品定义修正：托盘目标 = "软件能否配合 AI Passport Voice 用"
  (静态兼容性)，不是"此刻开没开"(动态进程状态)。进程一会开一会关, 用户看菜单时
  根本不会先开软件 → 基于进程的状态天生对不上真实。改为纯卸载项判定:
  装没装(注册表卸载项) + 版本够不够(DisplayVersion) + 语音键(RULES调研), 全部离线
  可读、与开没开无关。彻底删除"未运行/就绪"状态; 新词=可用/版本过低/需配置/未安装。
  🔴 实测依据: 9 个软件卸载项全覆盖, 微信 DisplayVersion=3.9.12.51(可离线判过低)。
v0.4.23(2026-12-10)：①豆包最新版(用户真机 2.40.8)输入框内置「按住空格说话」且不支持
  自定义快捷键 → 按微用法加版本门槛 min_ver=2.40.0, key space/hold, 去掉 need_setup；
  ②「版本过低」短标带目标版本(如"版本过低·请升4.1.8+")，用户一眼知道升到哪。
  ⚠️豆包空格键是输入框内语音(非全局)，真机注入可能被输入法吃掉，待真机验证。
v0.4.24(2026-12-10)：QQ 入名单——用户真机截图 9.9.38 输入框占位「按住 Win+Alt，
  使用语音输入文字」+麦克风图标 → 有内置键(win+alt/hold)，推翻早期"键位不可靠"
  的排除决定(那是旧版多功能辅助输入)。门槛 min_ver=9.9.31(官方 2026-05 起内置)。
  注入匹配用 exe 路径 QQNT 精确锁定, 排除 QQBrowser/QQ音乐/QQ拼音/TIM 误命中。
  名单 9→10 项。⚠️Win+Alt 是否全局键未坐实, 需真机按一次才验通。
v0.4.25(2026-12-11)：企业微信移除名单(10→9)。用户真机 5.0.16 手动 Ctrl+Win 无反应、
  工具栏无麦克风 → 该版本无可用语音键; 且旧版走兜底被 v0.4.23 连带改成 space(注错键)
  → 假承诺。微信 install_ex 的"企业微信"排除词保留(卸载项仍在机上)。
  钉钉保留 right-alt/hold(软件内官方支持的键, 与飞书同键), 真机注入不触发系钉钉侧
  对合成键的响应差异, 非选键错误, 待另做"模拟点麦克风"实验。
v0.4.26(2026-12-11)：静态撞键预警 key_conflicts()——读 RULES.key + 检测结果 +
  勾选态, 离线推导"哪些启用且可用的软件共用同一语音键", 菜单加 ⚠角标+灰字说明。
  🔴只说"可能/同时只有一个响应", 不说"检测到冲突"(那是假承诺, 同企微教训);
  系统级真查谁抢到键=Windows无原生接口, 不做。取消勾选即退出撞键集, 角标消失。
v0.4.36(2026-12-13)：钉钉移除名单(9→8)。真机三轮证明钉钉过滤 SendInput 合成键
  (手动按能录/CABLE能收音, 注入的键 shift+win·ctrl+f9 × hold·tap × scan·vk 全不触发),
  换键/换手势/换注入方式均无效; v0.4.35 的 manual 手动模式用户体验差, 用户明确
  "不要钉钉了" → 整条移除, 连同 manual 机制/is_manual()/KEY_LABEL 里的钉钉键一起删。
  v0.4.25 记的"钉钉保留 right-alt/hold、另做模拟点麦克风实验"就此作罢(知识去这)。
"""

import os

# 状态（枚举）；文案在 STATUS_LABEL
# 🔴 v0.4.22 产品定义：判"能否配合 Voice 用"(静态兼容性), 不判"开没开"(进程状态)。
READY = "ready"        # 可用：装了 + 版本够 + 默认键就有 → 配置好即用
SETUP = "setup"        # 需配置：装了，但要用户做一件事(设键/选麦)
UNUSABLE = "unusable"  # 不满足：版本太低/未安装/无语音键，detail 给精确词
ABSENT = "absent"      # 保留枚举兼容旧引用; v0.4.22 起不再产出(装没装已由卸载项判, 不看进程)

STATUS_LABEL = {
    READY: "可用",
    SETUP: "需配置",
    UNUSABLE: "不支持",  # 兜底; 真实场景由 detail 给精确词(版本过低/未安装/无语音键)
    ABSENT: "未运行",    # 兼容旧引用; 正常路径不再产出
}
STATUS_MARK = {
    READY: "✓",
    SETUP: "⚠",
    UNUSABLE: "✗",
    ABSENT: "○",
}

# 目标软件规则表。字段：
#   name        显示名
#   exe         进程 exe 名（小写，保留给热键注入/兼容旧引用；v0.4.22 起检测不再依赖它）
#   install_kw   🔴 v0.4.22 检测用的"卸载项 DisplayName 关键词"(小写)。装没装/版本都从
#                注册表卸载项读, 与进程无关。中文软件用中文名(微信/飞书/千问), 不适用 exe 名。
#   install_ex   安装名排除词(子串): 命中任一则不算本软件。微信要排除"企业微信/开发者工具"。
#   min_ver      版本门槛（低于则版本过低）；读不到版本 → 可用(不猜版本过低)
#   key         该软件认的语音键（用于注入/对齐兜底键）
#   mode        hold（按住说松开停）/ tap（按一下开再按一下停）
#   need_setup  True = 默认无语音键，必须用户手动设一次 → 恒为需配置（调研知识）
#   no_voice    True = 无内置语音键 → 恒为不支持（只能走兜底引擎）
#   hint        引导文案（最短路径）
#   setup_url   一键打开的设置页（可选）
#   cable       是否需要选 CABLE Output 麦克风（写进引导，不假装检测）
# 🔴 install_kw/install_ex 必须与真机卸载项 DisplayName 对齐(见项目日志 2026-12-10 实测表)。
RULES = [
    {"name": "WorkBuddy", "exe": "workbuddy", "install_kw": "workbuddy",
     "key": "ctrl+d", "mode": "hold",
     "hint": "悬停输入框语音按钮核对键位（官方 Ctrl+D 或长按 Alt）"},
    {"name": "Trae", "exe": "trae", "install_kw": "trae",
     "key": "alt+v", "mode": "hold",
     "hint": "悬停语音按钮核对键位（实测 Alt+V）"},
    {"name": "微信", "exe": "wechat", "install_kw": "微信",
     "install_ex": ("企业微信", "开发者工具"),
     "min_ver": "4.1.8", "key": "ctrl+win", "mode": "hold", "cable": True,
     "hint": "需 4.1.8+ 才有 Ctrl+Win 语音；低版本升级或改用豆包"},
    # 🔴 v0.4.25(2026-12-11)：企业微信移除名单。用户真机 5.0.16 手动按 Ctrl+Win 无反应、
    # 工具栏无麦克风 → 该版本无可用语音键(同 Kimi/DeepSeek); 且旧版走兜底时被 v0.4.23
    # 连带改成 space(兜底键从 ctrl+win 改 space), 注入错键 → 假承诺。列着只会困惑, 移除。
    # 保留微信 install_ex 的"企业微信"排除词(卸载项仍在机上, 微信检测仍需排它)。
    # 🔴 v0.4.24(2026-12-10)：用户真机截图确认 QQ 9.9.38 输入框占位提示
    # 「按住 Win + Alt，使用语音输入文字」+ 工具栏麦克风图标 → 有内置语音键。
    # 推翻早期"官方不公布键位、网传 Alt+W 不可靠"的排除决定(那是旧版多功能辅助输入)。
    # 官方更新日志 9.9.31(2026-05)起内置语音输入文字 → 设门槛 9.9.31。
    # ⚠️install_kw="QQ" 必须靠 install_ex 排除 QQ浏览器/游戏/音乐/拼音/TIM, 否则误命中。
    {"name": "QQ", "exe": "qq", "install_kw": "qq",
     "install_ex": ("浏览器", "游戏", "音乐", "拼音", "TIM"),
     "min_ver": "9.9.31", "key": "win+alt", "mode": "hold", "cable": True,
     "hint": "9.9.31+内置 Win+Alt 语音：需 QQ 在前台+输入框聚焦；按住 Win+Alt 说话"},
    # 🔴 v0.4.23(2026-12-10)：用户真机截图确认豆包 2.40.8 输入框内置「按住空格说话」
    # → 改按"内置键"判定(同微信的版本门槛法)，去掉 need_setup/setup_url(旧逻辑：让用户
    # 自己设 Ctrl+M——最新版不支持自定义，那条路已废)。⚠️空格非全局键：需豆包在前台
    # 且输入框聚焦/为空才生效；空格是打字键，注入可能被输入法吃掉——待真机验证。
    {"name": "豆包", "exe": "doubao", "install_kw": "豆包",
     "min_ver": "2.40.0", "key": "space", "mode": "hold", "cable": True,
     "hint": "2.40+内置空格语音：需豆包在前台+输入框聚焦，麦克风选 CABLE Output"},
    # 🔴 v0.4.36：钉钉移除名单(用户拍板)。真机三轮证明钉钉过滤 SendInput 合成键:
    # 手动按能录音、CABLE 能收音, 但注入的键(Shift+Win/Ctrl+F9 × hold/tap × scan/vk)
    # 一律不触发。手动模式用户体验差、用户明确"不要钉钉了" → 整条移除, manual 机制
    # 随之删除(无应用使用即死代码)。历史脉络见 CHANGELOG v0.4.25~v0.4.35。
    # 飞书保留默认右Alt(注入可用+桌面办公频率最高的可注入者), 不用用户改键。
    {"name": "飞书", "exe": "feishu", "install_kw": "飞书",
     "key": "right-alt", "mode": "hold", "key_default": True, "legacy_key": "right-alt",
     "hint": "默认右 Alt 长按语音；不用改键"},
    # 🔴 v0.4.32：千问真机截图(语音输入法页)只接受组合键, 设不了单键 F9
    #   → 钦定 Ctrl+F11(用户真机已设成「左Ctrl+F11」)。注入端同步发 ctrl+f11。
    #   旧 F9 是单键, 千问界面根本录不进去, 等于假承诺 —— 已作废。
    #   ⚠️注入端已发 ctrl+f11, 真机没设成之前千问暂唤不醒(窗口期由用户掌控)。
    {"name": "千问", "exe": "qianwen", "install_kw": "千问",
     "key": "ctrl+f11", "mode": "hold", "legacy_key": "right-alt",
     "setup_path": "设置→语音输入法→语音输入",
     "hint": "默认右Alt可在 设置→语音输入法→语音输入 改成Ctrl+F11（只收组合键）；我们按Ctrl+F11注入"},
    # 🔴 v0.4.28：Kimi 设置→快捷键→键盘快捷键 可自定义(用户真机截图), 分 ctrl+f10 错开。
    {"name": "Kimi", "exe": "kimi", "install_kw": "kimi",
     "key": "ctrl+f10", "mode": "hold", "legacy_key": "right-alt",
     "setup_path": "设置→快捷键→键盘快捷键",
     "hint": "桌面版语音键可自定义；冷门键 Ctrl+F10，我们按此注入"},
    # 🔴 DeepSeek 移除(用户 2026-12-10 真机截图): harness 桌面版输入框只有发送、
    # 无语音键/麦克风 → 与旧版 Kimi 同类, 列着只会困惑"用不了", 走兜底不单列。
]

# 软件分类(v0.4.17)：只做通信 + AI 两类(用户 2026-12-10 拍板, 排除浏览器/
# 输入法/办公/搜索)。用途：托盘二级菜单按类分组显示勾选名单。
# 🔴 新增软件必在此登记, 否则归"其他"组, 分组显示会漏 —— 与 RULES 对照加一行。
APP_CATEGORY = {
    "微信": "通信", "飞书": "通信", "QQ": "通信",
    "WorkBuddy": "AI", "Trae": "AI", "豆包": "AI",
    "千问": "AI", "Kimi": "AI",
}
CATEGORY_ORDER = ("通信", "AI", "其他")


def category_of(name):
    """软件名 → 分类(通信/AI/其他)。分组显示的唯一真源。"""
    return APP_CATEGORY.get(str(name or "").strip(), "其他")


# 兜底引擎候选：当前台不属于任何已勾选软件时，注入该引擎的键。
# engine -> {key, mode, label, need_setup, setup_url, hint}
ENGINES = {
    "doubao": {"key": "space", "mode": "hold", "label": "豆包语音（推荐）",
               "min_ver": "2.40.0",
               "hint": "豆包 2.40+ 内置空格语音：需豆包在前台+输入框聚焦+麦克风选 CABLE Output"},
    "wechat": {"key": "ctrl+win", "mode": "hold", "label": "微信语音",
               "hint": "需微信 4.1.8+；Ctrl+Win 按住说话松开转文字"},
    "winh": {"key": "win+h", "mode": "tap", "label": "Windows 系统听写",
             "hint": "Win+H 系统听写：按一下开、说'停止聆听'停；需联网 + 麦克风选 CABLE"},
}


def _ver_tuple(text):
    """'4.1.8' → (4,1,8,0)；解析失败 → ()。"""
    parts = []
    for piece in str(text or "").replace("-", ".").split("."):
        if piece.isdigit():
            parts.append(int(piece))
        elif parts:
            break
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def _cable_present(cables):
    """声卡列表里有没有 CABLE Output（大小写不敏感）。"""
    for d in cables or []:
        nm = (d.get("name") if isinstance(d, dict) else str(d)).lower()
        if "cable output" in nm:
            return True
    return False


# 进程名匹配：真实 exe 名带版本/后缀（workbuddy-app.exe、trae cn.exe、
# wechatappex.exe），不能用精确相等。这些是插件/子进程/后台服务，命中它们会读错版本
# 或造成"没开却显示就绪"的假阳性，必须排除，只认主进程。
# 🔴 webbridge(v0.4.21)：kimi-webbridge.exe 是常驻后台服务, 与主程序 Kimi.exe 无关,
#    只凭子串命中会把"没开 Kimi"误报就绪; 同类桥接/后台服务进程都在此排除。
_PROC_SUFFIX_IGNORE = ("appex", "ocr", "player", "utility", "cloudsvr",
                       "crashpad", "helper", "plugin", "webview", "webbridge")


def _find_proc_path(running, keyword):
    """按关键词子串找主进程路径；排除插件子进程；找不到返回 ''。

    running = {exe小写名: 完整路径}。关键词如 'wechat' 命中 'wechat.exe'
    与 'wechatappex.exe'，后者含 'appex' 被排除，只留主进程。
    """
    keyword = str(keyword or "").lower()
    if not keyword:
        return ""
    hits = []
    for exe_name, path in (running or {}).items():
        if keyword not in exe_name.lower():
            continue
        if any(ig in exe_name.lower() for ig in _PROC_SUFFIX_IGNORE):
            continue
        hits.append((exe_name, path))
    if not hits:
        return ""
    # 主进程名通常最短最干净（wechat.exe < wechatappex.exe）；按名字长度排序
    hits.sort(key=lambda t: (len(t[0]), t[0]))
    return hits[0][1]


def _installed_match(rule, installed):
    """在卸载项名字列表里找本软件的安装项, 返回命中的 DisplayName(小写) 或 ''。

    🔴 v0.4.22: 用 install_kw 匹配(中文软件用中文名), install_ex 排除子串。
    例: 微信 kw='微信' ex=('企业微信','开发者工具') → 命中'微信'而非'微信开发者工具'。
    """
    kw = str(rule.get("install_kw") or rule.get("name") or "").lower()
    ex = tuple(str(x).lower() for x in (rule.get("install_ex") or ()))
    if not kw or installed is None:
        return ""
    hits = [n for n in installed if n and kw in str(n).lower()
            and not any(e in str(n).lower() for e in ex)]
    # 名字越短越可能是主程序(如'微信' vs '微信 4.0')
    hits.sort(key=len)
    return hits[0] if hits else ""


def detect_one(rule, ctx):
    """判一个软件能否配合 AI Passport Voice 用。纯函数：只读 ctx，不改东西。

    🔴 v0.4.22 产品定义: 判"静态兼容性", 不判"此刻开没开"。
    装没装/版本全部来自注册表卸载项(离线), 与进程运行无关 —— 用户看菜单时
    不会先开软件, 基于进程的状态天生对不上真实。

    ctx = {
      "installed": [小写DisplayName] 或 None,        # 装没装
      "installed_versions": {小写DisplayName: ver},  # 版本够不够(v0.4.22)
      "cables": [...], "engine": "...",              # 保留兼容
    }
    返回 dict：name/state/detail/reason/hint/key/mode/cable/setup_url
    detail 精确短标(版本过低/未安装/无语音键), 空则回退 STATUS_LABEL。
    """
    out = {
        "name": rule.get("name", "?"),
        "state": READY,
        "detail": "",
        "reason": "",
        "hint": rule.get("hint", ""),
        "key": rule.get("key", ""),
        "mode": rule.get("mode", ""),
        "cable": bool(rule.get("cable")),
        "setup_url": rule.get("setup_url", ""),
    }
    installed = ctx.get("installed")
    matched = _installed_match(rule, installed)

    # 无内置语音键的软件(当前名单无此类)：装了→无语音键, 没装→未安装, 探针没读到→保守不假报
    if rule.get("no_voice"):
        out["state"] = UNUSABLE
        if installed is None:
            out["detail"] = "无语音键"
            out["reason"] = "无内置语音快捷键（安装状态未读到，不判断装没装）"
        elif matched:
            out["detail"] = "无语音键"
            out["reason"] = "已安装，但无内置语音快捷键"
        else:
            out["detail"] = "未安装"
            out["reason"] = "注册表没找到，且无内置语音快捷键"
        return out

    # 探针没读到注册表 → 保守: 不假报"未安装", 标可用但说明未核实
    if installed is None:
        out["state"] = SETUP
        out["reason"] = "安装信息读不到（非 Windows 或无权限），未核实装没装"
        return out

    # 🔴 装没装: 卸载项没命中 → 未安装(静态结论, 与开没开无关)
    if not matched:
        out["state"] = UNUSABLE
        out["detail"] = "未安装"
        out["reason"] = "注册表卸载项没找到（本机未安装）"
        return out

    # 版本门槛: 从卸载项 DisplayVersion 读(不是进程 exe), 离线判定
    min_ver = rule.get("min_ver")
    if min_ver:
        ver_s = str((ctx.get("installed_versions") or {}).get(matched, "") or "").strip()
        need = _ver_tuple(min_ver)
        # 🔴 必须先判空字符串: _ver_tuple("") 返回 (0,0,0,0) 会被误判"版本过低"
        if not ver_s:
            # 读不到版本 → 不猜"版本过低", 标可用(用户可自己核对)
            out["state"] = READY
            out["reason"] = f"已安装，版本读不到（需 ≥{min_ver}，可自行核对）"
            return out
        ver = _ver_tuple(ver_s)
        if ver == (0, 0, 0, 0):
            out["state"] = READY
            out["reason"] = f"已安装，版本读不到（需 ≥{min_ver}）"
        elif ver < need:
            got = ".".join(str(x) for x in ver[:3])
            out["state"] = UNUSABLE
            # v0.4.23: 短标带目标版本, 用户一眼知道升到哪(否则只说"版本过低"没用)
            out["detail"] = f"版本过低·请升{min_ver}+"
            out["reason"] = f"版本 {got} < {min_ver}，无内置语音键"
            return out
        else:
            out["reason"] = f"已安装，版本 {ver_s} ≥ {min_ver}"

    # 需用户设键的软件：装了也恒为"需配置"（基于调研知识，非真检测）
    if rule.get("need_setup"):
        out["state"] = SETUP
        out["reason"] = "已安装，但默认无语音键，需手动设置一次"
        return out

    out["state"] = READY
    if not out["reason"]:
        out["reason"] = "已安装，默认语音键可用"
    return out


def detect_all(ctx, rules=None):
    """按规则表检测全部软件，返回结果 list（顺序同 rules）。"""
    return [detect_one(r, ctx) for r in (rules if rules is not None else RULES)]


def build_context(scan_running=None, read_version=None, list_cables=None,
                  engine="", scan_installed=None, scan_installed_versions=None):
    """采集真实系统信息 → context。探针可注入（单测传桩，运行用默认实现）。

    默认实现全在 Windows ctypes/sounddevice/winreg，失败一律返回空，
    绝不让检测把主程序搞崩。installed=None 表示没读到(不判"未安装")。
    🔴 v0.4.22: installed_versions 从卸载项 DisplayVersion 读, 判版本不依赖进程。
    """
    ctx = {"running": {}, "versions": {}, "cables": [], "installed": None,
           "installed_versions": {}, "engine": engine}
    # 进程扫描：exe 小写名 → 完整路径
    try:
        ctx["running"] = (scan_running or _default_running)()
    except Exception:
        pass
    # 只对规则表里出现的 exe 读版本，避免无谓开销
    try:
        rv = read_version or _default_version
        seen = set()
        for r in RULES:
            path = _find_proc_path(ctx["running"], r.get("exe", ""))
            if path and path not in seen:
                seen.add(path)
                ctx["versions"][path] = rv(path)
    except Exception:
        pass
    # 声卡列表
    try:
        ctx["cables"] = (list_cables or _default_cables)()
    except Exception:
        pass
    # 已安装软件(注册表卸载项): v0.4.22 起是所有软件判"装没装/版本"的唯一依据
    try:
        ctx["installed"] = (scan_installed or _default_installed)()
    except Exception:
        pass
    try:
        ctx["installed_versions"] = (scan_installed_versions or _default_installed_versions)()
    except Exception:
        pass
    return ctx


def _default_running():
    """Windows 全进程枚举 → {exe小写名: 完整路径}。用 Toolhelp32Snapshot。"""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.windll.kernel32
    TH32CS_SNAPPROCESS = 0x00000002

    class PROCESSENTRY32(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == -1:  # INVALID_HANDLE_VALUE
        return {}
    out = {}
    try:
        entry = PROCESSENTRY32()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            exe_name = entry.szExeFile.lower()
            if exe_name not in out:
                out[exe_name] = _proc_path(entry.th32ProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return out


def _proc_path(pid):
    """按 PID 取 exe 完整路径（QueryFullProcessImageNameW）。失败返回进程名占位。"""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.windll.kernel32
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(h)
    return ""


def _default_version(path):
    """读 exe 文件版本 → (major,minor,patch,build)；失败 → ()。"""
    import ctypes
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
        if not lp or ln.value < 13 * 4:
            return ()
        ms = ctypes.c_uint.from_address(lp.value + 8).value
        ls = ctypes.c_uint.from_address(lp.value + 12).value
        return (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:
        return ()


def _default_cables():
    """列声卡 name 列表。"""
    try:
        import sounddevice as sd
        return [{"name": d.get("name", "")} for d in sd.query_devices()]
    except Exception:
        return []


def _installed_pairs():
    """读注册表卸载项 → [(小写DisplayName, DisplayVersion字符串), ...]。

    🔴 v0.4.22: 检测转为静态兼容性后, 装没装 + 版本都从这里读(离线、与进程无关)。
    读不到(无权限/非 Windows)→ 返回 None, 下游保守不报"未安装"。
    """
    try:
        import winreg
    except Exception:
        return None
    pairs = []
    saw_any = False
    locs = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for root, sub in locs:
        try:
            key = winreg.OpenKey(root, sub)
        except OSError:
            continue
        saw_any = True
        try:
            i = 0
            while True:
                try:
                    child = winreg.EnumKey(key, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(key, child) as item:
                        disp = winreg.QueryValueEx(item, "DisplayName")[0]
                        try:
                            ver = winreg.QueryValueEx(item, "DisplayVersion")[0]
                        except OSError:
                            ver = ""
                    pairs.append((str(disp).lower(), str(ver)))
                except OSError:
                    continue
        finally:
            winreg.CloseKey(key)
    return pairs if saw_any else None


def _default_installed():
    """兼容旧接口: 卸载项 DisplayName 小写名字列表(版本用 _default_installed_versions)。"""
    pairs = _installed_pairs()
    return [n for n, _v in pairs] if pairs is not None else None


def _default_installed_versions():
    """🔴 v0.4.22: 卸载项 {小写DisplayName: DisplayVersion} —— 判版本够不够, 离线不依赖进程。"""
    pairs = _installed_pairs()
    return {n: v for n, v in pairs} if pairs is not None else {}


# v0.4.26 语音键人话标签（撞键预警角标/说明用）。key 与 RULES/ENGINES 对齐。
KEY_LABEL = {
    "right-alt": "右Alt", "ctrl+win": "Ctrl+Win", "win+alt": "Win+Alt",
    "space": "空格", "ctrl+d": "Ctrl+D", "alt+v": "Alt+V",
    "win+h": "Win+H", "ctrl+m": "Ctrl+M", "f9": "F9",
    "ctrl+f10": "Ctrl+F10", "ctrl+f11": "Ctrl+F11",
}


def key_conflicts(results, enabled=None, rules=None):
    """静态撞键预警(v0.4.26)：找出"启用且可用"的软件里谁共用同一语音键。

    🔴 纯静态推导 —— 只读 RULES 的 key + 检测结果 + 勾选态, 不碰系统、不猜
    "此刻谁真抢到了键"。文案一律"可能/同时只有一个响应", 绝不说"检测到冲突"
    (那是假承诺, 同企微教训)。键是我们自己定的, 所以撞键离线可推导。

    参与条件(三条都必须满足, 避免制造假预警):
      1. state == READY（装了+版本够+键可用）; 版本过低/未安装/不支持的不参与;
      2. enabled 里为 True（取消勾选 = 我不用它唤醒, 不算冲突）; enabled=None 全算;
      3. RULES 里有非空 key。

    返回 {"marks": {name: 钥匙标签}, "groups": [
        {"key", "key_label", "names": [软件名...], "note_lines": [灰字行...]}],
        "advice": [需用户手动配合的灰字行...]}
    marks 供勾选行加角标, groups 供撞键组灰字, advice 供"改键/注入不可靠"引导。
    无撞键、无需配合时三者皆空。

    v0.4.27: 文案从空泛的"改成不同键"升级为**指名道姓的具体建议**——
    撞键组里标 key_default 的是默认键持有者(飞书, 不用改), 其余给"改键或只勾一个";
    key_user_action 的软件另出一行独立引导, 避免落空。
    """
    rls = rules if rules is not None else RULES
    key_of = {}
    meta = {}
    for r in rls:
        if isinstance(r, dict) and r.get("name"):
            nm = str(r["name"])
            meta[nm] = r
            if r.get("key"):
                key_of[nm] = str(r["key"])
    by_key = {}
    for r in (results or []):
        if not isinstance(r, dict):
            continue
        nm = r.get("name")
        if not nm or r.get("state") != READY:
            continue
        if enabled is not None and enabled.get(nm, True) is False:
            continue
        k = key_of.get(nm)
        if not k:
            continue
        by_key.setdefault(k, []).append(nm)
    marks, groups = {}, []
    for k, names in by_key.items():
        if len(names) < 2:
            continue
        label = KEY_LABEL.get(k, k)
        for nm in names:
            marks[nm] = label
        holders = [nm for nm in names if meta.get(nm, {}).get("key_default")]
        # 有独立引导的软件不在组文案里重复给建议, 免得两处说法打架。
        others = [nm for nm in names
                  if nm not in holders and not meta.get(nm, {}).get("key_user_action")]
        lines = [f"⚠ 撞键: {'/'.join(names)} 都用{label}（同时运行只有一个响应）"]
        if holders and others:
            lines.append(f"  {'/'.join(holders)} 保持默认；{'/'.join(others)} 请改键或只勾一个")
        elif others:
            lines.append("  到软件设置里改成不同键, 或只勾一个")
        # 其余情况(组内只剩默认键持有者+有独立引导的软件)不重复给建议,
        # 具体操作交给下方 advice 逐条, 避免两处说法打架。
        groups.append({
            "key": k,
            "key_label": label,
            "names": names,
            "note_lines": lines,
        })
    # 独立引导: 我们主动改了键(千问 F11)的软件, 即便不在撞键组也要提醒。
    advice = []
    for r in (results or []):
        if not isinstance(r, dict) or r.get("state") != READY:
            continue
        nm = r.get("name")
        if not nm or (enabled is not None and enabled.get(nm, True) is False):
            continue
        m = meta.get(nm, {})
        ua = m.get("key_user_action")
        if ua:
            advice.append(f"· {nm}：{ua}")
    return {"marks": marks, "groups": groups, "advice": advice}


def key_setup_hints(results, enabled=None, rules=None):
    """v0.4.30 改键引导：给"启用且可用"、且配了 setup_path 的软件生成行尾建议
    "建议设成 X"。🔴 setup_path 只作"哪些软件要提示"的开关, 路径文案不再上屏
    (v0.4.30 用户: 正常人知道去软件设置) —— 路径仍留在 RULES 数据里备查。

    🔴 与撞键无关：语音键已出厂错开(飞 right-alt/千 ctrl+f11/Kimi ctrl+f10),
    静态撞键检测自然归零；但"软件里要设成这个键"是常态引导, 不依赖是否撞键。
    键是我们钦定且已同步注入端 voice-config 的 —— 用户照着设一次就严丝合缝。
    key_default 的软件(飞书)保持默认键, 不用用户改 → 不提示。

    返回 {name: "建议设成 Ctrl+F11"}。
    只给 READY + 启用 + 有 setup_path 的软件, 无符合条件的返回空 dict。
    """
    rls = rules if rules is not None else RULES
    meta = {}
    for r in rls:
        if isinstance(r, dict) and r.get("name"):
            meta[str(r["name"])] = r
    hints = {}
    for r in (results or []):
        if not isinstance(r, dict) or r.get("state") != READY:
            continue
        nm = r.get("name")
        if not nm or (enabled is not None and enabled.get(nm, True) is False):
            continue
        rule = meta.get(nm, {})
        if rule.get("key_default"):
            continue
        path = rule.get("setup_path")  # 仅作提示开关, 路径不上屏(v0.4.30)
        key = rule.get("key")
        if not path or not key:
            continue
        label = KEY_LABEL.get(key, key)
        hints[nm] = f"建议设成 {label}"
    return hints


def legacy_conflict_marks(results, enabled=None, rules=None):
    """v0.4.29 出厂默认撞键角标：基于 legacy_key(软件出厂默认语音键)推导"⚠右Alt撞键"。

    🔴 与 key_conflicts(钦定注入键)的区别：钦定键已出厂错开(飞 right-alt/
    千 ctrl+f11/Kimi ctrl+f10)，静态撞键检测自然归零、角标消失；但用户真机在软件里改键之前，
    这三个出厂默认仍都是右Alt、同时启用会撞——角标提醒的是这个真实存量状态，不是假警报。
    配合 key_setup_hints 的"→ 建议设成 X" = 问题 + 解法。
    key_default 的软件(飞书)也标：它是默认键持有者，让用户知道"这四个默认撞、照建议改一双
    就错开"。用户取消勾选某软件 → 它退出撞键集，角标当场消失。

    返回 {name: "右Alt"}（人话标签）。只给 READY + 启用 + 有 legacy_key 的软件；
    同一默认键至少 2 个才标（单个不构成撞键）。
    """
    rls = rules if rules is not None else RULES
    meta = {}
    for r in rls:
        if isinstance(r, dict) and r.get("name"):
            meta[str(r["name"])] = r
    by_legacy = {}
    for r in (results or []):
        if not isinstance(r, dict) or r.get("state") != READY:
            continue
        nm = r.get("name")
        if not nm or (enabled is not None and enabled.get(nm, True) is False):
            continue
        _rule = meta.get(nm, {})
        lk = _rule.get("legacy_key")
        if not lk:
            continue
        by_legacy.setdefault(lk, []).append(nm)
    marks = {}
    for lk, names in by_legacy.items():
        if len(names) < 2:
            continue
        label = KEY_LABEL.get(lk, lk)
        for nm in names:
            marks[nm] = label
    return marks


def target_status_map(results):
    """检测结果 → {name: 短状态标签}，供勾选行内联显示（v0.4.10 检测勾选合一）。

    优先取 result.detail 精确短标(版本过低/未安装/无语音键)，回退 STATUS_LABEL
    (可用/需配置)，不含 reason/hint —— 菜单里只放一眼能扫完的静态兼容性结论。
    脏数据（非 dict / 无名 / 未知 state）跳过，不让托盘回调崩。
    """
    out = {}
    for r in (results or []):
        if not isinstance(r, dict):
            continue
        nm = r.get("name")
        if not nm:
            continue
        # 精确短标优先(版本过低/未安装/无语音键); 没有才回退 STATE 标签(可用/需配置)
        out[nm] = r.get("detail") or STATUS_LABEL.get(r.get("state"), "?")
    return out


def format_tray_lines(results):
    """检测结果 → 托盘状态行（灰字）。每软件一行，状态+原因+引导压一行。

    兼容保留：旧版/调试可用；v0.4.10 起主菜单改用 target_status_map 内联,
    此函数不再进托盘菜单。
    """
    lines = ["检测配对（仅系统可读取的信号）:"]
    for r in results:
        mark = STATUS_MARK.get(r["state"], "?")
        label = r.get("detail") or STATUS_LABEL.get(r["state"], "?")
        line = f"{mark} {r['name']}: {label} — {r.get('reason','')}"
        # 需配置/不满足才附引导，可用的只显示状态（少打扰）
        if r["state"] in (SETUP, UNUSABLE) and r.get("hint"):
            line += f"｜{r['hint']}"
        lines.append(line)
    lines.append("注：快捷键/麦克风是各软件私有配置，需你在软件里确认")
    return lines
