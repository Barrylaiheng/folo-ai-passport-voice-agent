# AGENTS.md — AI 部署与开发手册

> 本文件写给 AI 编码助手（Codex / Claude Code / Cursor / WorkBuddy 等）。人类用户请看 [README.md](README.md) 与 [docs/QUICKSTART.zh-CN.md](docs/QUICKSTART.zh-CN.md)。
> 你的任务通常是：帮助用户在本机部署并验收"AI Passport 随身语音 Agent 模式"。请严格按下面的步骤执行，每步都要验证后再进入下一步，未验证的环节要如实告知用户。

## 入口路由（先读这段，再动手）

用户给你的通常是**这个仓库的地址**：

```text
https://github.com/Barrylaiheng/folo-ai-passport-voice-agent
```

拿到地址后**先判断用户属于哪种情况**，再进对应路线 —— 不要一上来就 `pip install`：

| 用户说 | 路线 | 你读这份文档 | 需要 Python |
| --- | --- | --- | --- |
| "我只想用，别折腾" / 手里已有 zip | **zip 路线** | **[docs/AI-INSTALL.zh-CN.md](docs/AI-INSTALL.zh-CN.md)** | 否 |
| "我要改键位 / 接新应用 / 看源码" | **源码路线** | 本文件 + [docs/QUICKSTART.zh-CN.md](docs/QUICKSTART.zh-CN.md) | 是（3.10+） |
| "另一台电脑也想跟着用"（B 机） | **B 机路线** | [docs/AI-INSTALL.zh-CN.md](docs/AI-INSTALL.zh-CN.md) §3 | 看下方音频路线 |

> 🔴 **B 机的音频落地有两条路线，二选一，别同时开**：官方 VBAN Receptor（手工激活）
> 与仓库自带的自研接收器（`windows/bmachine-receiver/`，一次装长期自启）。
> 怎么选、怎么落地、怎么验收，一律先读 **[docs/AUDIO-ROUTES.zh-CN.md](docs/AUDIO-ROUTES.zh-CN.md)**。

> 🔴 **"按哪个键、唤醒哪个软件"（v0.4.8 起）** 读 **[docs/WAKE-APPS.zh-CN.md](docs/WAKE-APPS.zh-CN.md)**：
> WorkBuddy/Trae 走专属键；其它软件（微信/企微/豆包/Kimi…）走系统全局键兜底（默认 `ctrl+win`），
> 托盘勾选栏控制允许唤醒哪些。这与音频落地是两件事，别混。用户说"某软件控制不了/被误唤醒/想换键"先看它。

### zip 路线的取包方式：跑仓库里的脚本，别自己拼链接

用户给的是**仓库地址**，你 clone 下来之后，**不要自己猜版本号去拼
`releases/download/vX.Y.Z/...`**（猜错就下到旧版或 404）。仓库里备好了取包脚本：

```powershell
# 取"最新 release"的包并解压（自动认版本、自动解压、自动打印程序与清单路径）
powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target voice    -Dir D:\AI-Passport
powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target btrigger -Dir D:\AI-Passport
powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target all      -Dir D:\AI-Passport
```

- `-Target voice` = 主程序，`-Target btrigger` = B 机助手，`-Target all` = 两个都要；
- 脚本零依赖（Windows PowerShell 5.1 自带），需要能访问 `api.github.com` 与
  `objects.githubusercontent.com`（GitHub 资产 CDN）；
- 匿名调用 GitHub API 限 60 次/小时/IP，被限流时设 `GITHUB_TOKEN` 环境变量再跑；
- 跑完它会打印「程序路径」和「装机清单路径」——**下一步就是读那份清单**。

脚本跑不了时（网络受限等），兜底是手动打开 Releases 页下载：
<https://github.com/Barrylaiheng/folo-ai-passport-voice-agent/releases>

### 三条铁律（zip 路线与源码路线通用）

1. **不假装完成**：需要用户物理操作（装驱动点"下一步"、装完重启、烧录固件、按住设备键说话验收）
   的步骤，停下来明确告诉他「做什么、怎么确认做成了」，并等他的反馈再继续。
2. **不碰云端**：本项目语音**不过云端**，转写由目标 AI 应用自己做。不要装录音软件、不要上传录音、
   不要引入云端 ASR。
