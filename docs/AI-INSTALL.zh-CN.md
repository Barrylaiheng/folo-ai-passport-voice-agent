# 给 AI 助手的装机清单（AI Passport 随身语音 · 电脑端）

> 这份清单是写给 AI 助手看的（WorkBuddy / Claude Code / Codex / Cursor 等）。
> 用户已经把发布包解压好了（目录里能看到 `AI-Passport-Voice-v1.0.0.exe`）。
> **请逐项执行、逐项验证、逐项如实汇报**，不要替用户假设任何一步已经完成。
>
> **如果你是通过仓库地址来的**：仓库根目录的 `AGENTS.md` 里有「入口路由」，
> 先读它判断该走哪条路线（zip 路线 / 源码路线 / B 机路线），再回到本文件执行。

---

## 0. 三条铁律

1. **不假装完成**：需要用户物理操作（点"下一步"、重启电脑、烧录固件、按住设备键说话）的步骤，
   停下来明确告诉他「现在请做这一步 → 做完怎么确认」，并**等待他的反馈**再继续。
2. **不碰云端**：本项目的语音**不过云端**，转写由目标 AI 应用（WorkBuddy / Trae）自己做。
   不要安装录音软件、不要上传录音、不要加任何"云端 ASR"。
3. **不擅自改配置**：改 `voice-config.json` 前先备份；只改用户明确要接的应用。
4. **跨重启要留痕**：装 VB-CABLE 必须重启电脑，而**重启会让你的会话从头开始**
   （新会话 = 新上下文，你不记得刚才做到哪一步，用户也不记得）。
   所以**任何需要重启的步骤之前，先把进度写进 `<解压目录>/装机进度.md`**，
   重启后**第一件事就是读它**，模板见 §0.1。

### 每一步都有三种标注

| 标注 | 含义 |
| --- | --- |
| 【AI 做】 | 你可以直接用命令完成 |
| 【引导】 | 你给操作步骤，用户点一下（需要 GUI 或用户确认） |
| 【必须用户】 | 只能用户本人操作（装驱动 / 重启 / 烧录 / 说话验收） |

### 0.1 跨重启的进度交接模板（重启前写，重启后读）

```markdown
# 装机进度（重启后请先读这个文件再继续）

- 目标：□ A 机   □ B 机
- 当前版本：AI-Passport-Voice-v1.0.0
- [x] 已下载并解压到：D:\AI-Passport\
- [x] 已装 VB-CABLE（需重启才生效）
- [ ] 重启后校验声卡（--list-devices 应看到 CABLE Input / CABLE Output）
- [ ] 默认麦克风已是 CABLE Output
- [ ] 程序已启动，托盘图标出现
- [ ] 防火墙 UDP 33333 已放行
- [ ] 开机自启已配置
- [ ] 设备已上线（IP：____）
- [ ] 验收：按住上键出字 ✅

## 这一路踩过的坑（别再踩）
- （例如：装完驱动 Windows 会自己把 CABLE 设为默认设备）
```

> 用户重启后只需说一句「我重启好了，继续」，你就先读 `装机进度.md`，从下一个未打勾项接着做。

---

## 1. 先搞清楚这是什么

FoloToy AI Passport（巴掌大的语音小钥匙）通过 **WiFi UDP** 把声音送到电脑；
电脑端程序把这段声音写进虚拟声卡，AI 应用再用自己的语音功能录下并转写。
**电脑端不做语音识别**，所以没有账号、没有 API key、没有云服务。

用户想要的效果：光标在支持的应用聊天框里 → **按住设备上键说话 → 松开出字 → 下键发送**。
v1.0.0 已真机验证 **8 款应用**（默认键如下，程序按前台应用自动注入，用户操作始终一样）：

| 应用 | 默认语音键 | 手势 | 注意 |
| --- | --- | --- | --- |
| 微信 | `Ctrl+Win` | 按住说话、松开停 | 微信 4.1.8+ |
| QQ | `Win+Alt` | 按住说话、松开停 | QQNT |
| 飞书 | `右Alt` | 按住说话、松开停 | 与飞书内语音键一致 |
| WorkBuddy | `Ctrl+D` / `Alt` | 自动适配版本 | 5.8.3+ 自动改 Alt 长按，不用手动改 |
| Trae (CN) | `Alt+V` | 按住说话、松开停 | — |
| 豆包 | `空格` | 按住说话、松开停 | 豆包 2.40+，光标要在输入框里 |
| 千问 | `Ctrl+F11` | 点按开、再点按停 | **别在千问里改语音键** |
| Kimi | `Ctrl+F10` | 按住说话、松开停 | **别在 Kimi 里改语音键** |

> 千问 / Kimi 的"点按/按住"是程序内部匹配应用的方式，用户不用改变按设备的方式。托盘勾选栏控制启用哪些应用。

