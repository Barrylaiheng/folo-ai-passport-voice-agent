# 鏇存柊鏃ュ織锛堝巻鍙插瓨妗£ 路 v0.3~v0.4 demo 闃舵锛塡n
> 鏈枃浠舵槸 v1.0.0 涔嬪墠鎵€鏈夊巻鍙茬増鏈殑瀛樻。锛屼粎渚涙函婧愶紝涓嶄唬琛ㄥ綋鍓嶇姸鎬併€俓n> 褰撳墠姝ｅ紡鐗堟湰涓庡彉鏇磋浠撳簱鏍圭洰褰 [CHANGELOG.md](../CHANGELOG.md)銆俓n

## v0.4.15（在途·待 B 机 Kimi 真机验证）· 2026-12-14（Kimi 手势改回 hold+agent：修 §38 定位的"千问 Kimi 手势相反"）

**起因**：v0.4.14 把千问/Kimi 一刀切改成 A 机同款 tap（点按）。B 机真机验收
（事件簿 §38）结果：**千问 Ctrl+F11 通过**（tap 正解，闭环），但 **Kimi Ctrl+F10 仍不进录音**。

**根因（§38）**：两家手势语义相反，v0.4.14 只修对一半。
- 千问："一按就有，不用松开、不用长按" = **tap**（点一下开、再点一下停）。
- Kimi：用户真人实测"它是要按住、就是要 hold 住" = **hold**（按住录音、松开停）。
- §36 用 `inject_style=agent`（tap）统一覆盖两者，对千问是正解、对 Kimi 把原本需要的 hold 改没了。
  两次出手各错一半：v0.4.13 裸 hold（无节奏/attach/聚焦）不进；v0.4.14 带节奏 tap 语义错也不进。

**修复（只动 Kimi 一支，千问与其余 6 个冻结）**：
- `voice-config.json` / `.example.json`：Kimi `voice_key_mode` tap → **hold**；
  `inject_style=agent` 保留、`ctrl+f10` / `inject_method=sendinput` 不变。
- `btrigger_daemon.py`：新增 **agent_hold** 手法（照抄 A 机 `_press_hold_voice_key` /
  `_release_held_voice_key`）：开录 = attach 默认桌面 + UIA 聚焦输入框 + 修饰键↓各 30ms 节奏 +
  主键↓保持；停录 = attach + 主键↑ + 30ms + 修饰键↑。用**独立状态 `_agent_hold`**，
  与主循环"停录优先抬键"的全局 `_held_key` 完全隔离，抬起通道取按下时的记录（sendinput 不卡键）。
- `inject_resolved()`：`style=agent` 分支按 `mode` 分流 —— tap 走 agent_tap_key（千问冻结）、
  hold 走 agent_hold（Kimi）。其余 6 个无 style，仍走原生 tap_key/press_hold_key。
- **前端/托盘/勾选菜单、键值、通道、千问分支、其余 6 个软件：一个字没动。**

**自检**：全量 257 项测试 OK（新增 4 项 agent_hold 门禁）、编译 OK、scope 门禁 PASS、
两包解包校验 PASS（Kimi=hold+agent、千问=tap 冻结、其余原生、A 包 onedir 运行时齐全）、exe 冒烟 OK。

## v0.4.14（在途·待 B 机真机验证）· 2026-12-14（千问/Kimi 改 A 机同款真人节奏 tap+attach+聚焦：修 §35 定位的"发键手法不对"）

**起因**：v0.4.13 已把千问/Kimi 换成 SendInput 通道，B 机真机验收（事件簿 §34）确认
**sendinput 通道确实生效，但千问/Kimi 仍不进录音** —— §32.5 预想的最坏结果应验。
随后用户给出决定性线索（§35）：**同一版本、同一份配置的 A 机，Kimi/千问却正常**。
B 机实查三方印证（A 机源码 + 用户实测 + B 机日志）定位真根因：

**根因（修正 §34）**：不是"搜狗/Electron 过滤一切注入键"，也不是通道问题 —— A 机同样用
SendInput 且正常。差异在**发键手法**：
- A 机 `hotkey_forwarder.py` 的 `_tap_key`：**tap 点按**，30/80/30ms 真人节奏（修饰键↓→30ms→
  主键↓→80ms→主键↑→30ms→修饰键↑），每次注入前 `attach_to_default_desktop()` 挂接
  WinSta0\\Default 桌面，UIA 把光标塞进输入框；开/停各点一次（toggle）。
- B 机 `btrigger_daemon.py` 旧版：**hold 按住约 5 秒**直接发，无真人节奏、无 attach、
  无聚焦。千问本人描述"一按就有，不用松开、不用长按"（= tap 语义），手法与软件期望相反。
- 所谓"同一个工具"其实是两个不同 exe（A 主转发器 / B 按键助手），共用同一份配置造成
  "逻辑一样"的错觉，注入代码是两套。

**修复**（只动 B 机千问/Kimi 的注入手法，前端/交互/托盘/勾选菜单一个字不改）：
- B 机新增 A 机同源四个函数：`attach_to_default_desktop()`、`_focus_foreground_input_box()`
  （pywinauto 可选，缺失静默降级，B 包保持零依赖）、`resolve_inject_style()`、`agent_tap_key()`
  （30/80/30ms 真人节奏 toggle）。
- 配置层只给千问/Kimi：`voice_key_mode` hold→tap、`inject_style=agent`；键值 ctrl+f11/
  ctrl+f10 与 `inject_method=sendinput` 通道**不变**。其余 6 个不带 inject_style → 原生手法。
- `inject_resolved()` 加 `style` 参数，agent 走 `agent_tap_key`、缺省保持 v0.4.13 行为。
- A 机版本横幅同步 v0.4.14（A 机逻辑未改）。
- 新增门禁 `test_btrigger_agent_tap.py`（7 项）+ `tools/verify_v0414_pkg.py`：锁住只有
  千问/Kimi 走 agent、30/80/30 时序、toggle 开/停各一次、键值和通道未变、6 个未污染。
  **全量 253 项 OK**、编译 OK、scope PASS、两包解包校验 PASS、exe 冒烟 OK。

**验收**：仍是**在途测试包**。B 机装 v0.4.14 重点验千问 Ctrl+F11、Kimi Ctrl+F10 对着设备
说话能**真的进录音**（日志"注入成功"不算数），托盘显示对应软件；回归其余 6 个不许被改坏。
见 `docs/BMACHINE-ACCEPT-v0.4.14.zh-CN.md`。万一仍不进：说明 Electron/输入法钩子过滤一切
注入键，下一步只能走 UIAutomation 直接点录音按钮（不再是键盘模拟），到时另行评估。

## v0.4.13（在途·待 B 机真机验证）· 2026-12-14（修千问/Kimi 真人按进录音、程序按不进：这两个改走 SendInput 扫描码）

**起因**：v0.4.12 在 B 机真机验收（事件簿 §28/§29/§30）——崩溃修好、4 个曾崩的键全通，
但**千问、Kimi 两个程序注入的键发出去了、软件就是不进录音**。B 机做了关键真人对照实验（§30）：
- 千问：真人手动按 Ctrl+F11 **一按就进录音**（不用长按）；btrigger 程序注入 Ctrl+F11 不进。
- Kimi：真人按 Ctrl+F10 进语音输入（§29 + 用户 12-14 现场确认）。
- 同一个键、同一个软件、同一份配置，唯一差别是"人手按"还是"程序模拟按键"。

**根因**：B 机注入一直用 `keybd_event`（VK 方式，§14 定案，微信/QQ/WorkBuddy/Trae 靠它真机通过），
但千问走搜狗输入法全局钩子、Kimi 是 Electron 全局快捷键，都不认 `keybd_event` 模拟的按键。
键位、软件设置、前端全部正确——卡点 100% 在注入通道这一层。

**修复**（只动注入层，前端/交互一个字不改）：
- B 机 `btrigger_daemon.py` 加入第二条注入通道 `SendInput`+扫描码（屏幕键盘/真人按键同款事件，
  结构与 A 机 `hotkey_forwarder` 同源；异常降级 keybd_event）。
- 配置层千问/Kimi 打 `inject_method=sendinput`，其余 6 个不带该字段 → 保持 `keybd_event`。
  **已真机通过的 6 个键值和通道一个字不动**，只给这两个换通道。
- `inject_resolved/tap_key/press_hold_key` 把 method 一路传到 `_send_key`；hold 的抬起用按下时
  记录的通道，保证 sendinput 按下必 sendinput 抬起（不卡键）。
- 新增门禁 `test_btrigger_inject_method.py`（8 项）：锁住千问/Kimi=sendinput、其余=keybd、
  缺省回落 keybd、hold 成对同通道。全量 246 项 OK、编译 OK、scope PASS。

**验收**：仍是**在途测试包**，未发正式 Release。B 机装 v0.4.13 重点验：千问 Ctrl+F11、Kimi Ctrl+F10
对着设备说话能进录音、托盘显示对应软件；回归其余 6 个不许被改坏。特别是千问——日志"注入成功"
不算数，要看软件**真的进录音态**。见 `docs/BMACHINE-ACCEPT-v0.4.13.zh-CN.md`。

## v0.4.12（在途·待 B 机复验）· 2026-12-14（修 v0.4.11 崩溃：补齐 B 机键表 space/right-alt/f10/f11 + 注入异常不杀进程）

**起因**：v0.4.11 在 B 机真机验收（事件簿 §25）——微信/QQ 修复生效，但豆包/飞书/千问/Kimi
**一按 Passport 就弹 btrigger 报错框、托盘消失、30 分钟重启 10 次**。v0.4.11 判不通过。

