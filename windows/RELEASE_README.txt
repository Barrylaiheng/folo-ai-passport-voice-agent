AI Passport 随身语音 · Agent 模式  v0.4.7
========================================

把 FoloToy AI Passport（巴掌大的语音小钥匙）变成 WorkBuddy / Trae 等 AI 应用的无线语音键：
按住设备上键说话 → 松开自动转写进聊天框 → 短按下键发送。

【推荐：把仓库地址给 AI 助手，让它装】
https://github.com/Barrylaiheng/folo-ai-passport-voice-agent

把它给 AI（WorkBuddy / Claude Code / Codex / Cursor 都行），让它 clone 这个仓库。
仓库根目录的 AGENTS.md 就是给 AI 的操作手册（多数工具会自动读），它会自己判断
你要"直接用"还是"改配置"，然后带你一步步装完，并每步验证。

不想用 AI 也行，自己装就三件事：
1. 装 VB-CABLE 虚拟声卡（官网 vb-audio.com/Cable，免费，装完必须重启一次电脑）；
2. 双击本目录的 AI-Passport-Voice-v0.4.7.exe（无窗口，右下角出现托盘图标即成功）；
3. 设备烧「随身语音」固件 → 设备打开「AI语音」→ 点进 WorkBuddy/Trae 聊天框
   → 按住上键说话 → 松开出字 → 下键发送。

日常使用：托盘图标常驻（无窗口）。光标停在 WorkBuddy/Trae 聊天框 →
按住设备上键说话 → 松开出字 → 下键发送。

【本目录里有什么】
- AI-Passport-Voice-v0.4.7.exe   主程序（双击即可运行，无窗口，右下角托盘常驻）
- 给AI的装机清单.md              ★ 给你的 AI 助手看这个（也可以直接看仓库里的 AGENTS.md）
- voice-config.json              配置（要接别的 AI 应用才需要改）
- passport-voice.ico             托盘图标
- btrigger/                      给「另一台电脑」用的助手（见下）
- README.txt                     本文件

【另一台电脑也想跟着用时】
那台电脑的 AI 助手给它同一个仓库地址即可，它会走 AGENTS.md 里的「B 机路线」；
或手动：btrigger/ 里右键 setup-bmachine.cmd → 以管理员身份运行（放行防火墙 + 开机自启 + 立即启动），
然后那台机也要装 VB-CABLE 并把默认麦克风选成 CABLE Output。
A 机托盘右键「在线机」能看到它。

【本版本 v0.4.7 要点（名字口径统一 + 本机判定修复）】
- 一台机器其实有好几个名字：DeskFlow 屏幕名（安装时随手起）、Windows 计算机名、IP。
  本版起口径固定：**计算机名**是显示/核对的标准，屏幕名只是别名，IP 只负责投递。
- 修掉一个长期存在的误报：屏幕名与计算机名不同时，鼠标切回本机会被记成
  「焦点机不在线」（功能靠兜底侥幸没错，但日志一直误导人）；现在两个名字都算本机。
  同时也堵住了"局域网里有同名机 → 按键投到别人电脑"的风险。
- B 机读屏幕名改到 DeskFlow 1.27 的主配置 `Deskflow.conf`（`[core] computerName`），
  并补上 `%LOCALAPPDATA%` 与 `*.conf` —— 上一版只找 `.ini`，在 1.27 上可能读不到，等于没修。
- 名字对不上时，A 机日志直接给三个处理办法（升级 B 机 > 配 screen_map > 最后才改名）。
  **不要**为了对齐去改 DeskFlow 屏幕名：它被服务端布局表引用，改了 DeskFlow 自己会连不上。

【排错】
托盘菜单 → 打开日志 看 forwarder.log（B 机助手日志在同目录 btrigger.log）。
安全软件（尤其火绒）可能把全局键盘钩子进程当键盘记录器周期强杀，
请把本目录加入信任区 / 排除项。