需要两样外部东西（只能用户本人做，AI 无法代劳）：
- **VB-CABLE**（虚拟声卡，免费下载，闭源第三方软件，**不得捆绑分发**，只能引导用户从官网下载）；
- **设备端「随身语音」固件**（FoloToy 官方提供，本项目不含固件）。

---

## 2. A 机（接设备的那台电脑）装机步骤

### A-1 确认目录与程序 【AI 做】

> 如果你还没拿到安装包（用户只给了仓库地址）：先跑仓库里的取包脚本，
> 它会自动取**最新** release 并解压：
> ```powershell
> powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target voice -Dir D:\AI-Passport
> ```
> （`-Target btrigger` 取 B 机助手；`-Target all` 两个都要。脚本会打印程序路径与清单路径。）

```powershell
$dir = '<解压目录>'   # 用户给的实际路径
Get-ChildItem $dir | Select-Object Name, Length
```

应看到 `AI-Passport-Voice-v1.0.0.exe`、`_internal\`、`voice-config.json`。
**用户用的是 zip 版，不要去装 Python、不要跑 `install.cmd`。**

### A-2 安装 VB-CABLE（虚拟声卡）【引导 + 必须用户】

VB-CABLE 是闭源第三方软件，**不能打包进安装程序**，必须让用户自己去官网下载：

1. 打开 <https://vb-audio.com/Cable/> → 下载 `VBCABLE_Driver_Pack45.zip`（免费 Donationware）；
2. 解压后右键 `VBCABLE_Setup_x64.exe` → **以管理员身份运行** → 一路"下一步"；
   （想少点几下可以让用户同意你用静默参数跑：`VBCABLE_Setup_x64.exe -i -h`，同样需要提权）
3. **必须重启电脑**（驱动要重启才注册音频端点）。

> 安装过程有多个下一步按钮，**AI 无法代替用户点击**，请引导并等待。
> 安装完请用户回复"装好了"，你再继续 A-3。
> 🔴 **重启前务必先写 `装机进度.md`（见 §0.1）**——重启后你是新会话，不写下来就会原地打转。

### A-3 校验声卡是否装好 【AI 做】

```powershell
& "$dir\AI-Passport-Voice-v1.0.0.exe" --list-devices
```

输出里应能看到 **`CABLE Input`**（本机播放端，写入声音用）与 **`CABLE Output`**（系统麦克风端）。
**没有 CABLE Output = 没装成功或没重启**，此时不要往下走。

### A-4 默认麦克风是不是 CABLE Output？【AI 做（先查后改）】

**先查，别急着改**：装完驱动后，**Windows 自己**通常就会把 CABLE Output 设为默认麦克风
（VB-Audio 官方论坛原话：改默认设备的是 Windows，不是安装器，且无法阻止）。所以：

```powershell
# 查当前默认录音设备
Get-CimInstance Win32_SoundDevice | Select-Object Name | Format-Table -AutoSize
```

- 如果默认已经是 CABLE Output → **不用做任何事**，直接进 A-5；
- 如果不是 → 两种改法，任选其一：
  - 【AI 做】`Install-Module AudioDeviceCmdlets`（需联网 PSGallery）→
    `Get-AudioDevice -List` 找到 "CABLE Output" → `Set-AudioDevice -Recording "CABLE Output"`；
  - 【引导】设置 → 系统 → 声音 → 输入 → 选 **CABLE Output (VB-Audio Virtual Cable)**。

> 这步以前被写成"安装驱动不会自动改这一项"，**是错的**——实测与官方说法相反，
> 所以现在改成"先查再改"，避免让用户做多余操作。

### A-5 启动程序 【AI 做】

```powershell
Start-Process -FilePath "$dir\AI-Passport-Voice-v1.0.0.exe"
```

- 不弹窗口，右下角托盘出现小图标 = 起来了；
- 日志在同目录 `forwarder.log`（托盘右键"打开日志"也能看）；
- 首次运行 Windows 会弹防火墙询问（UDP 33333），让用户点**"允许访问"（专用网络）**。

**如果防火墙那一关用户点了"取消"**，你用管理员权限补上：

```powershell
Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-Command',
  'netsh advfirewall firewall add rule name="AI Passport voice" dir=in action=allow protocol=UDP localport=33333'