**根因（用代码定位，比 B 机"hold 状态机抛错"的猜测更准）**：
B 机 `btrigger_daemon.py` 的键表 `VK_SCAN` 是精简版，只含 ctrl/alt/shift/win/enter/d/v/h/f6，
**缺 space/right-alt/f10/f11**。`resolve_key_spec` 遇到这四个键名在第 429 行 `raise ValueError`，
事件循环没有 catch → 未捕获异常弹 PyInstaller traceback、进程崩、托盘消失。
微信/QQ 的 ctrl+win/win+alt 恰好在表里所以通过；成功的 4 个与崩溃的 4 个，分水岭就是键名在不在表里。
日志里"全局键兜底"字样是 `press_hold_key` 写死的文案，不代表真走了兜底分支（B 机 §25 对此有误读）。

**修复**：
- B 机 `VK_SCAN` 补全 space/right-alt/f10/f11 + F1–F12 + 字母数字/左右修饰键（键值与 A 机
  `hotkey_forwarder` 的 `VK_SCAN`+`_KEY_EXTRA` 同源，PS/2 set-1）。**只增不改**：用 `setdefault`
  补全,微信/QQ/WorkBuddy/Trae 已真机通过的键位定义(ctrl/win/alt/d/v/f6)一字未动。
- 新增 `_resolve_keys_safe(spec, action)`：`resolve_key_spec` 的 ValueError 收口成 `[err] 注入异常`
  日志并跳过本次注入，`tap_key`/`press_hold_key` 都走它——以后未知键只记日志，不再弹框崩溃。
- A 机版本横幅同步 v0.4.12（A 机逻辑未改，仅为版本口径一致）。
- 新增 `tools/verify_keytable.py` + `windows/tests/test_btrigger_keytable.py`（8 项：8 软件键名全解析/
  崩过的 4 键在表/已验证键位未变/未知键不抛）。**全量 238 项 OK**、scope PASS、py_compile OK。

**收口**：真机复验清单 `docs/BMACHINE-ACCEPT-v0.4.12.zh-CN.md`——豆包/飞书/千问/Kimi 逐个
确认收音且不弹框、托盘不消失；再回归微信/QQ/WorkBuddy/Trae。**不回退 v0.4.11 的路由修复**
（微信 ctrl+win、QQ win+alt 已真机通过）。复验通过后方转正式版、发 Release。

## v0.4.11（已发布测试包，真机结论：微信/QQ 通过，4 软件崩溃）· 2026-12-14（B 机注入路由对齐 A 机：点微信/QQ 不再跳 WorkBuddy）

**起因**：用户困惑"A 机跑通了，为什么 B 机不能直接搬同样逻辑"。全量审计确认：
A/B 共用同一份 `voice-config.json`(8 软件)与 `pair_detect.py`，匹配函数也几乎逐行相同，
但"真正按键"是两份独立执行代码，且已经分叉：

**根因（真机日志坐实：点微信/QQ 都出现 `注入 ctrl+d … 找回 'WorkBuddy'`）**：
1. A 机 `_match_app` 遍历完整 `self.apps`(8 项)，微信/豆包能命中→走 use_fallback 兜底键；
   B 机注入路径 `match_app(apps,...)` 用的是 **6 项可注入子集**(v0.4.10 为托盘拆表时
   把注入侧也留在了子集)，微信/豆包落空→`resolve_voice_target` 找回 WorkBuddy→注 ctrl+d。
2. 即使命中，B 机注入写死 `tap_key(target["voice_key"])`，而微信/豆包无 voice_key → KeyError。
3. QQ 配 `exe_contains=QQNT`，B 机真机旧版进程是 `QQ.exe` → 匹配不到 → 同样找回 WorkBuddy。
4. B 机所有专属键一律 tap，无视 `voice_key_mode=hold`（QQ/飞书/千问/Kimi 都配了 hold）。

**修复**：
- B 机新增纯函数 `app_needles(app)`（title+exe+exe_aliases 统一匹配）、
  `resolve_app_injection(app,fb_key,fb_mode)`（专属键用 voice_key/mode，use_fallback 用
  app 自带 fallback_key/mode）、`inject_resolved(key,mode,phase)`（hold 按下保持/tap 点击）。
- 主循环 voice_key / enter 两处 `match_app` 改用 `full_apps`（完整 8 项）；注入改走
  `resolve_app_injection` + `inject_resolved`，不再直接取 `target["voice_key"]`。
- QQ 配置加 `exe_aliases:["QQ.exe"]`（两份 config）；微信加 `fallback_key:ctrl+win`、
  豆包 `fallback_key:space`（v0.4.23 全局兜底改成 space 后微信曾注错键，这次按 app 各自记）。
- A 机同构：`_match_app` 认 exe_aliases、use_fallback 从 app 读 fallback_key/mode；
  `_recover_agent` 与两处 `find_app_windows` 调用补 aliases。两端逻辑一致，不再是两份分叉实现。
- 新增 `windows/tests/test_btrigger_routing.py`（15 项：完整表匹配/各 app 兜底键/QQ 别名/
  hold 手势/A 机同构）。全量 **230 项 OK**、scope PASS、py_compile OK。

**收口**：真机验证清单——① B 机前台微信说话→应注入 `ctrl+win`(hold)，托盘"话打到→微信"；
② 前台豆包→`space`；③ 前台 QQ→`win+alt`(hold)，不再跳 WorkBuddy；④ 飞书/千问/Kimi
专属键按住/抬起成对。验收通过后方可重建 A+B exe、更新资料库包、提交、发 Release。

## v0.4.10（覆盖重发）· 2026-12-13（修复 B 机托盘勾选栏缺微信/豆包）

**起因**：用户 B 机真机反馈"除了微信其它都不显示 / 微信豆包没了"。审计先证伪了两轮误判
（"微信没删"、"版本对了反而不显示"），第三轮用真实配置加载路径查出真 bug：

**根因**：B 机加载配置时按 `voice_key` 过滤出**注入子集**（6 个有键软件），托盘勾选栏
却错用了这个子集。微信/豆包走全局键兜底、`voice_key=None`，被过滤掉 → 勾选栏只剩 6 个，
微信/豆包消失。A 机菜单用完整配置故不受影响。此前审计用完整配置手工构造 ctx，
没走真机加载路径，测出"8 个全在"是**测法错**（违反"先怀疑测法"铁律）。

**修复**（btrigger_daemon.py）：
- 新增纯函数 `split_apps_for_display(full_apps)` → (注入子集, 展示全集)，显式拆开两张职责
  不同的表：注入表=有键的(发按键用, `tap_key(target["voice_key"])` 塞无键会崩)；展示表=配置
  全集(勾选栏用, 含 use_fallback 软件)。两者共享同一批 dict 引用，勾选写回 enabled 注入侧同步。
- 配置加载保存 `full_apps`；托盘 ctx 用 `full_apps`；注入仍用 `apps`。toggle 写回索引
  因展示表保序而对齐。
- 新增 TestDisplayVsInjectSplit（4 项回归测试）。全量 215 项 OK、scope PASS、编译 OK、
  真机配置路径渲染确认 8 个软件（含微信/豆包）全在。

## v0.4.10（覆盖重发）· 2026-12-13（B 机托盘 1:1 复刻 A 机前端）

**起因**：用户 B 机更新到 v0.4.10 后反馈"托盘前端不是我想要的，没有复刻 A 机的"，
明确要求 B 机托盘与 A 机保持风格、最好 1:1 并实现功能。审计确认 v0.4.37 只给了
三行只读状态、`actions/groups/pairs` 全空（右键除"打开日志"没任何东西）——确实没复刻。

**做法**：把 A 机完整菜单结构搬到 B 机助手 btrigger_daemon：
- 首屏从 3 行扩成"3 行状态 + 改设置入口"，检测到待配软件时追加一行提示。
- 新增「改设置、换软件 ▸」级联菜单，与 A 机逐项一致：软件勾选栏（按通信/AI
  分组 + ✓/✗ + ⚠撞键角标 + →建议设成 X）、检查哪些软件能用、配置 XX…（设置页）、
  打开配置文件、找其他电脑。勾选可点，切 apps[].enabled 并写回 voice-config.json。
- 数据源全部真实：pair_detect 顶层只依赖标准库（sounddevice 是函数内可选导入），
  B 机可直接 import 而不破坏零依赖；检测结果/撞键/建议都现跑现算，不造假。
- 回调接全：toggle/cfg/scan/detect/guide（tray_icon 早内建这套机制，A 机在用）。

**刻意不搬**（B 机无真实数据，搬了就是假状态）：设备连没连、音频推流、副机从属树
——都是主机职责，B 机看不到。"找其他电脑"保留入口但明确写"见主机托盘"。

**设备树表达（同日追加）**：用户给 A 机设备树截图（本机 ● 主机 · 当前 / ├─ 副机…
），要求 B 机这段按分机视角换说法。改 tray_status_lines 第 2/3 行为
"本机 ● 分机 <id> · 当前" + "└─ 主机 <IP> · 最近触发 X"。第 1 行"话打到"仍是 P0
不放树开头。树固定两行（B 机只收 A 机一个上级、不挂副机，画多即编造）；主机显示 IP
因 A 机发包只带 event/phase 不带机器名。**不加心跳**（用户明确"表达不一样就行"），
主机行仍是真实触发时间、不造假在线绿灯。新增 2 项设备树测试。

**验证**：新增 test_btrigger_full_menu.py（11 项）+ 设备树 2 项，全量单测 211 项 OK、
check_scope PASS、py_compile OK；用真实 voice-config + pair_detect 渲染菜单确认 1:1 效果。

