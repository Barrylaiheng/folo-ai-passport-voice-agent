# AI Passport 随身语音 · Agent 模式（folo-ai-passport-voice-agent）

## 这是一个什么项目

作者平时在电脑上用 **WorkBuddy / Trae** 这类 AI 工具做 vibe coding 和日常知识工作，跟 AI 对话打字是最高频的动作。手里有枚 FoloToy AI Passport（巴掌大的语音小钥匙），自然就想到：**按住它说话，话直接变成聊天框里的文字**——不用打字，也不用凑在电脑麦克风前。

上游项目 [manchunx7-bit/folo-ai-passport-voice](https://github.com/manchunx7-bit/folo-ai-passport-voice)（v0.2.0，MIT）已经把 AI Passport 接入了微信输入法。本仓库在其基础上二次开发：**把 AI Passport 接入 WorkBuddy 和 Trae**——按住设备上键说话，松开自动停止，文字进入 AI 应用的聊天输入框，短按下键回车发送。

> **本仓库是 [manchunx7-bit/folo-ai-passport-voice](https://github.com/manchunx7-bit/folo-ai-passport-voice)（v0.2.0，MIT）的二创版本，衷心感谢上游作者与 FoloToy 社区。** 完整血缘声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
>
> **本仓库只覆盖随身语音功能，不含整机源码或可刷写固件。** 设备固件请从 [FoloToy 口袋百宝箱玩法页面](https://ai-passport.folotoy.cn/plays/438/) 获取，不要把本仓库 Source code ZIP 当固件。

## 面向谁

- 和作者一样，用 **WorkBuddy 或 Trae（CN）** 做 AI 编码 / 对话工作，想给 AI 应用加一枚无线语音键的人；
- 前置条件与上游一致：已拥有 FoloToy AI Passport（ESP32-C3 / 8MB / ES8311），并且已在设备上烧好[口袋百宝箱玩法页](https://ai-passport.folotoy.cn/plays/438/)的「随身语音」固件——这一步是使用本项目的前提，先做它，再回来配电脑端。

## 30 秒看懂

- **推荐**：下载 [Releases](https://github.com/Barrylaiheng/folo-ai-passport-voice-agent/releases)
  里的 `AI-Passport-Voice-v*.zip` → 解压 → **把里面的东西和一段提示词交给你的 AI 助手**
  （WorkBuddy / Claude Code / Codex / Cursor 都行）→ 它帮你把 VB-CABLE、虚拟麦克风、
  防火墙、自启、配置全搞定 → 之后每天就是**双击托盘图标**（无窗口）→ 按住设备上键说话。
  提示词现成的，见 [「让 AI 帮你装」](#让-ai-帮你装推荐路线)。
- **会折腾也可以自己装**：解压 → 装 VB-CABLE → 双击 exe → 装设备端固件。
  详见 [快速开始](#快速开始)。
- **两台电脑共用一枚设备**：人坐在哪台机前，语音就落到哪台机 —— 全自动、零配置，
  见 [两台电脑联动](#两台电脑联动可选语音跟随-deskflow-焦点全自动)。

## 两种工作模式

| 模式 | 适用对象 | 原理 |
| --- | --- | --- |
| **输入法模式**（上游原版） | 微信输入法等系统输入法 | 注入输入法的语音快捷键（如右 Shift），由输入法录音转写 |
| **Agent 模式**（本项目新增 ⭐） | WorkBuddy、Trae（CN）等任何"有语音快捷键的 AI 应用" | 按前台/最近使用的应用自动注入它自己的语音快捷键，由应用自带的语音能力录音转写 |

Agent 模式的核心能力（这也是本项目的架构卖点）：

- **热键版本自适应，用户零操作**：WorkBuddy 5.8.3 把「语音录音开关」默认热键从 Ctrl+D 改成了单独 Alt（手势也变成**长按 Alt**：按下开录、松开停录）。转发器会读目标应用的 exe 版本自动选对键和按键方式——旧版注 Ctrl+D 点按、5.8.3+ 注 Alt 长按。**应用升级不用你改任何东西**；在应用里手动改过热键的，可在配置里锁定（见下文）。
- **任何场景按键即录音**：内置焦点观察器持续记住"你最近在用的 AI 应用"。哪怕焦点被你正在开发的程序、终端、浏览器抢走，按设备键也会确定性切回目标应用并恢复输入框焦点——不要求你"干净地"使用电脑。
- **不依赖特殊启动方式**：CDP 直连（Trae 调试端口）只是可选加速通道；没有它，键盘注入路径同样工作。
- **配置驱动接入新应用**：改一份 `windows/voice-config.json` 就能让新的 AI 应用获得语音键支持（见下文"接入新应用"）。

## 环境要求

- Windows 10/11 x64；**装 exe 的用户不需要 Python**（源码运行才需要：Python 3.10+，推荐 3.11+）
- FoloToy AI Passport（ESP32-C3 / 8MB / ES8311），已刷入官网玩法页的"随身语音"固件
- [VB-CABLE 虚拟声卡](https://vb-audio.com/Cable/)（设备声音 → 电脑的桥梁）
- 电脑与设备在同一 2.4 GHz 局域网（USB 线只用于充电/刷机，不传语音）

## 快速开始

### 路线 A · 让 AI 帮你装（推荐 · 最省事）

把下面三样东西交给你的 AI 助手，它会把整套装完并逐项验收：

1. **这个仓库的 zip**（[Releases](https://github.com/Barrylaiheng/folo-ai-passport-voice-agent/releases)
   的 `AI-Passport-Voice-v*.zip`），解压到一个固定目录（例如 `D:\AI-Passport\`）；
2. 仓库里的 **[给AI的装机清单.md](docs/AI-INSTALL.zh-CN.md)**（随 zip 一起解压出来，也可在 GitHub 上直接看）；
3. 下面这段提示词（可直接复制给 AI）：

   ```text
   我要用 AI Passport 随身语音功能，电脑端已经下载好了：
   <把 AI-Passport-Voice-vX.Y.Z.zip 的解压目录路径填这里>
   请先读 <解压目录>/给AI的装机清单.md，然后照着它一步步帮我装：
   ① 能自动做的你直接做（VB-CABLE 下载与安装、默认麦克风切换、防火墙放行、
      登录自启、voice-config 配置、诊断与自检）；
   ② 需要我物理操作的（装驱动时点"下一步"、装完重启电脑、设备端固件烧录、
      最终出字验收），请停下来明确告诉我"该做什么、怎么确认做成了"，
      不要替我假设已经完成；
   ③ 每做完一项就用清单里给的方式验证一次，并如实报告结果；
   ④ 不要把这段语音上传到任何云端，不要引入录音留存。
   装完告诉我：托盘图标是否出现、设备是否上线、按住上键能否出字。
   ```

> AI 装完后的日常 = 双击托盘图标（无窗口，右下角常驻）→ 按住设备上键说话 → 松开出字 → 下键发送。
> 装的过程中**只有三步必须你亲手做**：装驱动时点"下一步"、装完重启一次、设备端固件烧录。

### 路线 B · 自己装（约 10 分钟）

```text
1. 安装 VB-CABLE（vb-audio.com/Cable，装完重启一次电脑）
2. 解压 AI-Passport-Voice-vX.Y.Z.zip 到固定目录
3. 双击 AI-Passport-Voice-vX.Y.Z.exe      ← 无窗口，右下角出现托盘图标即成功
4. Windows 防火墙询问是否放行 UDP 33333 → 选"允许访问"（专用网络）
5. 设备端：烧「随身语音」固件 → 设备打开「AI语音」→ 点进 WorkBuddy/Trae 聊天框
   → 按住上键说话 → 松开出字 → 下键发送
```

发布 zip 里的 `btrigger/` 子目录是给**另一台电脑**用的，见「两台电脑联动」。

### 路线 C · 开发者（跑源码）

```text
1. 双击 windows/install.cmd                 ← 自动装好运行环境
2. 双击 windows/start-agent-tray.cmd        ← 启动（无任何窗口，右下角出现托盘小图标）
3. 双击 windows/create-desktop-shortcut.cmd ← 生成桌面图标（只需一次）
```

首次验收建议先在记事本或 WorkBuddy 里试，不要在重要聊天窗口直接测试。

## 日常怎么用（装好之后每天的事）

**双击桌面「AI Passport 语音」图标**，就这一下：

- 不弹任何窗口，程序直接常驻右下角**托盘**——点开小图标能看到运行状态（设备在线/未连接、已运行时长）；
- 光标点进 AI 应用聊天框 → **按住设备上键说话 → 松开**，文字自动进输入框；核对后按设备下键发送；
- 不用了：托盘菜单 → **退出**；想看后台日志：托盘菜单 → **打开日志**。

> 带控制台的调试版是 `windows/start-agent.cmd`——报错能直接看到窗口里，日常不需要它。

## 配置：windows/voice-config.json

首次使用复制 `voice-config.example.json` 为 `voice-config.json` 再改。默认已内置 WorkBuddy 与 Trae CN 的 Agent 配置：

```jsonc
{
  "udp_port": 33333,                      // 设备 UDP 端口，与固件一致
  "output_substr": "CABLE Input",         // 设备音频写入的回放设备
  "trigger_mode": "mic",                  // mic=Agent/输入法快捷键模式
  "apps": [                               // Agent 模式的应用清单，按需增删
    {"title_contains": "WorkBuddy", "exe_contains": "WorkBuddy",
     "voice_key": "ctrl+d", "stop_on_release": true},
    {"title_contains": "Trae", "exe_contains": "Trae CN",
     "voice_key": "alt+v", "stop_on_release": true, "cdp_port": 9222}
  ]
}
```

> WorkBuddy 5.8.3+ 不用改：转发器按 exe 版本自动注 Alt 长按。如果你**在应用里手动改过**语音热键，给该应用加 `"voice_key_rules": []` 锁定 `voice_key`，或用 `"voice_key_rules": [{"since":"x.y.z","key":"..."}]` 自定义版本规则。
>
> 另有可选字段 `"vban": {"target": "局域网内另一台电脑的IP", "port": 6980}`：把 Passport 声音用 VBAN 协议推给局域网内另一台电脑。转发器**自带 VBAN 发送端，无需外部 exe**；`target` 留空或工具不可用会自动跳过，单机使用零影响。

### 接入新的 AI 应用（比如 Cursor）

1. 在目标应用里找到它"开始/停止语音输入"的快捷键
2. 在 `apps` 里加一条：`{"title_contains": "应用窗口标题关键词", "exe_contains": "进程名关键词", "voice_key": "它的快捷键"}`
3. 重启转发器即可。应用识别优先匹配前台窗口标题或进程名（不区分大小写）。

## 两台电脑联动（可选）：语音跟随 DeskFlow 焦点（v0.4.2 起全自动 · v0.4.5 起会自愈）

如果你和作者一样有**多台电脑共用一台 Passport**：人坐在哪台电脑前，设备语音就落到哪台机。

- **全自动，零配置**：A 机尾随 DeskFlow 日志实时感知焦点在哪台机——焦点在本机就本机注入；
  焦点在客户机就把触发直通那台机（各机跑 `btrigger/` 里的助手，开机自启 + 自动广播在线状态）。
  焦点机不在线自动兜底本机，永不哑按；音频自动向所有在线机推流，下线自动停。
- **B 机一次性部署**：解压发布 zip → `btrigger/` 里右键 `setup-bmachine.cmd` 管理员运行
  （放行防火墙 UDP 33334 + 注册登录自启 + **立即启动助手**），系统麦克风选 CABLE Output 即完成。
- **不用填任何 IP**：A 机靠广播自动发现 B 机，且**只用 UDP 包的来源地址寻址**
  （B 机多网卡、报出来的地址可能是另一条根本不通的链路 —— 包来源地址才作数）。
- **重启/换 IP 不用管**：B 机重启、DHCP 换地址、甚至从有线切到 WiFi，A 端 30 秒内自动认新地址；
  A 机换 IP 后 B 端的按键白名单也会自愈（见 [跨机使用指南 §5](docs/CROSS_MACHINE.zh-CN.md)）。
- 托盘「在线机」一行就是现场状态：`主机名(192.168.x.x ✓)`；
  `✓` 通 / `✗` 曾经通过现在不通（已暂停推流）/ `?` 对端是旧版或探测被单向拦（**不是故障**，照常推流）。
- 注入用 `keybd_event`（VK 方式）：实测 WorkBuddy 录音键只认 VK 注入；注入前还会自动找回激活 Agent 窗口。

详细原理与排错见 [docs/CROSS_MACHINE.zh-CN.md](docs/CROSS_MACHINE.zh-CN.md)。

## 按键说明（设备端）

- **按住上键**：开始语音（应用开始录音）
- **松开上键**：结束录音（`stop_on_release` 应用自动停录转写）
- **短按下键**：发送 Enter（对聊天应用=发送消息）
- **长按确定**：退出设备「AI语音」应用

## 让本地 AI 帮你部署

这个项目就是作者用 **WorkBuddy** 部署和开发的，装机这件事完全可以交给本地 AI 做。
有两种给法，**选一种就行**：

### 给法 1 · 给他 zip（推荐，普通用户）

下载 `AI-Passport-Voice-v*.zip` 解压后，目录里有一份 **`给AI的装机清单.md`**（随包附带），
把它和下面这段话一起发给 AI（WorkBuddy / Claude Code / Codex / Cursor 都行）：

> 先读 `<解压目录>/给AI的装机清单.md`，照着它一步步帮我装 AI Passport 随身语音电脑端。
> 能自动做的你直接做；需要我动手的（装驱动点下一步、装完重启、设备端烧录、按住上键说话验收）
> 请停下来明确告诉我怎么做、怎么确认，不要替我假设已经完成。每做完一项用清单给的方式验一次并如实汇报。

清单里已经写好了：装 VB-CABLE、校验声卡、切默认麦克风、启动程序、放行防火墙、注册开机自启、
设备端固件引导、验收表、以及**完工汇报模板**。

### 给法 2 · 给他仓库（要改源码/接新应用时）

克隆本仓库后，在仓库目录里对 AI 说 —— 根目录的 [AGENTS.md](AGENTS.md) 是写给 AI 的部署手册，
主流 AI 编码工具会自动读取并按步骤执行：

> 先阅读 README.md 和 AGENTS.md。只帮我配置随身语音电脑端，不要重建或公开整机源码。依次执行：① 运行 windows\install.cmd 装依赖并核对 VB-CABLE 两端、UDP 33333 和快捷键；② 复制 voice-config.example.json 为 voice-config.json，按我要接入的 AI 应用改 apps 列表；③ 跑 diagnose.cmd 自检；④ 最后让我在记事本亲自说话，确认松手结束、文字出现、下键换行。未实际验证的环节明确说明，不要自动把环境声音发到云端。

### 适用范围（如实说明）

- 本项目为作者的真实场景而做：**面向并实际验证过的应用是 WorkBuddy 与 Trae（CN）**；
- 其他 AI 应用（Cursor 等）可通过 `apps` 配置接入（机制上支持），但作者未实测，不承诺兼容；
- 本项目**不提供**语音识别账号或 ASR 服务——转写完全依赖目标 AI 应用自带的语音输入能力，因此也不承诺其所有版本兼容；
- Windows 程序要求 VB-CABLE 虚拟声卡；设备端为功能模块源码，不是单独可刷写的 ESP-IDF 工程（见适配说明）；
- 个人配置、录音与输入法账号不要提交到 GitHub。

## 与上游版本的差异

详见 [CHANGELOG.md](CHANGELOG.md)。要点：

- 新增通用 Agent 模式（`apps` 配置、多应用自动切换、焦点观察器、确定性窗口找回、UIA 输入框焦点恢复）
- 新增 Trae CDP 直连通道（可选，严格页面校验防止误连其他 Chromium 程序）
- 语音热键**版本自适应**：WorkBuddy 5.8.3+ 自动改注单独 Alt，并适配其"长按说话、松开停录"手势（旧版仍为 Ctrl+D 点按）
- 新增**系统托盘**（已升级到 v2）：日常双击启动后常驻右下角，图标回到产品 VI，tooltip 实时状态、右键看运行状态，菜单可打开日志、干净退出（纯 ctypes，零额外依赖）
- 新增**跨机按键 UDP 直通**（v0.4.0，替代 DeskFlow 跨屏转发）：按键直发另一台电脑本地注入，`btrigger_daemon.py` 做来源 / 令牌 / 前台校验
- 新增**自研 VBAN 发送端**（v0.4.0）：不再依赖外部 VBANServer.exe，打包版也能稳定推流
- **跨机全自动跟随 DeskFlow 焦点**（v0.4.2）：A 机尾随 DeskFlow 日志感知焦点，自动直通对应机器；B 机一键部署（防火墙 + 自启 + 立即启动）
- **B 机多 App 跟随焦点**（v0.4.4）：前台命中谁就注入谁的语音键（不再把光标强拽到 WorkBuddy）；停录永远回到开录那个 App
- **VBAN 僵尸流自愈**（v0.4.4）：回调异常不再杀死音频流；`stream.active` 失活自动重建；心跳可查
- **重启/换网自愈**（v0.4.5）：寻址只认 UDP 包来源地址（多网卡不再推错地址）+ 可达性探测（`✓/✗/?`）+ 来源白名单 TTL 自愈 + `setup` 装完立即启动
- 修复键盘回退路径在"窗口切回但输入框失焦"场景下快捷键被忽略的问题
- 补齐 Python 依赖清单（pywinauto / websockets）

## 一分钟自查（出问题时按这个顺序看）

| 现象 | 先看这里 |
| --- | --- |
| 按住上键没反应 | ① 托盘「打开日志」看有没有 `[link] 就绪`；② 记事本里试实体键盘的同一快捷键；③ 见 [故障排查](docs/TROUBLESHOOTING.zh-CN.md) |
| 托盘显示的 B 机 IP 对不上 | v0.4.5 起托盘显示的是**实际寻址地址**；括号后若有 `自报 x.x.x.x` 那是 B 机自己报的（多网卡时不可信），以括号里的为准。见 [跨机指南 §5](docs/CROSS_MACHINE.zh-CN.md) |
| 跨机按键/声音都没反应 | B 机 `btrigger.log` 里应出现 `[beacon] 广播网卡: ...`；没有就是助手没跑 —— 重跑 `setup-bmachine.cmd`（管理员） |
| 程序几十秒~两分钟自己没了 | 安全软件误杀（全局键盘钩子 + SendInput），见下方「安全软件误杀」 |
| 以前修过的问题又犯了 | 翻 [问题与教训沉淀](docs/ISSUES.zh-CN.md)，每条都写了"根因"和"防复发检查项" |

## 排错

先跑 `windows/diagnose.cmd`。常见问题（按住上键没反应、识别不到应用、快捷键被抢焦点等）见 [docs/TROUBLESHOOTING.zh-CN.md](docs/TROUBLESHOOTING.zh-CN.md)；
踩过的坑与根因见 [docs/ISSUES.zh-CN.md](docs/ISSUES.zh-CN.md)。

> 小提示：转发器启动后没有可见窗口（托盘在右下角）；日常看日志走托盘菜单"打开日志"。

## ⚠️ 安全软件误杀（运维必读 · 反复闪退的头号原因）

随身语音转发器为了能在任意窗口注入语音快捷键，会安装**全局键盘钩子**并用 **SendInput** 模拟按键。这种"监控键盘 + 模拟输入"的行为特征，**常被安全软件（实测火绒最激进，360 / 电脑管家等主动防御同理）判定为键盘记录器或恶意注入，进而周期性强杀进程**。

典型表现：**程序启动几十秒到两分钟就被关掉、托盘图标消失、看不到任何报错窗口**——这不是程序崩了，是被外部 `TerminateProcess` 强杀（退出码 `0xFFFFFFFF`）。

- **最快止血**：把本程序用到的 **python 解释器**（注意 venv 的 `Scripts\pythonw.exe` 只是重定向桩，要加白它实际指向的真实解释器）以及项目 `windows/` 目录，加入安全软件的**信任区 / 排除项**，使其跳过行为监控。
- **彻底解决**：对打包后的 exe 做**代码签名**（个人/开源可申请 SignPath 等免费 OV 签名），从根源消除"行为特征误判"。白名单按文件路径生效，升级 python 或移动目录都会让白名单失效。
- 详细排查步骤与多机场景限制见 [常见故障排查](docs/TROUBLESHOOTING.zh-CN.md)。

## 文档

| 文档 | 讲什么 |
| --- | --- |
| [详细使用教程](docs/QUICKSTART.zh-CN.md) | **输入法模式**（上游原版流程：微信输入法 + EXE 应用包），含固件烧录、设备配网、VB-CABLE 详解——只想用输入法模式的看它 |
| [跨机使用指南](docs/CROSS_MACHINE.zh-CN.md) | 两台电脑共用一枚设备：跟随焦点自动直通、**重启/换网自愈范围表**、排错四步 |
| [常见故障排查](docs/TROUBLESHOOTING.zh-CN.md) | 快捷键 / 端口 / 设备发现 / 网络问题 / 多机场景，两种模式通用 |
| [问题与教训沉淀](docs/ISSUES.zh-CN.md) | **已经踩过并修好的坑**：现象 → 根因 → 修复 → 防复发检查项 |
| [v0.4.5 现状与升级指引](docs/STATUS-v0.4.5-zh-CN.md) | 当前版本现状、B 机升级步骤、验收检查点 |
| [开发与源码运行](docs/DEVELOPMENT.zh-CN.md) | 不用 EXE、直接跑 Python 源码 |
| [固件附录](docs/FIRMWARE.zh-CN.md) | 本地烧录、备份与恢复 |
| [适配说明](docs/PORTING.zh-CN.md) | 设备端功能模块与宿主接口适配 |
| [验证记录及限制](docs/VALIDATION.md) | 上游已验证环境与未覆盖范围 |
| [第三方来源](THIRD_PARTY_NOTICES.md) | 完整血缘与版权声明 |

## 参与贡献

欢迎 Issue / PR。接入新应用的配置样本、真机验证结果都特别欢迎（请标注你的验证环境）。提交前跑 `windows/tests/` 下的测试，并遵守 MIT 协议。

## 支持

如果这个项目对您有帮助，请给个 ⭐ 或请我喝杯咖啡吧~

<img src="image/reward.png" width="200">

## 反馈

QQ：3564096269

## 许可证

MIT。本项目为社区作品，不代表 FoloToy、腾讯或 VB-Audio 官方。个人配置、录音与账号资料不要提交到 GitHub。
