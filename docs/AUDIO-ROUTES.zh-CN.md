# B 机音频落地：两条路线，二选一（写给 AI 助手）

> 读这份文档前，先确认你已按 [AGENTS.md](../AGENTS.md) 判断用户在走 B 机路线。
> 本文只解决 B 机的一个问题：**把 A 机通过 UDP 6980 推过来的音频，送进 B 机的虚拟声卡，
> 让 B 机的 WorkBuddy / Trae 能录到声音。** 按键触发（btrigger）是另一回事，两条路线都要用，
> 不在这里讨论。
>
> 🔴 **两条路线只能选一条，不要同时开**——它们都往 `CABLE Input` 写声音，同时开会打架。

---

## 1. 先看懂链路（音频走的路）

```text
A 机 AI Passport 说话
  → A 机转发器把它转成 VBAN 音频流，UDP 6980 广播
    → B 机「音频落地组件」收到，写进虚拟声卡 CABLE Input
      → 系统默认麦克风选 CABLE Output
        → WorkBuddy / Trae 录音 → 出字
```

两条路线的差别**只在中间那一格**（B 机用什么收 UDP 6980）：

| | 路线一：官方 VBAN Receptor | 路线二：自研接收器 |
|---|---|---|
| 是什么 | VB-Audio 官方免费软件 | 本仓库 `windows/bmachine-receiver/` 里的一段 Python |
| 每次开机 | **要手工重填 IP、点激活 Stream1** | **不用管，开机自启，掉了自动拉起** |
| 依赖 | 只需软件 + VB-CABLE | 还要 Python 3.10+ 和 pip 装两个包 |
| 稳定性 | 进程会周期性丢失，需重新激活 | 守护进程每 3 秒自检补拉，联调机连续跑一个月+ |
| 适合谁 | 偶尔用、不想装 Python、能接受每次开机弄一下 | 天天用、想一次装好长期不管（多数人的选择） |

**给 AI 的选路规则**（按这个顺序问用户，别自作主张）：

1. 用户说"想一次弄好以后不用管" / "之前那个每次开机都要弄很烦" → **路线二**。
2. 用户机器上装 Python 有困难 / 明确说不想装 Python → **路线一**。
3. 用户没表态 → 默认推荐**路线二**，但把上面这张表念给他，让他确认。
4. 客服机 / 别人的机器已经用路线一跑通了 → **别动它**，能用的东西不折腾。

---

## 2. 两条路线都要有的共同前提

无论选哪条，B 机都要先满足这两个前提（缺了哪条路线都不出声）：

1. **VB-CABLE 虚拟声卡**：闭源第三方软件，本仓库不捆绑，只能引导用户从
   <https://vb-audio.com/Cable/> 下载安装，**装完必须重启电脑**。
   装完用 `windows/diagnose_voice.py`（或 `setup-receiver.cmd` 的设设备步骤）确认
   能看到 `CABLE Input` 和 `CABLE Output` 两个设备。
2. **系统默认录音设备选 CABLE Output**：路线二的 `setup-receiver.cmd` 会自动设；
   路线一要用户在系统声音设置里手动选（或在 AI 应用里选 CABLE Output 当麦克风）。

---

## 3. 路线一：官方 VBAN Receptor（手工激活）

适用：不想装 Python、能接受每次开机手工激活。

1. 装官方 VBAN Receptor（VB-Audio 官网），输出设备选 `CABLE Input`，
   在界面里点选并激活 `Stream1`。
2. 若 `%APPDATA%\VBANReceptorDefault.xml` 里 `VBANStreamIn status='0'`，改成 `'1'`。
   🔴 **这个状态进程重启后会丢，每次开机都要重新激活**——这是路线一最大的痛点，
   提前告诉用户，别让他以为是坏了。
3. 验证：对着设备说话时 Receptor 有电平、CABLE Input 有输入。
4. 更细的步骤与排障见 [AI-INSTALL.zh-CN.md](AI-INSTALL.zh-CN.md) §3 第 4 条、
   [TROUBLESHOOTING.zh-CN.md](TROUBLESHOOTING.zh-CN.md)。