**发布**：覆盖同名 v0.4.10 zip（资料库）。🔴 B 机已装旧 v0.4.10 的用户需重新下载解压安装
（同名覆盖，无法靠版本号区分，只能重装或比对托盘是否有「改设置」入口）。

## v0.4.37 · 2026-12-13（B 机托盘：一眼看话打到哪个软件）

**起因**：A 机这条线收尾，转去 B 机。用户要求 B 机也要托盘，且明确优先级——
"打到哪个软件"最重要，"主机连没连上、声音有没有通"次要；并强调 B777 里不能显示"主机"。

**做法**：审计确认不能直接搬 A 机托盘（它是主机专属：设备连接判定/beacon 监听/VBAN 推流
全是主机职责，B 机没有这些链路，搬过去只能显示空壳假状态）。选方案 A——给 B 机助手
`btrigger_daemon` 自带托盘，因为它注入前本就判出目标 App（`match_app`），P0 数据现成。

- **P0「话打到 → XX · N 秒前」**：模块级共享状态 `_tray_state`，在真实注入点写目标
  （前台命中/找回/兜底系统语音键），托盘 `menu_fn` + `status_fn`（悬停 tooltip）都显示，第一行即它。
- **身份固定「分机 + 名字」**：默认 DeskFlow 屏幕名/计算机名，`--role-label` 可覆盖；
  绝不显示"主机"（用户明确 B777 不能显示主机）。
- **P1「主机 IP · 最近触发 N 分钟前」**：用真实 `learned`/`learned_at`，不造假"已连接/断开"
  二态（A 机只在说话时发事件、无心跳）；没收到过显示"未连接"。
- **不显示声音通断**：音频走 VBAN→CABLE 独立链路，助手只管按键那半边、碰不到音频，
  显示即假状态（项目铁律：不假承诺）。
- 默认开托盘（`--no-tray` 关），`--dry-run` 不弹；自启 bat / `setup-bmachine.cmd` 无需改（无参即默认开）。
- `tray_icon` 改顶层静态 import（纯标准库，不破坏 B 机零依赖；PyInstaller 自动收进 exe）。
- 新增 `windows/tests/test_btrigger_tray.py`（12 项：优先级/身份不显示主机/真实时间戳/兜底/空状态）。

**验证**：全量单测 + check_scope + py_compile 通过（见下）。**未重建 exe / 未打 B 机包 / 未发布**——
发布前需在 btrigger spec 包里补打 `passport-voice.ico`（缺了有内嵌兜底，不阻塞）。

## v0.4.36 · 2026-12-13（钉钉整条移除名单：用户拍板"不要钉钉了"）

**起因**：v0.4.35 改 manual 手动模式后，用户明确"手动太麻烦，搞了那么久，把钉钉去掉吧"。
三轮真机已证钉钉过滤 SendInput 合成键（换键/换手势/换注入方式均无效），自动唤起这条路走不通；
手动模式体验又差。既然用户要的是"像别的应用一样自动唤起"，钉钉做不到 → 整条移除，不留半吊子。

**改动**（做减法，manual 机制一并删除——无应用使用即死代码）：
- `pair_detect.py`：RULES 删钉钉条目；APP_CATEGORY 删"钉钉:通信"（名单 9→8）；
  KEY_LABEL 删 ctrl+f9/shift+win；删 `is_manual()` 及三个静态分析函数里的 manual 跳过分支；
  三处 docstring 更新。版本历史 v0.4.36 条目交代知识去向。
- `hotkey_forwarder.py`：删 `press_agent_voice_key` 的 manual 静默分支、托盘行尾"手动点麦克风"文案。
- 两份 `voice-config*.json`：删钉钉 app 条目。
- 测试：删 `TestManualApp`、VoiceConfigSyncTests 两个钉钉用例；新增
  `test_dingtalk_removed_from_roster`（RULES/CATEGORY/KEY_LABEL/is_manual 三处无钉钉）、
  `test_dingtalk_absent_from_both_configs`（两份配置无钉钉）、`test_all_eight_apps_present`（9→8）；
  更新 KeySetupHint/LegacyConflictMark/托盘菜单断言。
- AGENTS / WAKE-APPS 同步。

**验证**：全量单测 **186 项 OK**、check_scope PASS、py_compile OK、两份 JSON valid、
源/配置无残留钉钉（仅历史记录注释 + 防复活门禁 + 纯算法样本）。
**用户操作**：钉钉不再出现在托盘名单，不再被检测/注入。其余 8 个应用不受影响。
未提交、未重建 exe、未发布。

## v0.4.35 · 2026-12-13（钉钉改 manual 手动模式：合成键注入这条路证伪，放弃自动注入）

**起因**：v0.4.34 改 tap 后真机仍"没反应"。回查 `forwarder.log`（02:23 实时）证实注入端
**全程正常**：tap 两次完整 Ctrl+F9 点击（`Ctrl↓→F9↓→F9↑→Ctrl↑`）都发了、前台判定='钉钉'、
音频块送达（20~37 块）。⇒ 键、手势、音频三项都对，钉钉就是不认——根因是**钉钉过滤
SendInput 合成键**，与键位/手势无关。三轮真机纠正串联：
- v0.4.33 Shift+Win→Ctrl+F9（换键）→ 无效；
- v0.4.34 hold→tap（换手势）→ 无效；
- 本轮已备好 `--inject-mode vk`（换扫描码/VK）隔离测试，用户反馈"太麻烦"→ 放弃继续验证。

用户拍板选 **手动触发先能用**：钉钉手动点输入框麦克风能录音、CABLE 声音送得进去（真机已证），
那就不要自动注入了。🔴 之前三轮"换键/换手势"方向全错，向用户明确承认。

**改动**（四处同源 + 门禁，钉钉彻底退出键体系）：
- `pair_detect.py`：钉钉 RULES 加 `manual: True`、新增 `is_manual()`；`key_conflicts` /
  `key_setup_hints` / `legacy_conflict_marks` 三个静态分析函数都跳过 manual 应用——
  对不注入键的应用说"建议设成 Ctrl+F9"是假承诺。key/mode 保留仅作可逆历史记录。
- `hotkey_forwarder.py`：`press_agent_voice_key` 命中 manual 应用 → 静默跳过（不注入键、
  不兜底、不找回，否则会把焦点切回 WorkBuddy 打字）；开/停成对。托盘行尾改"· 手动点麦克风"。
- 两份 voice-config 钉钉加 `manual: true`（真正注入用的开关）。
- 测试：新增 `TestManualApp`（manual 命中零注入/不兜底/成对）+ `VoiceConfigSyncTests` 加
  manual 四处同源断言；更新 KeySetupHint/LegacyConflictMark/托盘菜单里钉钉旧断言。
- AGENTS / WAKE-APPS 同步。

**验证**：全量单测 **188 项 OK**、check_scope PASS、py_compile OK、两份 JSON valid。
**用户操作**：钉钉里手动点输入框麦克风开始说话，说完再点一下停；声音经 CABLE 送达。托盘不再尝试
自动唤起钉钉。未提交、未重建 exe、未发布。

## v0.4.34 · 2026-12-12（钉钉 hold → tap：真机"松开后才录音"锁定手势错配）

**起因**：v0.4.33 把钉钉钦定键换成 Ctrl+F9 后真机仍"没反应"。用户回传两条决定性观察：
- 手动点钉钉输入框麦克风按钮后说话**能收音** → CABLE 音频链路完全正常，排除声卡/音频问题；
- **Ctrl+F9 是松开之后才开始录音** → 键被识别、但触发时机是 keyup。

回查 `forwarder.log`（04:34 实时）证实注入端全程正常：`ctrl+f9 按住 → 抬起`、每轮 24~57 个音频块送达。
⇒ 根因不是键被过滤（我上一轮判断错了），是**手势语义配反**：钉钉 Ctrl+F9 是 tap（点一下起录、
再点一下停），我们配了 hold（按下保持、松开结束）→ 钉钉直到 voice.end 发"松开"那刻才起录，
那时用户话说完了，录到空气。

**改动**（四处同源 + 门禁）：
- `pair_detect.RULES` 钉钉 `mode: hold→tap` + hint 说明；两份 voice-config 钉钉
  `voice_key_mode: hold→tap`（🔴 这是真正注入用的手势， RULES.mode 只做静态分析，两者必须一致）。
- `test_pair_detect.py`：钉钉专项测试加 `mode==tap` 断言；新增 `VoiceConfigSyncTests` 读真实
  两份 voice-config，锁死钉钉 `voice_key`/`voice_key_mode` 与 RULES 同源——防再次配反。
- AGENTS / CHANGELOG 同步。

**验证**：全量单测 OK、check_scope PASS、py_compile OK、两份配置 mode/key 与 RULES 一致。
**待真机复验**：改成 tap 后"按下即录、松开发第二次点击停止上屏"是否与钉钉实际 toggle 行为一致。
未提交、未重建 exe、未发布。

## v0.4.33 · 2026-12-12（钉钉 Shift+Win → Ctrl+F9：真机确认语音键）

**起因**：用户看托盘菜单截图后指出——钉钉真机语音键是 **Ctrl+F9**，不是 v0.4.28 钦定的 Shift+Win。
同类真机纠正（v0.4.32 千问 F9→Ctrl+F11）：钦定键必须以真机实际可设的键为准，否则前端照着改、
注入端发另一个键 = 假承诺。v0.4.32 记"钉钉不动"是当时的判断，现被真机信息推翻。

