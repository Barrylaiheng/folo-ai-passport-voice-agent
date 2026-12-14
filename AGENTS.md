# AGENTS.md — AI 部署与开发手册

> 本文件写给 AI 编码助手（Codex / Claude Code / Cursor / WorkBuddy 等）。人类用户请看 [README.md](README.md) 与 [docs/QUICKSTART.zh-CN.md](docs/QUICKSTART.zh-CN.md)。
> 当前正式版本 **v1.0.0**。你的任务通常是：帮助用户在本机部署并验收「AI Passport 随身语音 Agent 模式」。严格按步骤执行，每步验证后再进入下一步，未验证的环节如实告知用户。

## 入口路由（先读这段，再动手）

用户给你的通常是**这个仓库地址**：

```text
https://github.com/Barrylaiheng/folo-ai-passport-voice-agent
```

拿到地址后**先判断用户属于哪种情况**，再进对应路线 —— 不要一上来就 `pip install`：

| 用户说 | 路线 | 你读这份文档 | 需要 Python |
| --- | --- | --- | --- |
| "我只想用，别折腾" / 手里已有 zip | **zip 路线** | **[docs/AI-INSTALL.zh-CN.md](docs/AI-INSTALL.zh-CN.md)** | 否 |
| "我要改键位 / 接新应用 / 看源码" | **源码路线** | 本文件 + [docs/QUICKSTART.zh-CN.md](docs/QUICKSTART.zh-CN.md) | 是（3.10+） |
| "另一台电脑也想跟着用"（B 机） | **B 机路线** | [docs/AI-INSTALL.zh-CN.md](docs/AI-INSTALL.zh-CN.md) §3 | 看下方音频路线 |

> 🔴 **B 机音频落地有两条路线，二选一，别同时开**：官方 VBAN Receptor（手工激活）与仓库自带的自研接收器（`windows/bmachine-receiver/`，一次装长期自启）。怎么选、怎么落地、怎么验收，一律先读 **[docs/AUDIO-ROUTES.zh-CN.md](docs/AUDIO-ROUTES.zh-CN.md)**。

