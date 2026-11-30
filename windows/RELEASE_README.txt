AI Passport 随身语音 · Agent 模式  v0.4.5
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
2. 双击本目录的 AI-Passport-Voice-v0.4.5.exe（无窗口，右下角出现托盘图标即成功）；
3. 设备烧「随身语音」固件 → 设备打开「AI语音」→ 点进 WorkBuddy/Trae 聊天框
   → 按住上键说话 → 松开出字 → 下键发送。

日常使用：托盘图标常驻（无窗口）。光标停在 WorkBuddy/Trae 聊天框 →
按住设备上键说话 → 松开出字 → 下键发送。

【本目录里有什么】
- AI-Passport-Voice-v0.4.5.exe   主程序（双击即可运行，无窗口，右下角托盘常驻）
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

【本版本 v0.4.5 要点（重启/换网自愈）】
- 寻址只认「UDP 包来源地址」：B 机有多块网卡（有线 + 热点/VPN）时，它自报的 IP 可能是
  另一条根本不通的链路，旧版会照着它推流，结果音频和按键一起进黑洞且毫无报错。
- 新增可达性探测：每 5 秒探测一次在线机，曾通现在不通即停止推流与路由，恢复后自动复流。
  托盘在线机显示 `B-PC(192.168.110.209 ✓)`：✓通 ✗不通 ?对端是旧版（不是故障）。
- B 机每块网卡各发一份 beacon，自报地址恒等于出发网卡地址；网卡/IP 变化 15 秒内自动重建。
- B 机来源白名单可自愈：A 机重启换 IP 后按键不再永久静默。

【排错】
托盘菜单 → 打开日志 看 forwarder.log（B 机助手日志在同目录 btrigger.log）。
安全软件（尤其火绒）可能把全局键盘钩子进程当键盘记录器周期强杀，
请把本目录加入信任区 / 排除项。