**改动**（四处同源，缺一即假承诺）：
- `pair_detect.py`：RULES 钉钉 key `shift+win→ctrl+f9`、hint 同步、KEY_LABEL 加 Ctrl+F9；
  相关注释/docstring（key_setup_hints / legacy_conflict_marks）更新为钉 ctrl+f9。
- 两份 voice-config 的钉钉 `voice_key→ctrl+f9`（🔴 与 RULES 同步，真正注入键在这里）。
- 测试：新增 `test_dingtalk_key_ctrl_f9`（KEY_LABEL 标签 + 不与飞书撞右Alt），
  更新四键互异断言、行尾建议断言、托盘菜单精确匹配。
- 文档：WAKE-APPS / AGENTS 同步；CHANGELOG 本条。

**窗口期**：注入端已发 ctrl+f9，真机钉钉设成 Ctrl+F9 之前唤不醒；设完立即对齐。
**⚠️ 注入能否触发待真机复验**：旧"合成键被钉钉过滤"是右 Alt 下测得，改走 Ctrl+F9 全局热键后
能否注入触发未知；能则定，不能退回手动，不空头承诺。未提交、未重建 exe、未发布。

## v0.4.32 · 2026-12-12（千问 F9 → Ctrl+F11：真机只收组合键）

**起因**：用户真机截图（钉钉 AI语音输入页 + 千问 语音输入法页）纠正两处认知：
- 钉钉红字"可使用 Ctrl、Shift、Alt + 其他按键的组合键" → 钉钉能设 Ctrl+F10 这类组合，键位灵活（不是只能双修饰键）。
- 千问语音输入法页**只收组合键**（右Alt / Ctrl+Win / Win+Alt / 自定义组合），设不了单键 F9 —— 上一版钦定 F9 是假承诺。用户拍板千问改 **Ctrl+F11**（真机已设成「左Ctrl+F11」）。

**改动**：千问 RULES key `f9→ctrl+f11`、KEY_LABEL 加 Ctrl+F11、两份 voice-config 的 voice_key 同步 `ctrl+f11`；
更新相关注释/docstring、测试断言、WAKE-APPS / AGENTS 文档。
**钉钉不动**：千问离开 Win+Shift 后，钉钉 Shift+Win 不再与之冲突，保持 v0.4.28 现值。

**窗口期**：注入端已发 ctrl+f11，真机没设成之前千问唤不醒；设完立即对齐。

## v0.4.31 · 2026-12-12（名单外说话静默 + 删「语音键切换」按钮）

**起因**：用户看菜单后问"这两个功能都不用了吧"（指「语音键: 豆包语音（切换）」和「检查哪些软件能用」），
拍板：**名单外软件（浏览器/记事本等没适配的软件）说话不需要**；「检查哪些软件能用」留待以后迭代。

**改动**：
- `press_agent_voice_key`：`not app`（名单外）直接静默 return——既不注入兜底键、也不落入
  "确定性找回"（切回 WorkBuddy 打字也不再发生）。名单内 `use_fallback`（微信/豆包无专属键）
  仍走兜底键，服务范围内不受影响。
- 菜单删掉 `IDM_ENGINE`「语音键: XXX（切换）」项；「检查哪些软件能用」(`IDM_DETECT`) 保留。
- 底层 `ENGINES`/`_on_engine`/callbacks 注册保留：`_on_guide` 在豆包处于 SETUP 时仍自动把兜底键
  对齐到豆包 `space`，保证名单内 use_fallback 软件照常用。只是不再有用户手动切换入口。
- 🔴 边界：名单外静默与 `voice_fallback.enabled` 开关无关，关/开都不注入；这是产品范围收缩，
  不是开关行为。名单外不属于本工具服务范围。

**验证**：全量 183 项单测 OK；check_scope PASS；py_compile OK。名单外用例改静默断言、
hold 用例改用名单内微信、菜单断言删引擎项。未提交/未重建 exe/未发布（等真机验证）。

## v0.4.30 · 2026-12-12（改键建议去掉设置路径，只留"建议设成 X"）

**起因**：用户看菜单后觉得 `→ 建议设成 Shift+Win（设置→AI语音输入→快捷键）` 里的路径太啰嗦——
"正常人都知道去软件设置"。

**改动**：
- `pair_detect.py` `key_setup_hints()`：文案从 `建议设成 X（{path}）` 精简为 `建议设成 X`。
  🔴 `setup_path` 字段**保留**（作"哪些软件要提示"的开关 + 路径数据备查），只是不再上屏。
- 测试：断言改为精确匹配无路径文案，新增 `test_no_setup_path_in_hint_text`。
- 文档：WAKE-APPS 菜单示例同步去掉路径。

**验证**：全量 183 项单测 OK、check_scope PASS、py_compile OK。

## v0.4.29 · 2026-12-12（撞键角标回归：角标 + 建议并存）

**起因**：用户看 v0.4.28 真机菜单后反馈"冲突提示没了！"，明确要"⚠右Alt撞键角标 + 建议设成 XXXX"
两者并存——角标说"为什么要注意"（问题），建议说"具体怎么做"（解法）。

**改动**：
- `pair_detect.py`：RULES 给钉钉/飞书/千问/Kimi 加 `legacy_key: right-alt`（软件出厂默认语音键）；
  新增 `legacy_conflict_marks()` 基于 `legacy_key` 推导 ⚠右Alt撞键角标（READY+启用+有 legacy_key，
  同一默认键 ≥2 才标；key_default 的飞书也标）。与钦定注入键的 `key_conflicts()` 分开——
  前者标"没改键之前默认抢右Alt"的存量状态，后者标"钦定键"的实时冲突，互不干扰。
- `hotkey_forwarder.py` `_settings_items()`：行尾渲染顺序改为 `状态 → ⚠右Alt撞键 → → 建议设成 X（路径）`，
  角标和建议都只给"可用且勾选"的软件，取消勾选一起消失。
- 底部灰字说明**仍不恢复**（用户只要行内角标+建议，不要底部一大坨）。

**验证**：全量 182 项单测 OK（原 177 + 新增 5 项 LegacyConflictMarkTests）、check_scope PASS、py_compile OK。

## v0.4.28 · 2026-12-11（四键出厂错开 + 行尾改键引导，去掉撞键角标/灰字）

**起因**：用户看 v0.4.27 前端后要求精简——把底部一大坨撞键说明砍掉，把建议直接内联到
软件行尾"→ 建议设成 X"；并提出"想用我们软件就按钦定的冷门键配，用冷门键避免和别的软件冲突"。
随后用户给出 4 张真机截图，坐实钉钉/飞书/千问/Kimi 的语音键**都可自定义**（推翻 v0.4.27
"钉钉改键无效""Kimi 未坐实"两个保守判断）。

**改动**：
- `pair_detect.py`：RULES 四键错开——钉钉 `right-alt→shift+win`（截图：已设 Shift+Win+开全局语音输入）、
  Kimi `right-alt→ctrl+f10`（截图：设置→快捷键可改）、千问 f9、飞书 right-alt（默认键）；
  KEY_LABEL 加 Shift+Win/Ctrl+F10；删 `key_user_action` 旧字段，改 `setup_path`；
  新增 `key_setup_hints()` 生成行尾"建议设成 X（路径）"（READY+启用+有 setup_path 才提示）。
- 两份 voice-config 的钉钉 `voice_key→shift+win`、Kimi `→ctrl+f10`（🔴 与 RULES 同步）。
- `hotkey_forwarder.py` `_settings_items()`：删撞键角标和底部 groups/advice 灰字，行尾内联改键引导。
- 测试：test_pair_detect 加 KeySetupHintTests（4 项）+ 四键互不相同断言；test_pair_tray 改 2 项；
  全量 **177 项绿**、check_scope PASS、RULES vs 两份 voice-config 键位一致性脚本全对齐。
- WAKE-APPS/AGENTS/CHANGELOG 同步。

**审计结论（一键跳设置页做不到）**：实测 `feishu://settings` 只开主界面、`kimi://settings` 报错当文件路径；
注册表四个 scheme 都是"唤起应用/开内容"深链，非设置页路由。故**不做超链接**，保留行尾路径文字兜底。

**⚠️ 窗口期**：注入端已发新键，用户真机把钉钉/Kimi/千问设成对应键之前暂唤不醒，设完对齐。
**⚠️ 钉钉待真机复验**：旧"合成键被过滤"结论是右 Alt 下测得，改走 Shift+Win 全局热键后能否注入触发未知；
能则定，不能则退回手动按/点麦克风，不空头承诺。未提交、未重建 exe、未发布。

## v0.4.27 · 2026-12-11（撞键给具体改键建议 + 千问错开 F9）

**起因**：用户看托盘撞键角标后指出——只说"撞键了"却没告诉用户改成什么样；
且提出"用频率最高的软件拿默认键、其余排后"。

**调研依据**（不拍脑袋）：
- 国内月活：钉钉 1.72 亿（协同办公第一）> 飞书 3335 万，但**钉钉合成键注入被钉钉侧过滤**（真机实锤），
  给了键也唤不醒；飞书注入可用 → **默认右 Alt 给飞书**。
- 千问官方（docs.qwenwork.cn + 多家媒体）：语音键右 Alt「支持自定义」，设置→语音→通用→快捷键可改 → **分配 F9**。
- Kimi：只查到「全局唤起快捷键」可自定义，**语音键本身能否改未坐实** → 不假承诺具体键，撞键时提示"改键或只勾一个"。

**改动**：
- `pair_detect.py`：千问 RULES key `right-alt→f9`、KEY_LABEL 加 F9、飞书加 `key_default`、
  钉钉/千问加 `key_user_action`；`key_conflicts()` 文案从空泛"改成不同键"升级为**指名道姓的具体建议**
  （默认键持有者、需改键者、独立引导行 `advice`）。