```

### A-6 开机自启 【AI 做】

放进"启动"文件夹即可（用户级，无需管理员）：

```powershell
$startup = [Environment]::GetFolderPath('Startup')
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut("$startup\AI Passport.lnk")
$lnk.TargetPath = "$dir\AI-Passport-Voice-v1.0.0.exe"
$lnk.WorkingDirectory = $dir
$lnk.Save()
```

### A-7 安全软件提前打招呼 【引导】

本程序会装**全局键盘钩子**并用 **SendInput 模拟按键** → 火绒 / 360 / 电脑管家等
可能判定为键盘记录器并**周期性强杀进程**（表现为"程序刚起来就没了、托盘消失、无报错"）。

请用户把 `python.exe`（如涉及源码版）与**本程序所在目录**加入安全软件的信任区/排除项。
治本方案是给 exe 做代码签名（本项目尚未签名，属已知限制）。

### A-8 设备端：固件与配网 【必须用户】

1. 固件：官网玩法页 <https://ai-passport.folotoy.cn/plays/438/> → 下载「随身语音」固件 →
   用设备配套烧录工具烧进设备（**AI 无法代做，必须用户本人**）；
2. 设备连上与电脑**同一个 2.4GHz WiFi**（USB 线只用于充电/烧录，不传语音）；
3. 设备上打开「AI语音」App。

### A-9 验收（最关键，AI 不能代替）【引导 + 必须用户】

按顺序做，每步都要求用户回报结果：

| # | 动作 | 期望 | AI 怎么核对 |
| --- | --- | --- | --- |
| 1 | 看 `forwarder.log` | 出现 `[udp] 发现设备 <IP>:33333` 与 `[evt] 设备上线(device.hello)` | 读日志确认 |
| 2 | 点开 WorkBuddy/Trae 的聊天框，**按住设备上键说话 3~5 秒再松开** | 应用开始录音，松开后文字进输入框 | 用户口头确认；日志里应出现 `[evt] 设备开始说话` 与 `[audio] 已收到设备首个音频块` |
| 3 | 按设备下键 | 文字被发送 | 用户确认 |
| 4 | 记事本里再测一次 | 出字 + 回车换行 | 用户确认 |

> 第 2 步没出字，先看日志有没有 `[audio] 已收到设备首个音频块`：
> **没有** = 声音没进电脑（查 VB-CABLE、默认麦克风、设备 WiFi）；
> **有但应用没反应** = 按键注入没生效（查应用是否在 `voice-config.json` 的 `apps` 里、热键是否被应用改过）。

---

## 3. B 机（另一台电脑，想跟着用时再装）【AI 做为主】

B 机**不接设备**，只做两件事：接收 A 机直通过来的按键、在本机注入；接收 A 机推过来的语音。

1. 解压同一份 zip，进 `btrigger/` 子目录；
2. **右键 `setup-bmachine.cmd` → 以管理员身份运行**（一步做完：放行防火墙 UDP 33334 +
   注册登录自启 + 结束残留旧进程 + **立即启动助手**）；
   若无法右键，可用提权命令：
   ```powershell
   Start-Process -FilePath "<btrigger目录>\setup-bmachine.cmd" -Verb RunAs -Wait
   ```
3. 验收：`btrigger.log` 末尾应出现 `[beacon] 广播网卡: 192.168.x.x`（每块网卡一行），
   以及 `[beacon] 我的 DeskFlow 屏幕名: <名字>`。两行都在才算跨机发现正常；缺后一行
   说明 DeskFlow 屏幕名没读到，检查 DeskFlow 是否已安装并至少启动过一次。
4. 🔴 **B 机必须做音频落地**，否则按键能通但永远没声音。VB-CABLE 只是虚拟声卡，
   **它不会自己去收 UDP 6980 的网络音频**——要用下面两条路线之一，二选一，别同时开：

   > 🔴 **先读 [docs/AUDIO-ROUTES.zh-CN.md](AUDIO-ROUTES.zh-CN.md)**，它讲清两条路怎么选、怎么落地。
   > 版本 0.4.x 与选哪条无关——两条路现在都在仓库里。

   - **路线一 · 官方 VBAN Receptor**（不想装 Python、能接受每次开机手工激活）：
     输出设备选 `CABLE Input`，界面点选激活 `Stream1`；
     `%APPDATA%\VBANReceptorDefault.xml` 里 `VBANStreamIn status='0'` 改成 `'1'`；
     🔴 **该状态进程重启后会丢，每次开机都要重新激活**。
   - **路线二 · 仓库自研接收器**（推荐，一次装长期自启）：把 `windows/bmachine-receiver/`
     整个目录拷到 B 机 → 右键 `setup-receiver.cmd` 以管理员运行 → 双击 `check-chain.cmd`
     自检到「情况 D」即完成。需 Python 3.10+。详见
     [windows/bmachine-receiver/README.md](../windows/bmachine-receiver/README.md)。

5. B 机装 VB-CABLE，并把系统默认麦克风切到 **CABLE Output**
   （链路：音频落地组件 → CABLE Input → 系统麦克风 CABLE Output → AI 工具转写）；
   路线二的 `setup-receiver.cmd` 会自动设默认设备。
6. B 机前台打开 WorkBuddy 或 Trae。

A 机侧的确认：托盘右键 →「在线机」应出现 `B-PC(192.168.x.x ?)`；
`?` 表示对端尚未应答探测（不是故障），`✓` 表示可达；以托盘显示为准。

**跨机前提**：A、B 两台要能互相访问（同一局域网、路由器没开 AP 隔离）。

---

## 4. 完工汇报模板（照这个格式给用户）

```text
✅ 已完成
- VB-CABLE：已装 / 未装（原因：…）      验证：CABLE Input / CABLE Output 都能列出
- 默认麦克风：已切到 CABLE Output / 未切
- 程序：已启动，托盘图标在右下角 / 未启动（原因：…）
- 防火墙 UDP 33333：已放行 / 未放行
- 开机自启：已配置（启动文件夹快捷方式）/ 未配置
- 设备：已上线 <IP> / 未上线（原因：…）
- 最终验收：按住上键出字 ✅ / ❌（卡在：…）