3. **不擅自改配置**：改 `voice-config.json` 前先备份；只改用户明确要接的应用。

### 无论哪条路都绕不开的两个前提

- **VB-CABLE 虚拟声卡**：闭源第三方软件，**不得捆绑分发**，只能引导用户从 <https://vb-audio.com/Cable/>
  下载安装（装完**必须重启**电脑）。详见 [docs/AI-INSTALL.zh-CN.md](docs/AI-INSTALL.zh-CN.md) §2。
- **设备端「随身语音」固件**：由 FoloToy 官方提供，本仓库不含可刷写固件
  （见 [docs/FIRMWARE.zh-CN.md](docs/FIRMWARE.zh-CN.md)），只能给官方链接让用户自己烧。

## 项目一句话

FoloToy AI Passport 硬件按键 → WiFi UDP → 本机转发器 → 向目标 AI 应用（WorkBuddy / Trae / 其他）注入它自己的语音快捷键 → 应用自带的语音能力录音并转写进聊天输入框。本机不做 ASR，无云端依赖。

## 架构（windows/ 目录）

| 文件 | 职责 |
| --- | --- |
| `hotkey_forwarder.py` | 主程序：UDP 事件循环、音频桥（VB-Cable）、按键策略（Agent 模式/输入法模式）、焦点观察器、确定性窗口找回、CDP 调度、**跨机 beacon 发现与可达性探测** |
| `vban_sender.py` | 自研 VBAN 发送端（冻结版以 `--vban-sender` 自派发）：读 CABLE Output → UDP 推到 B 机；含僵尸流自愈与心跳 |
| `bmachine-receiver/` | **B 机自研接收器（音频落地路线二）**：自包含目录，`setup-receiver.cmd` 一键装、守护进程常驻自启、每 3 秒补拉 UDP 6980。与路线一（官方 Receptor）二选一，见 [docs/AUDIO-ROUTES.zh-CN.md](docs/AUDIO-ROUTES.zh-CN.md) |
| `btrigger_daemon.py` | **B 机触发助手**（纯标准库零依赖，单独冻结成 exe）：收 A 机直通的按键事件 → 在 B 机本地注入；兼作在线广播（beacon）与探测应答 |
| `tray_icon.py` | 系统托盘（纯 ctypes，零依赖）：右下角常驻图标，托盘菜单 = 打开日志 / 退出；不可用时自动降级为无托盘运行 |
| `udp_transport.py` | 设备侧 UDP 协议：beacon 发现、ADPCM 音频流、事件收发、令牌校验 |
| `trae_cdp.py` | Trae（Chromium/Electron）CDP 直连：点麦克风/完成键。**只认 `vscode-file://vscode-app`/workbench 页面**，防止误连占用同一调试端口的其他程序 |
| `adpcm.py` | ADPCM 音频解码 |
| `diagnose_voice.py` | 自检：Python 版本、VB-CABLE 两端、UDP 端口、配置文件 |
| `voice-config.example.json` | 配置模板（部署时复制为 `voice-config.json`，该文件含个人配置，**不要提交到 git**） |

> 若用户用的是**发布 zip 里的冻结 exe**（普通用户路线），无需 Python、无需本节部署步骤：
> 解压 → 双击 exe（托盘常驻）。只有要改源码/自编译时才需要下面的环境。

## 部署步骤（Windows）

```powershell
# 0) 前置检查：Python 3.10+ 且带 launcher
py -3 --version

# 1) 安装依赖（在 windows/ 目录下）
cd windows
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-hotkey.txt

# 2) 生成个人配置（已存在则跳过，不要覆盖用户已有配置）
if (!(Test-Path voice-config.json)) { Copy-Item voice-config.example.json voice-config.json }

# 3) 自检（必须全绿再继续）
.venv\Scripts\python.exe diagnose_voice.py
```

- **VB-CABLE**：若自检报 CABLE 缺失，引导用户从 https://vb-audio.com/Cable/ 下载安装并重启电脑（无法脚本化安装，需用户手动）。
- **设备**：提醒用户把 AI Passport 连到与电脑同一 2.4GHz WiFi，在设备上打开「AI语音」应用。USB 不传语音。
- **防火墙**：首次启动 Windows 可能弹窗放行 UDP 33333，选"允许"（仅专用网络）。

