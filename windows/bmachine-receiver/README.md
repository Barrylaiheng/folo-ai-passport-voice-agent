# B 机自研 VBAN 接收器（音频落地 · 路线二）

> 这是**两条音频落地路线里的路线二**。路线一（官方 VBAN Receptor）见
> [docs/AUDIO-ROUTES.zh-CN.md](../../docs/AUDIO-ROUTES.zh-CN.md)。
> 两条路解决同一个问题：把 A 机推过来的 UDP 6980 音频，送进 B 机的虚拟声卡，
> 让 B 机的 WorkBuddy/Trae 能录到声音。**二选一即可，不要同时开。**

## 它解决什么

路线一（官方 Receptor）能用，但每次开机都要手工重新填 IP、点激活，长期用很烦。
本目录这套自研接收器做到：**装一次，开机自启，UDP 6980 掉线每 3 秒自动拉起**，
装好之后长期不用管。已在联调机上连续稳定运行一个月以上。

## 文件构成（自包含，不依赖仓库其他目录）

| 文件 | 作用 |
|------|------|
| `vban_receiver.py` | 按 VBAN 标准协议解析包头 → 写 CABLE Input。音频参数从包头读，不写死 |
| `bmachine_daemon.py` | 守护进程：设默认录音设备 + 每 3 秒看 6980 在不在，不在就拉起接收器 |
| `check_chain.py` | 四步自检：端口 / 包在不在涨 / 默认设备 / 有没有电平 |
| `set_cable_default.py` | 调 `set-cable-default.ps1` 把默认录音设备设成 CABLE Output |
| `set-cable-default.ps1` + `audio_types.cs` | 动态查名设默认设备（不写死 GUID，换机可用） |
| `requirements.txt` | sounddevice + numpy（独立 venv，不碰 A 机环境） |
| `setup-receiver.cmd` | 一键部署：建 venv、装依赖、设设备、注册自启、立即启动 |
| `check-chain.cmd` | 双击做四步自检 |

## 部署（终端用户 / AI 助手照做）

**前提**：B 机已装 VB-CABLE 虚拟声卡（<https://vb-audio.com/Cable/>，装完重启），
且已装 Python 3.10+（含 launcher）。VB-CABLE 是闭源第三方软件，本仓库不捆绑。

1. 把本目录 `windows/bmachine-receiver/` 整个拷到 B 机任意位置（路径可含中文）。
2. **右键 `setup-receiver.cmd` → 以管理员身份运行**（其实本脚本不强制管理员，
   但设默认设备可能需要，建议管理员跑）。它会自动建 venv、装依赖、设设备、注册自启、立即启动。
3. 双击 `check-chain.cmd`，看到 **情况 D：全链路正常** 即完成。
4. B 机前台打开 WorkBuddy 或 Trae 即可，A 机照常跟随 DeskFlow 焦点。

**AI 助手注意**：启动 bat 的路径用 `%~dp0` / `%CD%` 动态生成，不要写死
`C:\Users\xxx\...`；不要去动 A 机的 `windows/` 环境，两套 venv 是分开的。

## 验收 / 排障

`check-chain.cmd` 的四种结论及处理，直接看 `check_chain.py` 末尾的打印，或
[docs/AUDIO-ROUTES.zh-CN.md](../../docs/AUDIO-ROUTES.zh-CN.md) §4。
日志：`daemon.log` / `receiver.log`（与本文件同目录）。

## 与原交付包的差异（可追溯到审计）

- 核心三个 py（`vban_receiver.py` / `bmachine_daemon.py` / `check_chain.py`）
  逻辑原样并入，md5 与联调机交付一致，未改一行。
- `requirements.txt`：补了原包漏写的 `numpy`（`check_chain.py` 读电平要用）。
- `setup-receiver.cmd`：替代原联调机上写死 `C:\Users\EDY\...` 的启动 bat，
  改为运行时动态生成路径，换任何机器都能用。
- `bmachine_daemon.py` 顶部 docstring 里的文档路径改指向本目录 README
  （原指向一个不存在的 `docs/B_MACHINE_SETUP.zh-CN.md`）。