> 🔴 **"按哪个键、唤醒哪个软件"** 读 **[docs/WAKE-APPS.zh-CN.md](docs/WAKE-APPS.zh-CN.md)** 与 [README 的应用表](README.md#能做什么)。8 款已验证应用的默认语音键与手势：
>
> | 应用 | 默认键 | 手势 | 注意 |
> | --- | --- | --- | --- |
> | 微信 | `Ctrl+Win` | 按住说话、松开停 | 微信 4.1.8+ |
> | QQ | `Win+Alt` | 按住说话、松开停 | QQNT |
> | 飞书 | `右Alt` | 按住说话、松开停 | 与飞书内语音键一致 |
> | WorkBuddy | `Ctrl+D` / `Alt` | 自动适配版本 | 5.8.3+ 自动改 Alt 长按 |
> | Trae (CN) | `Alt+V` | 按住说话、松开停 | — |
> | 豆包 | `空格` | 按住说话、松开停 | 豆包 2.40+，需输入框聚焦 |
> | 千问 | `Ctrl+F11` | 点按开、再点按停 | 保持应用内默认键，勿改 |
> | Kimi | `Ctrl+F10` | 按住说话、松开停 | 保持应用内默认键，勿改 |
>
> 名单以 `pair_detect.RULES` 与 `voice-config.example.json` 为源。托盘勾选栏控制允许唤醒哪些软件；用户说"某软件控制不了/想换键"先看它。这与音频落地是两件事，别混。

### zip 路线的取包方式：跑仓库里的脚本，别自己拼链接

用户给的是**仓库地址**，clone 下来后，**不要自己猜版本号去拼 `releases/download/...`**（猜错就下到旧版或 404）。仓库里备好了取包脚本：

```powershell
# 取"最新 release"的包并解压（自动认版本、解压、打印程序与清单路径）
powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target voice    -Dir D:\AI-Passport
powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target btrigger -Dir D:\AI-Passport
powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target all      -Dir D:\AI-Passport
```

- `-Target voice` = 主程序，`-Target btrigger` = B 机助手，`-Target all` = 两个都要；
- 脚本零依赖（Windows PowerShell 5.1 自带），需能访问 `api.github.com` 与 `objects.githubusercontent.com`；
- 匿名调用 GitHub API 限 60 次/小时/IP，被限流时设 `GITHUB_TOKEN` 环境变量再跑；
- 跑完会打印「程序路径」和「装机清单路径」——**下一步就是读那份清单**。

脚本跑不了时兜底：手动打开 Releases 页 <https://github.com/Barrylaiheng/folo-ai-passport-voice-agent/releases> 下载。

### 三条铁律（zip 路线与源码路线通用）

1. **不假装完成**：需用户物理操作（装驱动点"下一步"、装完重启、烧录固件、按住设备键说话验收）的步骤，停下来明确告诉他「做什么、怎么确认做成了」，并等他反馈再继续。
2. **不碰云端**：本项目语音**不过云端**，转写由目标 AI 应用自己做。不要装录音软件、不要上传录音、不要引入云端 ASR。
3. **不擅自改配置**：改 `voice-config.json` 前先备份；只改用户明确要接的应用。

### 两条绕不开的前提（只能用户本人做）

- **VB-CABLE 虚拟声卡**：闭源第三方软件，**不得捆绑分发**，只能引导用户从 <https://vb-audio.com/Cable/> 下载安装（装完**必须重启**电脑）。详见 [docs/AI-INSTALL.zh-CN.md](docs/AI-INSTALL.zh-CN.md) §A-2。
- **设备端「随身语音」固件**：FoloToy 官方提供，本仓库不含可刷写固件（见 [docs/FIRMWARE.zh-CN.md](docs/FIRMWARE.zh-CN.md)），只能给官方链接让用户自己烧。

## 项目一句话

FoloToy AI Passport 硬件按键 → WiFi UDP → 本机转发器 → 向目标 AI 应用注入它自己的语音快捷键 → 应用自带的语音能力录音并转写进聊天输入框。本机不做 ASR，无云端依赖。8 款应用 + A/B 双机联动已在真机验证通过。

## 架构（windows/ 目录）

| 文件 | 职责 |
| --- | --- |
| `hotkey_forwarder.py` | 主程序：UDP 事件循环、音频桥（VB-Cable）、按键策略（Agent 模式/输入法模式）、焦点观察器、确定性窗口找回、CDP 调度、跨机 beacon 发现与可达性探测 |
| `btrigger_daemon.py` | **B 机触发助手**（纯标准库零依赖，单独冻结成 exe）：收 A 机直通的按键事件 → 在 B 机本地注入；兼作在线广播（beacon）与探测应答；默认开托盘（P0 话打到哪个软件，身份固定"分机"，`--no-tray` 关） |
| `vban_sender.py` | 自研 VBAN 发送端（冻结版以 `--vban-sender` 自派发）：读 CABLE Output → UDP 推到 B 机；含僵尸流自愈与心跳 |
| `bmachine-receiver/` | **B 机自研接收器（音频落地路线二）**：`setup-receiver.cmd` 一键装、守护进程常驻自启、每 3 秒补拉 UDP 6980。与路线一（官方 Receptor）二选一，见 [docs/AUDIO-ROUTES.zh-CN.md](docs/AUDIO-ROUTES.zh-CN.md) |
| `tray_icon.py` | 系统托盘（纯 ctypes，零依赖）：右下角常驻图标，菜单 = 打开日志 / 退出；不可用时自动降级为无托盘运行 |
| `udp_transport.py` | 设备侧 UDP 协议：beacon 发现、ADPCM 音频流、事件收发、令牌校验 |
| `trae_cdp.py` | Trae（Chromium/Electron）CDP 直连：点麦克风/完成键。只认 workbench 页面，防止误连占用同一调试端口的其他程序 |
| `adpcm.py` | ADPCM 音频解码 |
| `diagnose_voice.py` | 自检：Python 版本、VB-CABLE 两端、UDP 端口、配置文件 |
| `voice-config.example.json` | 配置模板（部署时复制为 `voice-config.json`，该文件含个人配置，**不要提交到 git**） |

> 普通用户用发布 zip 里的冻结 exe，无需 Python、无需本节部署步骤：解压 → 双击 exe（托盘常驻）。只有改源码/自编译时才需要下面的环境。

## 部署步骤（源码路线 · Windows）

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

- **VB-CABLE**：自检报 CABLE 缺失时，引导用户从 https://vb-audio.com/Cable/ 下载安装并重启电脑（无法脚本化安装）。
- **设备**：提醒用户把 AI Passport 连到与电脑同一 2.4GHz WiFi，在设备上打开「AI语音」应用。USB 不传语音。
- **防火墙**：首次启动 Windows 可能弹窗放行 UDP 33333，选"允许"（仅专用网络）。

## 启动与验收

```powershell
cd windows
.venv\Scripts\python.exe -u hotkey_forwarder.py          # 前台运行便于看日志
# .venv\Scripts\pythonw.exe -u hotkey_forwarder.py        # 托盘模式，日常推荐
```

验收顺序（必须用户亲自操作，AI 只能看日志）：

1. 日志出现 `[udp] 发现设备 ...` 与 `[evt] 设备上线(device.hello)` = 链路通；
2. 用户按住设备上键 → 日志 `[evt] 设备开始说话` + `[voice-key] 前台=... → 注入 ...` = 按键策略生效；
3. 用户看到目标应用开始录音、松手后文字进输入框 = 端到端通；
4. 下键回车发送。**验收以"应用真进录音"为准，日志"注入成功"不算数。**

## 给 AI 的技术要点（改代码前必读）

- **焦点不可信**：用户可能在前台开发任何东西，前台随时被抢。按键策略必须走"焦点观察器锚定的最近 Agent 窗口 → 按屏幕面积选主窗（避开悬浮球小窗）→ switch_to_window（等待重试核验）→ UIA 恢复输入框焦点"这条确定性链路，禁止只信 `GetForegroundWindow()`。
- **调试端口会冒名顶替**：其他 Chromium 程序会占用 Trae 常用调试端口。CDP 连接前必须严格校验页面 URL，连不上走键盘回退，绝不把任意 page 当目标。
- **窗口标题 ≠ 应用名**：Trae 主窗口标题是工作区名，应用匹配须同时支持 exe 进程名（`exe_contains`）；QQ 认 `QQ.exe` 等别名（`exe_aliases`）。
- **切回窗口 ≠ 输入框聚焦**：窗口级切换后必须尽力 UIA 恢复；UIA 失败可接受（Chromium DOM 焦点通常随窗口切换自动恢复）。
- **千问 / Kimi 注入手法不同**：千问是点按（tap，`Ctrl+F11`）、Kimi 是按住（hold，`Ctrl+F10`），两者都用 SendInput + 挂接交互桌面 + 注入前聚焦输入框。改这两支务必保持手法与键位一致，其余 6 款应用不受影响。
- **跨机寻址只认 UDP 包来源地址**：多网卡机器自报的地址可能来自不通的链路，`recvfrom` 的 `addr[0]` 才作数。
- **冻结态文件位置以 `sys.executable` 为准**：PyInstaller onedir 下 `__file__` 指向 `_internal/`，日志/配置放 `__file__` 旁边会写错地方。
- **Windows 命令行参数会吃中文**：`gh --title "中文"` / `python -c "中文"` 易乱码（cp936）；内容一律写 UTF-8 文件再执行。

## 修改守则

- 改按键策略前，先读 `press_agent_voice_key` / `resolve_inject_style` / `_focus_watcher` 的 docstring——里面记录了实测结论。
- **单一职责**：加/改应用键位时，`pair_detect.RULES`（静态检测与冲突建议）与 `voice-config.example.json`（真实注入键）要保持同源；真实注入最终读的是 `voice-config.json`。
- 单元测试：`windows/tests/`（unittest 风格，无需 pytest）。改动后运行：
  `.venv\Scripts\python.exe -m unittest discover -s windows/tests -p "test_*.py"`（当前 257 项）。
- 打包：用项目根 `.venv` 的 PyInstaller，onedir 模式；A 机总包必须取 onedir 内的 exe，否则缺 `_internal/python311.dll`。
- 不要引入云端 ASR / 录音上传；本项目红线是"语音不过云端"。
- 提交信息用中文一句话说明行为变化；CHANGELOG.md 同步追加。