## 启动与验收

```powershell
# 启动（前台运行便于看日志；后台常驻用户可自行最小化）
cd windows
.venv\Scripts\python.exe -u hotkey_forwarder.py
# 或托盘模式（无控制台窗口，右下角托盘图标；日常推荐，等价于双击 start-agent-tray.cmd）
# .venv\Scripts\pythonw.exe -u hotkey_forwarder.py
```

验收顺序（必须让用户亲自操作，AI 只能看日志）：

1. 日志出现 `[udp] 发现设备 ...` 与 `[evt] 设备上线(device.hello)` = 链路通
2. 用户按住设备上键 → 日志 `[evt] 设备开始说话` + `[voice-key] 前台=... → 注入 ...` = 按键策略生效
3. 用户看到目标应用开始录音、松手后文字进输入框 = 端到端通
4. 下键回车发送

## 已知坑（重要，改代码前必读）

- **焦点不可信**：用户可能在开发任何东西，前台随时被抢。按键策略必须走"焦点观察器锚定的最近 Agent 窗口 → 按屏幕面积选主窗（避开悬浮球小窗）→ switch_to_window（等待重试核验）→ UIA 恢复输入框焦点"这条确定性链路，禁止只信 `GetForegroundWindow()`。
- **调试端口会冒名顶替**：其他 Chromium 程序（如 PyQt 应用写死 `--remote-debugging-port=9222`）会占用 TRAE 常用调试端口。CDP 连接前必须严格校验页面 URL，连不上就走键盘回退，绝不把任意 page 当目标，也绝不对错误页面执行 `Page.bringToFront`（会把冒名窗口拽到前台）。
- **TRAE 主窗口标题不含 "Trae"**（是工作区名如 `Agent [管理员]`），应用匹配必须同时支持 exe 进程名（`exe_contains`）。
- **切回窗口 ≠ 输入框聚焦**：TRAE 的 Alt+V 只认输入框聚焦；窗口级切换后必须尽力 UIA 恢复（Chromium DOM 焦点通常随窗口切换自动恢复，UIA 失败可接受）。
- **两处易错 ctypes**：`GetWindowThreadProcessId` 在 user32 不在 kernel32；`switch_to_window` 后立即查前台有竞态，需等待+重试。
- **注释里禁写 `/*`**：若用户把 windows/ 代码同步进 ESP-IDF 固件工程，xtensa-gcc 开 `-Werror=comment` 会因注释里的 `/*` 报错。
- **跨机寻址只认 UDP 包来源地址**（v0.4.5）：任何"从 beacon 报文里取对方 IP"的写法都是错的——
  多网卡机器自报的地址可能来自另一条根本不通的链路；`recvfrom` 的 `addr[0]` 才作数。
- **"没回包" ≠ "不可达"**（v0.4.5）：旧版 B 不认识探测报文，只有"曾经回过包"的地址才允许判不可达，
  否则混合版本会显示满屏假故障。
- **冻结态文件位置以 `sys.executable` 为准**：PyInstaller onedir 下 `__file__` 指向 `_internal/`，
  日志/配置放 `__file__` 旁边会写错地方。
- **Windows 命令行参数会吃中文**：`gh --title "中文"` / `python -c "中文"` 必乱码（cp936）；
  内容一律写 UTF-8 文件再执行。

## 修改守则

- 改 `hotkey_forwarder.py` 的按键策略前，先读 `press_agent_voice_key` / `_recover_agent` / `_focus_watcher` 的 docstring——里面记录了每个坑的实测结论。
- **动手前先翻 [docs/ISSUES.zh-CN.md](docs/ISSUES.zh-CN.md)**：那里记录了已踩过的坑的
  现象 / 根因 / 修复 / **防复发检查项**，改到相关模块前先把对应检查项过一遍。
- 单元测试：`windows/tests/`（unittest 风格，无需 pytest）。改动后运行：
  `.venv\Scripts\python.exe -m unittest windows.tests.test_xxx -v`
  （无 pytest 时逐文件 `python windows/tests/test_xxx.py` 亦可）。当前共 51 项。
- 不要引入云端 ASR / 录音上传；本项目红线是"语音不过云端、引导不给答案"。
- 提交信息用中文一句话说明行为变化；CHANGELOG.md 同步追加。