---

## 4. 路线二：自研接收器（一次装，长期自启）

适用：天天用、想免维护。源码在 `windows/bmachine-receiver/`，
目录说明见 [windows/bmachine-receiver/README.md](../windows/bmachine-receiver/README.md)。

### 落地步骤（AI 照此执行，每步验证）

1. **确认 B 机有 Python 3.10+（含 launcher）**：`py -3 --version`。
   没有就引导用户装 <https://www.python.org/downloads/windows/>，
   勾选 "Add python.exe to PATH" 和 "Python launcher"。
2. **确认 VB-CABLE 已装并重启过**（见 §2 前提）。
3. **把 `windows/bmachine-receiver/` 整个目录拷到 B 机任意位置**（路径可含中文）。
   - 如果用户是 clone 了整个仓库，目录已经在那，直接用即可。
   - 拷过去的是**源码**，不是 exe；下面用它自带的脚本装。
4. **右键 `setup-receiver.cmd` → 以管理员身份运行**。它会自动：
   建独立 venv → 装 sounddevice + numpy → 设默认录音设备为 CABLE Output
   → 注册开机自启 → 立即启动守护进程。
   - 🔴 启动脚本里的路径用 `%~dp0` / `%CD%` **动态生成**，拷到任何机器都能用；
     如果你看到任何 `C:\Users\xxx\...` 写死路径，那是旧版，别用。
   - 它用的是**独立 venv**，不会碰 A 机主程序的环境，两者可以共存。
5. **双击 `check-chain.cmd` 做四步自检**，看到「情况 D：全链路正常」即完成。

### 四步自检的结论怎么读（check_chain.py 的原话）

| 结论 | 含义 | 处理 |
|------|------|------|
| A：端口没占着 | B 机接收器没在跑 | 双击 `setup-receiver.cmd` 重部署；守护进程本应每 3 秒补拉 |
| B：占着但包数不涨 | B 机在等，A 机没推流 | 这是 A 机的事：查 A 机转发器是否在跑、是否指向本机 6980；B 机无需改 |
| C：包在涨但没声音 | 链路完好，源头没输入 | 对着 AI Passport 说话；还不行就是 A 机采集源问题（选错设备/静音/增益 0） |
| D：包在涨且有声音 | 全链路正常 | 去 WorkBuddy / Trae 里用即可 |

> ⚠️ 若自检提到"有 N 个同款录音设备"，它们是各自独立的虚拟声卡副本，
> 只有接了声音的那个有效。WorkBuddy 建议选「默认设备」，**别按名字挑**。

---

## 5. 落地后的验收（必须让用户亲自做）

两条路线通用：

1. B 机前台打开 WorkBuddy / Trae。
2. 用 DeskFlow 把焦点切到 B 机，按设备**上键** → B 机 Agent 开始录音；
   松开 → 文字进输入框；**下键**发送。
3. AI 侧看日志确认：A 机 `forwarder.log` 有 `焦点 <B机屏幕名> → 直通 <B机IP> (已发)`；
   B 机线路自检为情况 D。

跨机按键本身不通（不是音频问题）时，看 [CROSS_MACHINE.zh-CN.md](CROSS_MACHINE.zh-CN.md) §5：
屏幕名 ≠ 计算机名是最常见的根因，两端都要 v0.4.7+。

---

## 6. 为什么仓库里同时放两条路（给 AI 的解释）

用户交付的是**方法和代码**，不是某个版本的安装包。所以：

- 路线一依赖的是外部软件（官方 Receptor），本仓库只写教程；
- 路线二是本仓库自包含的源码，`windows/bmachine-receiver/` 整个拷走即可落地；
- **版本号（0.4.7 / 0.4.8）与这两条路线无关**——它们是并存的两种做法，
  用户/AI 按 §1 的规则自选。不要在对话里纠结"要不要发新版"，两条路现在都在仓库里。
