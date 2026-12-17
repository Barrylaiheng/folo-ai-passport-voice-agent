# AI Passport 随身语音 · Agent 模式

**v1.0.0 — 首个正式版。** 一枚 FoloToy AI Passport，按住说话，语音直接变成电脑里 AI 应用的文字——不用打字，也不用凑到电脑麦克风前。

支持 **8 款常用应用**：微信、QQ、飞书、WorkBuddy、Trae、豆包、千问、Kimi。A/B 两台电脑联动已在真机完整跑通。

> 本仓库是 [manchunx7-bit/folo-ai-passport-voice](https://github.com/manchunx7-bit/folo-ai-passport-voice)（v0.2.0，MIT）的二创版本，衷心感谢上游作者与 FoloToy 社区。血缘声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
>
> 本仓库**只做随身语音的电脑端，不含设备固件**。固件请从 [FoloToy 口袋百宝箱玩法页](https://ai-passport.folotoy.cn/plays/438/) 获取——不要把 Source code ZIP 当固件刷进设备。

---

## 能做什么

按住设备上的**上键**说话，松开后文字自动进入当前 AI 应用的聊天输入框；核对后按**下键**发送。程序按你当前前台/最近使用的应用，自动注入那个应用自己的语音快捷键——**转写由应用自己完成，不过云端、不需要 API key、不上传录音**。

| 应用 | 语音键（默认） | 触发手势 | 备注 |
| --- | --- | --- | --- |
| 微信 | `Ctrl + Win` | 按住说话、松开停 | 微信 4.1.8+ |
| QQ | `Win + Alt` | 按住说话、松开停 | QQNT |
| 飞书 | `右 Alt` | 按住说话、松开停 | 需与飞书内语音键一致 |
| WorkBuddy | `Ctrl + D` / `Alt` | 自动适配版本 | 5.8.3+ 自动改用 Alt 长按，无需手动改 |
| Trae (CN) | `Alt + V` | 按住说话、松开停 | 可选 CDP 加速通道 |
| 豆包 | `空格` | 按住说话、松开停 | 豆包 2.40+；需输入框聚焦 |
| 千问 | `Ctrl + F11` | 点按开、再点按停 | 请保持应用内默认键，勿在应用里改键 |
| Kimi | `Ctrl + F10` | 按住说话、松开停 | 请保持应用内默认键，勿在应用里改键 |

**对你来说，操作永远一样**：按住上键说、松开出字、下键发送。千问/Kimi 那两行写的"点按/按住"是程序内部自动匹配应用的方式，你不用记、也不用改按法。

> 千问、Kimi 这两款请**不要在应用设置里改掉语音快捷键**——程序按它们当前的默认键（F11 / F10）触发，改了就对不上。其余应用若你手动改过键，见下面「配置」一节锁定。

---

## 需要准备什么

| 项 | 要求 |
| --- | --- |
| 系统 | Windows 10 / 11 x64（用 exe 不需要 Python；源码运行才需要 Python 3.10+） |
| 设备 | FoloToy AI Passport（ESP32-C3 / 8MB / ES8311），已刷官方「随身语音」固件 |
| 虚拟声卡 | [VB-CABLE](https://vb-audio.com/Cable/)（免费，闭源第三方，**需你亲自从官网下载安装并重启一次**） |
| 网络 | 设备连 2.4 GHz Wi-Fi，电脑与设备在同一局域网互通（USB 只供电/烧录，不传语音） |

设备端固件烧录、VB-CABLE 安装这两步**只能你本人做**，AI 助手无法代替。其余步骤都能交给 AI。

---

## 30 秒上手

**最省事——把仓库地址给 AI 助手**（WorkBuddy / Claude Code / Codex / Cursor 均可）：

```text
https://github.com/Barrylaiheng/folo-ai-passport-voice-agent
```

它会读仓库根目录的 `AGENTS.md`，判断你是"用"还是"改"，然后带你一步步装完。详见 [交给 AI 部署](#ai-deploy)。

**自己装**——下载 [Releases](https://github.com/Barrylaiheng/folo-ai-passport-voice-agent/releases) 的 `AI-Passport-Voice-v1.0.0.zip` → 解压 → 装 VB-CABLE → 双击 exe → 右下角出现托盘图标即成功。详见 [快速开始](#快速开始)。

---

## 快速开始

<a id="ai-deploy"></a>
### 路线 A · 交给 AI 部署（推荐）

给它一个仓库地址就够了：

```text
https://github.com/Barrylaiheng/folo-ai-passport-voice-agent
```

根目录的 `AGENTS.md` 是写给 AI 的部署手册，它会：判断走哪条路线 → 取最新发布包 → 校验声卡 → 启动程序 → 放行防火墙 → 配开机自启 → 引导设备固件 → 逐项验证后汇报。

> 整个过程中**只有三步必须你亲手做**：装 VB-CABLE 时点"下一步"、装完**重启一次电脑**、设备端**烧录固件**。详细清单见 [docs/AI-INSTALL.zh-CN.md](docs/AI-INSTALL.zh-CN.md)（发布包顶层也有一份同款中文文件）。

### 路线 B · 自己装（约 10 分钟）

```text
1. 装 VB-CABLE（vb-audio.com/Cable，装完重启电脑一次）
2. 解压 AI-Passport-Voice-v1.0.0.zip 到一个固定目录
3. 双击目录里的 AI-Passport-Voice-v1.0.0.exe   ← 无窗口，右下角出现托盘图标即成功
4. 防火墙询问 UDP 33333 时 → 选"允许访问"（专用网络）
5. 设备：烧好「随身语音」固件 → 连同一 Wi-Fi → 打开「AI语音」
6. 光标点进任一支持应用的聊天框 → 按住设备上键说话 → 松开出字 → 下键发送
```

先在**记事本**里试一次，别一上来就在重要聊天窗口测。完整图文见 [详细使用教程](docs/QUICKSTART.zh-CN.md)。

### 路线 C · 开发者（跑源码）

```text
1. windows/install.cmd                   ← 装运行环境
2. windows/start-agent-tray.cmd          ← 启动（无窗口，托盘常驻）
3. windows/create-desktop-shortcut.cmd   ← 生成桌面图标（一次即可）
```

---

## 每天怎么用

双击桌面图标启动，程序常驻右下角托盘：

- 点开托盘图标可看运行状态（设备在线/未连接、已运行时长），右键菜单能打开日志、干净退出；
- 光标点进应用聊天框 → **按住上键说 → 松开出字 → 下键发送**；
- 不用了：托盘菜单 → 退出。

---

## 配置：voice-config.json

首次使用把 `voice-config.example.json` 复制为 `voice-config.json` 再改。默认已内置上面 8 款应用：

```jsonc
{
  "udp_port": 33333,                 // 设备 UDP 端口，与固件一致
  "output_substr": "CABLE Input",    // 设备声音写入的回放设备（别填 CABLE Output）
  "trigger_mode": "mic",
  "apps": [
    {"name": "微信",  "use_fallback": true, "fallback_key": "ctrl+win", "fallback_mode": "hold"},
    {"name": "QQ",    "voice_key": "win+alt",   "voice_key_mode": "hold"},
    {"name": "千问",  "voice_key": "ctrl+f11",  "voice_key_mode": "tap",  "inject_method": "sendinput", "inject_style": "agent"},
    {"name": "Kimi",  "voice_key": "ctrl+f10",  "voice_key_mode": "hold", "inject_method": "sendinput", "inject_style": "agent"}
    // ...其余应用见 voice-config.example.json 原文
  ]
}
```

- **手动改过应用语音键**：把对应应用的 `voice_key` 改成你在应用里设的键；千问/Kimi 建议保持默认别改。
- **接新应用**：在 `apps` 里加一条 `{"name":"应用名","title_contains":"窗口标题关键词","exe_contains":"进程名关键词","voice_key":"它的快捷键"}`，重启程序即可。识别按前台窗口标题/进程名匹配（不区分大小写）。
- **不在名单里的应用**：走全局兜底键（默认 `Ctrl+Win` 触发微信语音），可在配置里换成豆包空格或系统 Win+H。

完整字段说明见配置样例文件内的注释。

---

## 两台电脑联动（可选）

一根设备、两台电脑：**人坐在哪台，语音就落到哪台**——全自动、零配置。

- A 机（接设备）跑主程序，尾随 DeskFlow 焦点感知你在哪台机：焦点在本机就本机注入，在 B 机就把按键 + 声音直通过去；
- B 机（不接设备）进发布包的 `btrigger/` 目录，右键 `setup-bmachine.cmd` 管理员运行一次（放行防火墙 + 注册自启 + 立即启动）；
- **不用填 IP**：A 机靠广播发现 B 机，且只认 UDP 包来源地址；B 机重启/换网 30 秒内自愈。

B 机音频落地有两条路线（官方 VBAN Receptor / 仓库自研接收器），二选一，详见 [AUDIO-ROUTES.zh-CN.md](docs/AUDIO-ROUTES.zh-CN.md) 与 [CROSS_MACHINE.zh-CN.md](docs/CROSS_MACHINE.zh-CN.md)。

---

## 设备按键

- **按住上键**：开始语音（应用开始录音）
- **松开上键**：结束录音并转写
- **短按下键**：发送 Enter（聊天应用里即发消息）
- **长按确定**：退出设备「AI语音」应用

---

## 常见问题

| 现象 | 先看这里 |
| --- | --- |
| 按住上键没反应 | 托盘「打开日志」看有无 `[link] 就绪`；先用实体键盘试同一快捷键；见 [故障排查](docs/TROUBLESHOOTING.zh-CN.md) |
| 键盘好使但某应用不出字 | 确认该应用在托盘勾选名单内、应用内语音键没被改过；千问/Kimi 尤其别改应用内默认键 |
| 程序几十秒~两分钟自己没了 | **安全软件误杀**，见下节 |
| 跨机按键/声音没反应 | B 机 `btrigger.log` 有无 `[beacon] 广播网卡`；没有就重跑 `setup-bmachine.cmd`（管理员） |
| 托盘 B 机 IP 对不上 | 以托盘括号里的地址为准（按包来源寻址），括号后"自报"地址多网卡时不可信 |

### ⚠️ 安全软件误杀（反复闪退的头号原因）

程序为在任意窗口注入语音键，会装**全局键盘钩子**并模拟按键。这种特征常被安全软件（实测火绒最激进，360/电脑管家同理）判为键盘记录器而**周期性强杀进程**——表现为「刚启动就没了、托盘消失、无报错」。

- **止血**：把程序所在目录（及源码版的 Python 解释器）加入安全软件信任区/排除项；
- **治本**：对 exe 做代码签名（本项目尚未签名，属已知限制）。

详见 [故障排查](docs/TROUBLESHOOTING.zh-CN.md)。

---

## 文档

| 文档 | 讲什么 |
| --- | --- |
| **[详细使用教程](docs/QUICKSTART.zh-CN.md)** | 从零开始：固件、配网、VB-CABLE、装机到第一次出字 |
| **[交给 AI 的装机清单](docs/AI-INSTALL.zh-CN.md)** | 给 AI 助手逐项执行 + 验证的完整清单 |
| **[唤醒哪些应用](docs/WAKE-APPS.zh-CN.md)** | 专属键 vs 全局兜底、勾选白名单、键位冲突排雷 |
| **[跨机使用指南](docs/CROSS_MACHINE.zh-CN.md)** | 两台电脑共用一枚设备：跟随焦点、自愈范围、排错 |
| **[B 机音频落地](docs/AUDIO-ROUTES.zh-CN.md)** | 官方 Receptor vs 自研接收器怎么选 |
| [常见故障排查](docs/TROUBLESHOOTING.zh-CN.md) | 快捷键 / 端口 / 设备 / 网络 / 多机问题 |
| [固件附录](docs/FIRMWARE.zh-CN.md) | 本地烧录、备份与恢复 |
| [适配说明](docs/PORTING.zh-CN.md) | 设备端功能模块与宿主接口适配 |
| [第三方来源](THIRD_PARTY_NOTICES.md) | 完整血缘与版权声明 |

---

## 适用范围（如实说明）

- 上面 **8 款应用已在真机验证通过**；其他应用可通过 `apps` 配置接入（机制支持），但未实测，不承诺兼容；
- 本项目**不提供**语音识别账号或 ASR——转写完全依赖目标应用自带能力，其版本兼容性以各应用为准；
- 千问 / Kimi 依赖应用内默认语音键（`Ctrl+F11` / `Ctrl+F10`），在应用里改键会导致不触发；
- Windows exe 需 VB-CABLE；macOS / Linux / ARM Windows 不在验收范围；
- 个人配置、录音与账号资料请勿提交到 GitHub。

## 参与贡献

欢迎 Issue / PR。接入新应用的配置样本、真机验证结果都特别欢迎（请标注验证环境）。提交前跑 `windows/tests/` 下的测试，遵守 MIT 协议。

## 支持与反馈

如果这个项目帮到了你，欢迎给个 ⭐ —— 这是我继续更新的动力。

想请我喝杯咖啡也欢迎（微信扫码，金额随意）：

<img src="image/reward.png" width="200">

有问题或建议，提个 Issue，或加 QQ：3564096269

## 许可证

MIT。本项目为社区作品，不代表 FoloToy、腾讯或 VB-Audio 官方。