- 两份 voice-config 的千问 `voice_key` 同步 `right-alt→f9`（🔴 注入端必须与 RULES 对齐，否则用户改了也用不了）。
- `hotkey_forwarder.py` `_settings_items()` 渲染 `advice` 引导行（千问设 F9 / 钉钉手动按）。
- 测试：test_pair_detect 加 4 项（千问退出撞键组、默认键持有者、advice 仅 READY+启用等）、
  test_pair_tray 加 1 项（引导进菜单）；全量 175 项绿，check_scope PASS。
- WAKE-APPS 文档同步撞键规避策略、适配表、装机规则。

**⚠️ 窗口期**：注入端已发 F9，但用户真机把千问设成 F9 之前千问暂唤不醒；设完立即对齐。
未提交、未重建 exe、未发布（等用户真机验证）。

## v0.4.25 · 2026-12-11（企业微信移除名单 + 钉钉键位定位）

**起因**：用户真机复测——QQ✅、飞书✅、企微❌、钉钉❌，且关掉飞书排除抢键后企微/钉钉仍❌。

**审计发现**：
- 🔴 企微不全是"软件无语音键"，**有一半是我们的 bug**：转发器日志实锤
  `前台 '企业微信' → 全局键兜底 space`——v0.4.23 把兜底键从 Ctrl+Win 改成豆包 Space，
  企微走兜底被连带注错键（微信同样受影响）。叠加用户真机 5.0.16 手动 Ctrl+Win 无反应、
  工具栏无麦克风 → 该版本无可用语音键。**拍板：移除名单**（同 Kimi/DeepSeek 逻辑）。
- 钉钉：用户确认手动右 Alt 肯定可用（官方 AI 语音输入，全局拦截型），飞书同为右 Alt
  注入却能用 → 注入链路正常，卡在钉钉侧不响应合成键。按用户拍板：**保留软件官方支持的
  右 Alt**（与飞书同键），不改键、不模拟点图标；另做实验再定。

**改动**：名单 10→9。pair_detect.py 删企微 RULES/分类、ENGINES label 去"企微"、微信 hint 去企微；
两份 voice-config 的 apps 删企微、example 兜底 note 去企微；test_pair_tray 计数 10→9；WAKE-APPS/
CHANGELOG 同步。**保留微信 install_ex 的"企业微信"排除词**（卸载项仍在机上）。

## v0.4.24 · 2026-12-10（QQ 纳入名单：真机截图坐实内置 Win+Alt 语音键）

**起因**：用户问"没 QQ？"——早期按"官方不公布键位、网传 Alt+W 不可靠"排除，
但那是旧版"多功能辅助输入"。用户真机截图（QQ 9.9.38）输入框占位提示
「按住 Win + Alt，使用语音输入文字」+麦克风图标，键位坐实。

**改动**：名单 9→10（通信 4→5）。RULES 加 QQ（`key=win+alt`、`mode=hold`、
`min_ver=9.9.31`、install_ex 排除 QQ浏览器/游戏/音乐/拼音/TIM）；两份 voice-config
的 apps 加 QQ（exe_contains=`QQNT` 精确匹配，避免命中 QQBrowser.exe）；分类表/测试/
WAKE-APPS 文档同步。⚠️ Win+Alt 是否全局键待真机验证（提示在输入框内，可能需前台+聚焦）。

## v0.4.23 · 2026-12-10（豆包改内置空格语音 + 版本过低带目标版本号）

- 豆包 2.40+ 输入框内置「按住空格说话」→ 按版本门槛判可用，`key space/hold`，去 need_setup。
- 「版本过低」短标带目标版本（`版本过低·请升4.1.8+` / 2.40.0+ / 5.0.8+）。
- 三处同步：pair_detect.py(RULES+ENGINES) / 两份 voice-config / hotkey_forwarder 反推逻辑。

## v0.4.22 · 2026-12-10（🔴 产品定义修正：托盘从"检测运行"改"检测能否配合用"）

**起因**：用户真机反馈状态错乱——WorkBuddy 没开却"就绪"、Trae 开着却"未运行"。
审计发现根因不是某个 bug，而是**目标定错**：托盘本来就不该判"软件此刻开没开"。
用户看菜单时不会先去开软件；基于进程的状态（一会开一会关）天生跟真实对不上。

**修正**：托盘目标 = "软件能否配合 AI Passport Voice 用"（静态兼容性）。
判据全部改为注册表卸载项离线读取，与进程无关：
- 装没装 → 卸载项 DisplayName（`install_kw` 匹配，中文软件用中文名）
- 版本够不够 → 卸载项 DisplayVersion（微信 `3.9.12.51` < 4.1.8 → 版本过低）
- 语音键 → RULES 调研知识

**状态词**：删掉"未运行/就绪"，改 **可用 / 版本过低 / 需配置 / 未安装**。
每个软件一行、保留勾选。彻底去掉"未运行"——它在这个产品里没有意义。

**真机实测**：WorkBuddy/Trae/企微/钉钉/飞书/千问/Kimi=可用、微信=版本过低、
豆包=需配置，全部不改进程状态即可判出。全量单测绿。

**可迁移教训**：先确定"这个状态表达什么语义"再写检测代码。把"能否用"错做成"是否运行"，
再怎么修单个假阳性/假阴性都治标不治本——语义错了，整个检测方向就是错的。

## v0.4.21 · 2026-12-10（修"Kimi 没开却显示就绪"：排除 webbridge 后台服务）