⚠️ 需要你亲手做的
1. （例如）重启一次电脑让声卡生效 —— 重启后再回来跟我说一声，我接着验
2. （例如）设备端固件烧录 —— 官方页面 <链接>

📌 日常怎么用
双击托盘图标启动（或已设开机自启）→ 光标停在 WorkBuddy/Trae 聊天框 →
按住设备上键说话 → 松开出字 → 下键发送。
```

---

## 5. 卡点速查表

| 症状 | 最可能原因 | 处理 |
| --- | --- | --- |
| 程序起来几秒就没了、托盘消失、无报错 | 安全软件强杀（钩子+SendInput 特征） | 加信任区/排除项；见 A-7 |
| 托盘有图标但按上键没反应 | 设备没上线 / 应用不在 `apps` 里 / 热键被改 | 看日志有没有"发现设备"；核对 `voice-config.json` |
| 设备上线了但没声音（A 机本机） | 声音没进电脑 | VB-CABLE 未装/未重启；默认麦克风没切 CABLE Output |
| **B 机按键有 `[key]` 但没声音** | **音频落地组件没装/没在跑**（Receptor 未激活 或 路线二接收器掉了） | 先读 [AUDIO-ROUTES.zh-CN.md](AUDIO-ROUTES.zh-CN.md)：路线一查 Receptor/CABLE Input/Stream1/`VBANStreamIn status`；路线二跑 `check-chain.cmd` 看属于情况 A/B/C/D |
| **有电平、在录音，但输入框空白** | **WorkBuddy 的 AudioContext 失效**（长跑后出现过，重启即恢复） | **先重启 WorkBuddy**，别先去改采样率/独占模式/隐私权限 |
| 应用在录音但不出字 | 转写服务或输入框焦点 | 看日志有没有"已收到设备首个音频块"；先在记事本测 |
| 跨机探测 ✓ 但按键不出字、B 机无 `[key]` | 屏幕名与计算机名不一致、或 DeskFlow 屏幕名没读到 | 确认 A、B 都是 v1.0.0；看 B 机 `[beacon] 我的 DeskFlow 屏幕名` 有没有出现 |
| 升级后自己配的 App 路由全没了 | `voice-config.json` 被整份覆盖 | 升级**只替换 exe 与 `_internal`，配置做合并不要直接覆盖**；先备份 |
| AI 的沙箱拦了 `schtasks`，自启注册不了 | 工具权限限制，不是产品问题 | 用 `setup-bmachine.cmd`（内部 `--install-startup` 写启动文件夹），不必自己调 schtasks |
| 下键不回车 | 输入框失焦 | 点一下聊天框再按 |
| 装了 VB-CABLE 但 `--list-devices` 没有 CABLE | 没重启 / 装错位数 | 重启；x64 系统装 VBCABLE_Setup_x64 |
| 另一台电脑 ping 得通但跨机没反应 | B 机助手没在跑 | B 机 `btrigger.log` 查 `[beacon] 广播网卡`，没有就重跑 `setup-bmachine.cmd` |
| 托盘里的 B 机 IP 和对方 `ipconfig` 对不上 | 对方多网卡，自报地址不可信 | 以托盘括号里的地址为准（按 UDP 包来源地址寻址） |

---

## 6. 参考文档（AI 可自行阅读以获取细节）

- 详细教程：`docs/QUICKSTART.zh-CN.md`（含固件烧录、VB-CABLE 图文步骤）
- 故障排查：`docs/TROUBLESHOOTING.zh-CN.md`
- 跨机方案：`docs/CROSS_MACHINE.zh-CN.md`（含重启/换网自愈范围与排错四步）
- 唤醒哪些软件 / 键位：`docs/WAKE-APPS.zh-CN.md`