**起因**：用户真机反馈——Kimi 桌面版根本没开，托盘检测却显示"就绪"。审计确认：
Kimi 规则 exe 名 `kimi` 做子串匹配时命中了常驻后台服务 `kimi-webbridge.exe`
（`C:\Users\Administrator\.kimi-webbridge\`），它与桌面版主程序 `Kimi.exe` 无关。
忽略列表有 appex/helper/plugin/webview 等，唯独漏了 webbridge。

**改动**：`_PROC_SUFFIX_IGNORE` 补 `webbridge`（一并覆盖所有桥接/后台服务类进程）；
加负向验证——只有 webbridge 时判"未运行"、主程序 Kimi.exe 在才判"就绪"。
真机实测：修复后 Kimi path 为空、state=absent/未运行。

**🔴 教训**：状态检测的"就绪"必须是**主程序真在运行**，不是任意同名子串进程。
后台服务/桥接进程常驻会制造"没开却显示就绪"的假阳性——与"日志正常≠功能正常"
同类：看得见的信号要做负向验证（没开时是否真的报没开），否则状态是假的。

## v0.4.20 · 2026-12-10（纠正 v0.4.19：Kimi 恢复 / DeepSeek 移除，两者互换）

**起因**：用户更新 Kimi 桌面版后发来两张真机截图——Kimi(K2.8) 输入框明确显示
「按住右 Alt 语音输入」+ 麦克风图标（**有语音键**）；deepseek harness 输入框只有发送、
无语音键。v0.4.19 "Kimi 无语音键"的结论是拿 12-09 旧调研覆盖了更新后的真机现状，误判。

**改动**：`voice-config.json` / `RULES` / `APP_CATEGORY` 中 Kimi 恢复为 `right-alt`/`hold`
专属键、DeepSeek 移除；名单仍 9 项（通信 4 + AI 5：WorkBuddy/Trae/豆包/千问/Kimi）。
no_voice 状态机分支保留、测试改用中立假名。文档/RELEASE_README/AGENTS 同步纠正。

**🔴 教训**：语音键有无必须以**真机当前截图**为准；软件会更新，旧调研只作线索、不作判决。
同一天里 Kimi 先"无键排除"再"有键恢复"，根因都是没在改动前重看用户已更新的界面。

## v0.4.19 · 2026-12-10（移除 Kimi：名单 10→9 项）⚠️ 已被 v0.4.20 纠正，勿照此结论执行

**起因**：Kimi 已装 3.1.10 但无内置语音键（只能点话筒），列在勾选名单里只会让人困惑
"为什么列着却用不了"。用户拍板排除。

**改动**：`voice-config.json` 的 apps 删 Kimi 项；`pair_detect.py` 的 `RULES` / `APP_CATEGORY`
删 Kimi；名单通信 4 + AI 5 = 9 项。Kimi 仍走全局键兜底（Win+H/豆包），只是不再单列。
DeepSeek 同为无语音键但未安装，本次未点名、保留。

## v0.4.8 · 2026-12-09（路线A·全局键兜底 + 托盘勾选白名单：从"只能控 2 个"到"全品类通用"）

**起因**：现有架构只给 WorkBuddy（`ctrl+d`）、Trae（`alt+v`）配了专属语音键，前台是
豆包/微信/Kimi 等未配置应用时，`press_agent_voice_key()` 会"确定性找回"把焦点强行切回
WorkBuddy——所以那些软件根本控制不了。调研确认：真正高频的说话场景是微信（PC 月活
1.6 亿，唯一"专门跟人说话"的 PC 应用），AI 编程工具在国内大多不可用（Claude Code /
Codex / 反重力 / Grok 官方不支持大陆），逐个配键 ROI 极低。

**核心改动**：
- **路线A·全局键兜底**：前台不属于任何已启用应用时，注入一个系统级语音键（默认
  `ctrl+win` = 微信 4.1.8+ 全局语音转文字），让软件自己录音转写——新增软件零适配。
  配置为 `voice_fallback: {enabled, key, mode}`，默认开、hold 型（抬手即停）。`enabled=false`
  则退回旧找回行为，向后兼容。A 机 `hotkey_forwarder.py` 与 B 机 `btrigger_daemon.py` 两端同构。
- **托盘勾选白名单**：托盘菜单动态列出应用，勾选=允许唤醒、不勾=禁用，多选；点击即时
  生效并写回 `voice-config.json`。默认全勾（保住"全品类通用"）。这解决了"只锁一个"的
  旧交互一次只能用一个的问题——用户挑惯用的几个都能用。
- **勾选栏默认含 5 项**：WorkBuddy / Trae（专属键），微信 / 企业微信 / 豆包（全局键）。
  `use_fallback` 标记的项走全局键；有 `voice_key` 的走专属键。
- **修了一个真 bug**：勾选禁用对"有专属键的 App"原本无效（绕过禁用检查走了正常注入分支）——
  单测发现后，把禁用判定统一提到 `_match_app` 之后。

**覆盖**：微信/企微/钉钉/飞书（全局键且默认认系统麦克风，音频链路现成）、豆包输入法/
Kimi/MiniMax/元宝（全局键出字）、记事本/任意输入框、编程工具输入框——全部零适配覆盖；
WorkBuddy/Trae 保留专属键与其 AI 整理能力。

**验证**：单测 95 项全绿（新增 `test_voice_fallback.py` 6 项 + `test_btrigger_fallback.py` 4 项），
py 编译通过，无写死路径/IP。

> 注：2026-12-01 记的"不升版本"决定针对的是**音频两条路线**（交付方法而非安装包）；
> 本次是新功能迭代，按用户拍板升 v0.4.8 发 Release，两者不矛盾。

## 不升版本 · 2026-12-01（B 机音频落地两条路线并存，交付的是方法而非版本）

**决定**：不发布 0.4.8。用户把交付物从"某个版本的安装包"改为"代码 + 方法"——
终端用户拿到仓库地址，让 WorkBuddy / TRAE 自己读、自己选路落地。路线一/路线二
是并存的两种做法，与版本号无关。

- **新增 `windows/bmachine-receiver/`（音频落地路线二）**：联调 B 机自研 VBAN 接收器
  源码正式并入仓库（自包含独立目录，不碰 A 机主程序与其环境）。核心三个 py
  （`vban_receiver.py`/`bmachine_daemon.py`/`check_chain.py`）逻辑原样并入，md5 与审计一致；
  `requirements.txt` 补了原包漏写的 `numpy`；`setup-receiver.cmd` 替代原联调机上写死
  `C:\Users\EDY\...` 的启动 bat，改为运行时动态生成路径，换机可用。
- **新增 `docs/AUDIO-ROUTES.zh-CN.md`**：给 AI 的两条路线决策文档——选路规则、
  两条路各自的落地与验收、四步自检结论怎么读、为什么两条路并存。
- **更新入口**：`AGENTS.md`（入口路由 + 架构表）、`AI-INSTALL.zh-CN.md` §3、
  `CROSS_MACHINE.zh-CN.md` §2、`README.md` 均指向新文档，让 AI 与用户发现两条路。
- 路线一（官方 VBAN Receptor，每次开机手工激活）仍是有效选项，未删除。

## v0.4.7 · 2026-11-30（定名规则：计算机名当显示 / 屏幕名当别名 / IP 当路由）

**起因**：v0.4.6 补上 beacon 的 `screen` 后做了一次命名审计，发现"谁是谁"在
代码里有三套说法（DeskFlow 屏幕名、Windows 计算机名、IP），没有任何一处写明
哪个是标准——这正是客服机那类"这台行、那台不行"的土壤。

**定名规则（从此唯一口径，写进代码注释与文档）**：

| 层 | 用什么 | 说明 |
|---|---|---|
| 显示 / 核对 | Windows 计算机名 | 人、AI、客服核对都用它，`hostname` 可查 |
| 别名 | DeskFlow 屏幕名 | A 机焦点日志里只可能是它，删不掉 |
| 身份判定 | 计算机名 + 屏幕名双匹配 | 当前身份就靠这两个名字都认，不依赖单一标识 |
| 路由 | IP（以包来源地址为准） | 唯一能真正发包的地址 |

**修复 1（真 bug）：本机判定只认计算机名**

`_route_target()` 原用 `focus_screen == socket.gethostname()` 判"焦点在本机"，
而焦点日志给的是**屏幕名**。两者不等时：鼠标切回本机会被报成"焦点机不在线"
（功能靠兜底侥幸正确，日志长期误报）；局域网里若有同名机，还会把按键投错电脑。
现在本机判定 = `{计算机名} ∪ {本机 DeskFlow 屏幕名}`（`Forwarder._local_name_set`），
路由与托盘状态共用同一真源。

**修复 2：读不到屏幕名（v0.4.6 在 DeskFlow 1.27 上可能白升级）**

旧读法只 glob `%APPDATA%\DeskFlow\*.ini` 与 Program Files，而 1.27 的主配置是
`%APPDATA%\Deskflow\Deskflow.conf`，屏幕名在 `[core] computerName`
（本机实测 = `WINatrongde`）。现收敛到 `windows/deskflow_name.py`（A/B 共用）：
`[core] computerName` > `server.conf` 的 links 首名 > client ini `screen-name`，
并补齐 `%LOCALAPPDATA%` 与 `*.conf`。读不到返回空串，由调用方回退计算机名——不猜。

**测试**：新增 `windows/tests/test_deskflow_name.py` 17 项（解析 / 优先级 / 环境隔离），
`test_route_name_match.py` 增 4 项（屏幕名=本机、同名防误投），全套 **85 项通过**。

## v0.4.6 · 2026-11-30（跨机路由「名字对不上」根因修复：屏幕名 ≠ 计算机名）

**事故**：客服机（B 机侧）把安装全部做完并验证通过，连抓三次包都证明
"A 机从未发出 0x21 触发报文"；联调那台 B 机却一直正常。用户质疑通用性——
"这台行、那台不行，到底为什么"。

**根因（铁证在 A 机 forwarder.log）**：

```
[beacon] 发现 B 机助手 WIN-20261110IRL @ 192.168.110.68     ← 客服机：Windows 计算机名
[deskflow] 焦点 → guestservis                              ← 客服机：DeskFlow 屏幕名
[route] 焦点机 guestservis 不在线(30s 内无 beacon), 兜底本机注入   ← 匹配失败 → 静默兜底
```

A 机用 **DeskFlow 屏幕名** 去匹配 beacon 里的 **Windows 计算机名**。
这两个名字**只有在 DeskFlow 默认配置下才相等**——联调那台恰好相等所以能跑，
客服机不相等（屏幕名 `guestservis` / 计算机名 `WIN-20261110IRL`）于是
**永远匹配不上**：焦点判定不成立 → 按键在本机注入 → **A 机一个字节都不发给别人**。
而且失败是**静默**的，只留一行"不在线，兜底本机注入"混在日志里。

- **beacon 新增 `screen` 字段**：B 机宣告自己的 **DeskFlow 屏幕名**
  （从 DeskFlow 客户端配置的 `screen-name` 读取，读不到就留空并写日志预警）。
- **A 端匹配同时认两个名字**：`screen` 优先、`host` 兜底（旧版 B 无 screen 字段仍可用）。
- **匹配失败不再静默**：日志打出「焦点屏幕名」+「所有在线机的名字与 IP」，
  并直接提示"DeskFlow 屏幕名 ≠ Windows 计算机名"这一根因。
- **B 端启动即报**：读不到屏幕名时明确写进 `btrigger.log`，避免用户在 A 机侧瞎猜。
- 新增回归测试 `windows/tests/test_route_name_match.py`（5 项：screen 命中 /
  旧版 B 兜底 / 不匹配兜底 / 本机不路由 / 大小写不敏感）；全套 60 项通过。

> 顺带记录客服机侧的另一条独立结论：B 机进程被周期性杀掉，与本 bug 无关——
> 那些进程是**工具会话**用 explorer 拉起的，会话结束就被清理；联调机是正常登录
> 启动的所以稳定。属于"进程生命周期"问题，不是"路由"问题。

## v0.4.5 · 2026-11-30（重启/换网自愈：寻址只认包来源地址 + 可达性探测 + 来源白名单自愈）

直接起因：B 机重启后托盘显示的 B 机 IP 与 `ipconfig` 对不上，顺带 A 端推流和按键一起失灵。
取证结论是**两个独立 bug 同时发生**，且都不会报错，所以极难察觉：

- B 机 WiFi 抢到默认路由，`get_local_ip()` 只取默认路由那个地址 → beacon 自报
  `192.168.31.154`，而 A 机在 `192.168.110.x` 上真实可达的是 `192.168.110.209`；
- A 端 `ip = info.get("ip") or addr[0]` **优先信任自报值** → 音频与按键全发往不可达地址；
- B 端 `learned` 来源白名单只在内存里且**永久锁死** → 即使 A 机 IP 变了也一直丢包。

- **A 端寻址改用「UDP 包来源地址」**（`addr[0]`），自报 `ip` 仅作诊断字段 `rep`。
  这也是 sd01 / entree-beacon / network_discovery 等动态发现实现的通行做法：
  谁能把包送到我这里，谁才是能收我回包的地址。自报值与来源不一致时日志告警（限频 5min）。
- **新增可达性探测（0x23/0x24）**：每 5s 对每个在线机发一次带 2B 随机数的探测，B 回显即
  判可达；15s 无应答判不可达并**停止推流与路由**（不再往幽灵地址灌音频），恢复后自动复流。
  旧版 B 不认识 0x23 → 永不回包 → `ok=None` → 行为与旧版完全一致（协议向后兼容）。
- **B 端 beacon 按网卡逐发**：为每块网卡建一个绑定该网卡地址的广播 socket，报文里的
  `ip` 恒等于该包源地址，另附 `ips` 全量列表；网卡/IP 变化 15s 内自动重建。多网卡机器
  从此不会"用 A 链路发包、报 B 链路地址"，旧版 A 也不会被误导。
- **B 端来源白名单可自愈**：抽出纯函数 `may_relearn()` —— 带令牌时令牌校验通过即改认新
  来源（令牌才是身份，IP 只是路由），无令牌时旧来源静默超过 `LEARN_TTL=120s` 后改认。
  显式 `--allow` 仍为锁死语义（但在日志里给出"请改 --allow 或留空"的明确提示）。
- **托盘显示真实寻址地址**：`B-PC(192.168.110.209 ✓)`，`✓/✗/?` 为探测结论，自报值不一致
  时追加 `自报 x.x.x.x`。用户第一次能一眼看出"到底在用哪个地址、通不通"。
- **A 端本机 IP 判定改为全集**（`_local_ips()`）：旧实现只取默认路由地址，多网卡时会把自己
  的另一个地址当成目标去推流。
- **新增回归测试** `windows/tests/test_cross_machine_addressing.py`（8 项，单机可跑）：
  自报 IP 不得参与寻址、探测判可达、无应答判不可达、B 端自报=源地址、白名单四种自愈分支。
  全套 50 项单元测试通过。
- 文档：`docs/CROSS_MACHINE.zh-CN.md` 新增 §5「重启 / 换 IP / 换网络之后」自愈范围表与
  四步排查顺序，beacon/探测协议说明更新。
- **文档体系整体校准（上传 GitHub 前）**：README 改双轨（普通用户下载 exe 三步 / 开发者跑源码）、
  补「一分钟自查」表；TROUBLESHOOTING 跨机章节从"手填 B 机 IP"改为"自动发现 + 不用填 IP"，
  DeskFlow 角色澄清为**只做焦点感知**（按键与音频都不经过它）；QUICKSTART 硬编码版本号改
  `vX.Y.Z` 占位；AGENTS.md 补 v0.4.x 架构条目与三条新坑、测试命令改为实际可用的 unittest 写法。
- **新增 `docs/ISSUES.zh-CN.md`**：问题与教训沉淀，每条统一「现象 → 根因 → 修复 → 防复发检查项」，
  已收录 8 条（重启换网双 bug 叠加、VBAN 僵尸流、开机自启 exit 2、按键抢焦点、
  冻结版日志落点、setup 只注册不自启、没回包≠不可达、中文经命令行被 cp936 污染）。
- **仓库卫生**：`PUBLIC_FILES.json` 落后于实际仓库，导致 `tools/check_scope.py` 这道
  fail-closed 门禁在自家仓库上一直是红的 → 新增 `tools/sync_public_files.py` 按 `git ls-files`
  重建清单，门禁现已 PASS；上一版应用的 9 个运维草稿脚本移出公开仓库（本地文件保留）。

## v0.4.4 · 2026-11-02（VBAN 僵尸流自愈 + B 机多 App 跟随焦点）

- **A 端 VBAN 发送端僵尸流根治**：真机对照实验（用户说话 20s、304 音频块、`pktmon` 抓到
  0 包）证明"进程活着、日志自称推流中、流早已死亡"。根因是 `sounddevice` 回调抛异常后
  **永久停摆且不通知主线程**。三重防御：回调内 `sendto` 包 try/except 只计数；ctypes 直调
  `WSAIoctl(SIO_UDP_CONNRESET=0x9800000C)` 免疫 UDP 10054；主循环每秒查 `stream.active`
  失活即重建流，每 60s 记 `hb` 心跳（frames/sendfail）。实测 `frames=180057 sendfail=0`。
- **B 端多 App 跟随焦点**：旧版只认 `--app-substr` 单 App 且未命中就强激活 WorkBuddy，
  光标在 TRAE 里按键会被整体拽走。新版与 A 端 `apps` 表同构：前台命中谁就注入谁的语音键
  （不动焦点），未命中才找回上次会话 App；停录永远回到开录那个 App；回车同样跟随并去抖。

## v0.4.3 · 2026-10-28（修复冻结 exe 开机自启崩溃 exit 2）

- `setup-bmachine.cmd` 调用 `--install-startup` 时把路径当位置参数传错，生成的启动 bat 指错
  目标，开机自启进程秒退（exit 2）。修正参数拼装后重新生成，B 机重启验证通过。
- 出厂 `voice-config.json` 随 btrigger 发布包一起打包，B 机解压即用。

## v0.4.2 · 2026-10-28（方案 a：语音跟随 DeskFlow 焦点，废弃手动配对）

- **语音跟随焦点**：A 端尾随 DeskFlow 日志的 `switch from X to Y` 实时维护 `focus_screen`，
  焦点在本机 → 本地注入（铁律），焦点在客户机 → 事件直通该机，焦点机不在线 → 兜底本机。
  托盘（配对面板/手动切换）整体下线，用户零操作。
- **B 端注入改 `keybd_event`（VK 方式）**：实测 WorkBuddy 录音键只认 VK，扫描码 `SendInput`
  不激活。
- **跨机自动发现**：B 端周期广播 beacon（`0x22` + host/ip/port 到 33335），A 端维护 30s TTL
  在线表，`vban` 推流自动跟随在线机上下线。
- 修：下键回车漏改焦点路由导致本机发送失效；托盘菜单代码插入位置误吞 `main()` 尾部导致
  进程静默秒退。

## v0.4.1 · 2026-10-28（B 端注入前找回 Agent 窗口）

- B 端注入前先找回并激活目标 Agent 窗口，避免"事件到了但打进了后台上一个窗口"。
- 跨机联调事件簿 §13.3 回执问题闭环。

## v0.4.0 · 2026-10-27（跨机按键 UDP 直通 + 自研 VBAN 发送端 + 托盘 v2）

这一轮把"两台电脑共用一台 Passport"的方案，从脆弱的 DeskFlow 跨屏转发换成稳定的 UDP 直通；并把 VBAN 推流从外部 exe 换成自研发送端，托盘升级到 v2：

- **跨机按键 UDP 直通（替代 DeskFlow）**：A 机转发器新增 `CrossTriggerSender`，按键事件直接 UDP 发往 B 机本地注入 `Ctrl+D`；B 机新增 `btrigger_daemon.py`（纯标准库：来源白名单 + 令牌校验 + 前台 WorkBuddy 校验 → SendInput）。彻底绕开 DeskFlow 光标脱节导致的"时灵时不灵"。配置 `cross_trigger.target` 留空 = 本机注入（单机零影响），填 B 机 IP 即切换；部署纪律写进代码注释（默认必须留空，只在 B 机助手部署好后才打开）。
- **自研 VBAN 发送端（替换有 bug 的 VBANServer.exe）**：转发器自带 VBAN 发送，不再依赖外部 `VBANServer.exe`；冻结（打包）版也能稳定推流（修复此前静默跳过推流的 bug）；新增 A/B 机对称监测脚本 `amon_forwarder.py` / `audio_monitor.py`。
- **系统托盘 v2**：图标回归产品 VI（黑底绿麦，内嵌 base64 兜底，不再依赖外部 ico 文件）；托盘 tooltip 实时刷新（设备在线 / VBAN / 已运行时长 / 模式）；右键菜单显示运行状态；发布包 ico 去重；修复打包版 VBAN 推流静默跳过。
- **可靠性 / 文档**：缺配置时回退出厂默认（开箱即用零配置）；补充"安全软件误杀"运维头号坑（火绒等周期强杀全局键盘钩子进程）与多机 DeskFlow 限制说明。

> 验证：A/B 机真机联调，B 机 `btrigger.log` 连续 20 对 start/stop 注入 `Ctrl+D` 零拦截零失败；VBAN 近 18h / 1189 万包 0 丢弃。

## v0.3.8 · 2026-10-16（系统托盘：双击即用、右下角看状态、无窗口常驻）

针对"日常使用 = 双击桌面图标就能用"的运营目标，把转发器从"黑窗口后台程序"升级为"托盘常驻服务"：

- **新增系统托盘**（`windows/tray_icon.py`，纯 ctypes / Shell_NotifyIconW，**零第三方依赖**）：右下角常驻小图标（passport-voice.ico），点开即见**运行状态**（设备在线/未连接 · 已运行时长），菜单 = 打开日志（forwarder.log）/ 退出。托盘不可用时自动降级为无托盘后台运行，不影响本体。
- **静默启动**：`start-agent-tray.cmd` 经 pythonw 无窗口启动；新增 `windows/create-desktop-shortcut.cmd` 一键生成桌面图标（直指 pythonw，双击零窗口闪现），"日常 = 双击桌面图标"开箱即成。pythonw 下 stdout/stderr 为 None 的问题已在 main() 入口兜底重定向。
- **VBAN 推流改为转发器自动管理**：`voice-config.json` 新增 `"vban": {"target": "B机IP", "port": 6980}`；启动时检测 `windows/vban/VBANServer/VBANServer.exe` 存在且未运行则自动拉起（CREATE_NO_WINDOW），target 留空或工具不存在自动跳过（纯单机零感知）。start-agent.cmd 里的手工 VBAN 启动段移除。修复：仅 CREATE_NO_WINDOW 时子进程继承启动者 stdout，启动者退出后句柄失效导致推流静默消失——补 stdin/stdout/stderr = DEVNULL 隔离（8 秒存活验证通过）。
- **新增命名互斥体单实例守卫**：修复"一秒内双击两次仍双开"（旧的端口检测存在竞态窗口，同秒启动时查表扑空）。
- **启动不再闪控制台窗口**：枚举本机 IP 的 `ipconfig`（udp_transport.py）与 VBAN 探测的 `tasklist` 均加 CREATE_NO_WINDOW——双击桌面图标后全程零画面变化（此前每次启动必闪一下黑窗）。
- **"退出"语义**：先停按键注入线程再退出，托盘图标同步移除；不再需要任务管理器找进程。
- 修复 ctypes 托盘两处 64 位陷阱：`Shell_NotifyIconW` 在 shell32 不在 user32；`DefWindowProcW` 必须显式声明 argtypes（wparam 为 64 位）。
- README 重写：新增"30 秒看懂""日常怎么用"，多机章节按作者真实两机场景重述（按键走 DeskFlow、声音走 VBAN、每台电脑装什么、两关验收法）。
- 全套 46 项单元测试通过。

## 0.3.0-agent.7 · 2026-10-16（适配 WorkBuddy 5.8.3 长按 Alt 手势）

实测发现 5.8.3 的语音手势从"点击切换"改成**长按 Alt**（按住说话、松开停录），单纯注入 Alt 点击无效。agent.6 的版本规则升级为 `alt:hold`：

- hold 型热键注入：**按下保持**（开录）/ **抬起释放**（停录），与"按住说话"节奏对齐；
- `finish()` 挂接长按键释放兜底（断链时不残留按住状态）；CDP 回退路径同步适配；
- 新增长按语义单元测试，全套 46 项通过。

## 0.3.0-agent.6 · 2026-10-16（版本感知热键：WorkBuddy 5.8.3 自动适配 Alt）

WorkBuddy 5.8.3 把「语音录音开关」默认热键从 Ctrl+D 改成单独 Alt（渲染层注册表 `{"id":"toggle-voice-recording","defaultWin":"Alt","voiceModifierOnly":true}`，实测注入 Alt 可正常开关录音），导致所有转发器用户升级即断链。本次让转发器**自动适配，用户零操作**：

- **版本感知解析**：注入前读前台 Agent 的 exe 文件版本（ctypes VerQueryValue，带缓存），命中内置规则表 `BUILTIN_VOICE_KEY_RULES` 则按版本选键 —— WorkBuddy ≥5.8.3 注 `alt`，旧版仍注 `ctrl+d`；其他应用（如 Trae `alt+v`）不受影响。
- **配置逃生舱**：应用内显式改过热键的用户，在 voice-config.json 对应条目加 `"voice_key_rules": []` 锁定 `voice_key`；也可用 `"voice_key_rules": [{"since":"x.y.z","key":"..."}]` 自定义版本规则。
- **两条注入路径都适配**：主路径（含焦点找回 —— 找回场景用目标 Agent 自己窗口的 exe 判版本，而非抢焦点者）与 CDP 键盘回退路径。
- 依据两机联调结论：兼容性由转发器做，不要求用户去改应用设置。
- 新增 17 项单元测试（版本解析/规则裁决/真机 WorkBuddy.exe 实测），全套 38 项通过。

## 0.3.0-agent.5 · 2026-10-16（DeskFlow 用户须知：按键跨机、音频不跨机）

依据两机 DeskFlow 场景的本机取证调研，在 README / QUICKSTART / TROUBLESHOOTING 补充"DeskFlow 用户须知"：

- **机制结论**：DeskFlow 只转发按键、不转发设备音频。光标在未装转发器的电脑上"能出字"，是两条链路拼出来的：① 按键链路真实跨机（DeskFlow 服务端 WH_KEYBOARD_LL 钩子无法区分真人按键与软件注入按键，一律捕获转发）；② 音频链路不跨机（设备语音 UDP 点对点只发给转发器所在电脑，光标所在电脑录音用的是它自己的默认麦克风，拾取房间声音转写）。
- **影响**：未装转发器的电脑识别质量明显打折，安静环境下容易被误判为"完全可用/未装也能用"。
- **文档补充**：机制说明 + 判别方法（静音该机本地麦克风再测 / 对比两台转写质量）。

## 0.3.0-agent.4 · 2026-10-16（回退多机自动切换，改推 DeskFlow 多机方案）

真机两台电脑实测后，回退 agent.3 的"多机自动切换"代码与文档（git revert `7524881`），并补充实测可行的多机方案：

- **回退原因（作者实测发现的设计缺陷）**：当两台电脑的光标**都停在各自的 AI 工具对话框里**时，两台都满足"前台是 AI 工具"，基于焦点/idle 的选举无法区分谁在真用（并列时按最小 IP 裁决，导致其中一台几乎永远抢不到设备）。要可靠裁决需引入全局键鼠输入钩子级别的信号——把简单问题复杂化，不值得。
- **结论**：代码回到 agent.2 状态（含同局域网冲突自检）；自动切换代码保留在 git 历史（`7524881`），日后若需要可复活为默认关闭的可选项。
- **改推实测方案**：多台电脑共用本功能时，用 [DeskFlow](https://github.com/deskflow-dev/deskflow)（Synergy 开源后继）把电脑用一套键鼠连成一体，转发器装在其中一台——打字跟随光标落到当前在用的那台电脑上，无设备冲突。这是作者的真实使用场景，README / QUICKSTART / TROUBLESHOOTING 已补充说明。
- 本机部署同步回退。

## 0.3.0-agent.2 · 2026-10-16（同局域网多机冲突自检）

针对"同一局域网两台电脑都用同一技术、冲突严重"的问题（情况二：一台设备被多台电脑共用）：

- 新增**冲突自检**（`udp_transport.py`）：转发器检测到同一局域网内有另一台电脑也在运行语音转发器、且本机未做单设备隔离（未配 `device_ip` / `pair_token`）时，在日志醒目标注"⚠ 另一台电脑也在运行"，并提示"同一台 AI Passport 同一时间只在一台运行"。限频 15s 不刷屏；已做单设备隔离的场景不误报。
- 优化连接超时提示：若长时间收不到设备，明确提示"可能被同一局域网内另一台电脑占用，请先在那台停止转发器"。
- README 新增"同局域网多台电脑（一台设备）"章节，讲清情况一/情况二的不同用法与唯一干净解（一台设备同一时间只跑一个转发器）。
- 文档下沉：同局域网冲突说明同步进 `docs/QUICKSTART.zh-CN.md`（第 7 节醒目提醒 + 9.3 轮换提醒）与 `docs/TROUBLESHOOTING.zh-CN.md`（现象表新增一行 + 第 6 节专章），让只看部署/排错文档的用户也能看到情况二用法。
- 新增 `windows/tests/test_udp_conflict.py`（4 项，覆盖提醒/限频/回环忽略/已隔离不提醒）。

说明：设备侧"每 ~1s 在电脑间乱跳"是 FoloToy 官方「随身语音」预编译固件的行为，本仓库不含可刷写固件，故未改动设备逻辑；冲突处理全部在电脑端做可见化与约束。设备端逻辑仍与上游 0.2.0 一致。

## 0.3.0-agent.1 · 2026-10-15（基于上游 0.2.0-app.1 的二创首个版本）

新增"通用 Agent 模式"——语音快捷键不再只认输入法，可驱动任何配置了语音快捷键的 AI 应用：

- 新增 `apps` 多应用配置（`voice_key` / `title_contains` / `exe_contains` / `cdp_port` / `stop_on_release`），按前台应用自动注入对应快捷键；默认内置 WorkBuddy（Ctrl+D）与 Trae CN（Alt+V）。
- 新增**焦点观察器**（每 0.7s 记录用户最近所在的 Agent 窗口）与**确定性窗口找回**（锚定最近窗口 → 按屏幕面积选主窗避开悬浮球小窗 → 切前台核验 → UIA 恢复输入框焦点）。焦点被任何程序抢走时按键依然命中目标应用。
- 新增 Trae CDP 直连通道（可选加速）：点麦克风/完成键不依赖焦点；页面选择严格校验 `vscode-file://vscode-app`/workbench，防止误连占用同一调试端口的其他 Chromium 程序（如 PyQt 应用写死 9222）。
- 修复：键盘回退路径在"窗口切回但输入框失焦"场景下快捷键被忽略的问题（先 UIA 恢复焦点再注入）。
- 修复：`switch_to_window` 即时核验竞态导致的误报（等待+重试）。
- 修复：`GetWindowThreadProcessId` 误用 kernel32（应为 user32）导致的回调崩溃。
- DOWN 发送键同等确定性：前台非 Agent 时先找回再回车，避免回车打进无关窗口。
- 补齐依赖清单：pywinauto、websockets（上游 requirements 仅有 sounddevice）。
- 新增 AGENTS.md（AI 助手部署手册）、README 重写（双模式说明 + 接入新应用指南）。

适配验证：Windows 11 x64 + WorkBuddy + Trae CN 真机闭环（含"焦点被开发中程序抢占"的压力场景）。设备端逻辑与上游 0.2.0 完全一致，未改动。

## 0.2.0-app.1 · 2026-10-06（上游 manchunx7-bit/folo-ai-passport-voice）

- 将随身语音拆分为独立项目，仅公开本功能设备业务代码、Windows 配套程序、测试和教程。
- Windows 应用包不再携带整机固件、其他应用源码或旧整机历史；固件获取入口改为官网玩法页。
- 保留已验证的按住录音、松开释放、下键 Enter、残留状态对账和重复回车保护，不为本次拆分改变设备逻辑。
- 明确普通使用与开发者移植的区别，新增宿主接口说明及应用范围检查。

本版本是应用项目发布，不是新的整机固件。适配验证基于已测试的集成固件 0.2.0-rc.6；具体边界见 docs/VALIDATION.md。
