# B 机 v0.4.15 验收清单（Kimi 手势改回 hold：千问 tap / Kimi hold）

> 这是**测试包**，只为验证本次修复。事件簿 §38 真机结果：**千问已通过**（v0.4.14 修好），
> **Kimi 仍不进** —— 两家手势语义相反：千问是 tap（点一下开/停），Kimi 是 hold（按住录音、松手停）。
> v0.4.14 把两者一刀切 tap，只修对千问；v0.4.15 **只改 Kimi 一支**，把它的手法改回
> A 机同款 attach + 聚焦 + 30ms 节奏的 **hold**。千问与其余 6 个软件冻结不动。
> 装包前先把 B 机上 v0.4.14 **完全退出**（托盘图标右键 → 退出），再解压安装 v0.4.15。

## 这次到底修了什么（一句话）

**只动 Kimi**：从"点一下开/再点一下停"（tap）改回"**按住说话、松开停止**"（hold），
同时保留 A 机那套治本手法（注入前 attach 交互桌面 + 把光标聚焦进输入框 + 30ms 真人打字节奏）。
**键值（Ctrl+F10）、注入通道（SendInput）、千问分支、其余 6 个软件、前端界面/托盘/勾选菜单一个字没动。**

## 怎么装

1. 拿到 `AI-Passport-btrigger-v0.4.15.zip`（B 机专用包，只含触发助手）。
2. 解压到新目录 → 进顶层 `AI-Passport-btrigger-v0.4.15/`。
3. 右键管理员运行 `setup-bmachine.cmd`（放行防火墙 + 注册开机自启）。
4. 托盘出现图标即启动成功。**先确认旧的 v0.4.14 已退出干净**，否则端口 33334 被占、新实例起不来。

## 必测：这次修的 1 个（判定看软件"真的进录音"）

对着设备**按住说话**，看 Kimi 有没有**真的开始收音**（出现录音/聆听状态），松手后停止：

| # | 前台软件 | 用户配合动作 | 期望结果 | v0.4.14（坏）的结果 |
|---|---|---|---|---|
| 1 | **Kimi** | **按住说话，松手停止**（不是点一下！） | Kimi **进入语音输入并持续收音**，松手出字，托盘显示"话打到 → Kimi" | 走 tap 手法，不进录音 |

**判定标准**：Kimi 自己进入录音状态、松手后停才算过。日志里写"注入成功"**不算数**——必须看软件真的进录音。

⚠️ **关键动作变更**：v0.4.14 的 Kimi 是"点一下开、再点一下停"；v0.4.15 起改回
"**按住说话、松开停止**"（和 A 机、和你真人手动按 Kimi 的方式一致）。验收时别再按老方式点按。

## 回归：千问已过，必须确认没被带坏

千问 Ctrl+F11 在 v0.4.14 已真机通过，v0.4.15 **冻结未改**：对着千问"点一下开、再点一下停"，
确认还是能正常收音（日志仍走 `agent_tap`）。这是本版的硬门槛——若千问被带坏立即停测回报。

## 回归：已通过的 6 个（确认没被改坏）

微信、QQ、豆包、飞书、WorkBuddy、Trae 各点一遍，确认还是能正常收音。
本次只改 Kimi 的触发手势，这 6 个的键值/通道/手法一个字没动。

## 顺带补一项（§38.4 欠的对照证据）

事件簿 §38 的 Kimi 结论来自用户真人实测 + B 机日志，**还欠 A 机现场日志**。
如方便，在 A 机上对着 Kimi 按住说话一次，把 `forwarder.log` 最后 40 行贴回，
确认 A 机 Kimi 走的是 hold（按住保持）+ 30ms 节奏。不作验收阻塞项。

## 出问题就抓这个（贴回日志，别自己猜）

在 B 机打开 PowerShell，粘贴运行下面这段，然后**依次把光标点进每个软件、对着设备说话**，
40 秒后把全部输出贴回：

```powershell
# 只读采集：记录每次前台窗口切换的真实标题 + 进程名，同时盯 btrigger 日志里的按键注入
$log = Join-Path (Get-Location) "btrigger.log"
Write-Output "=== 前台采集开始 (40秒) ==="
Write-Output "现在起依次点进 千问/Kimi/微信/QQ/飞书/豆包/Trae/WorkBuddy，每个停留2秒并对设备说话"
Add-Type @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public class FGC {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint a, bool i, uint pid);
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] public static extern bool QueryFullProcessImageName(IntPtr h, uint f, StringBuilder s, ref uint n);
  [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
}
'@
function Exe([uint32]$id){
  $h=[FGC]::OpenProcess(0x1000,$false,$id); if(-not $h){return "?"}
  try{$s=New-Object System.Text.StringBuilder 512;$n=[uint32]512
    if([FGC]::QueryFullProcessImageName($h,0,$s,[ref]$n)){return [IO.Path]::GetFileName($s.ToString())};return "?"
  }finally{[void][FGC]::CloseHandle($h)}
}
$last=""
$end=(Get-Date).AddSeconds(40)
while((Get-Date)-lt $end){
  $h=[FGC]::GetForegroundWindow()
  if($h -ne [IntPtr]::Zero){
    $s=New-Object System.Text.StringBuilder 512;[void][FGC]::GetWindowText($h,$s,512)
    $id=[uint32]0;[void][FGC]::GetWindowThreadProcessId($h,[ref]$id)
    $line="$($s.ToString()) | $(Exe $id)"
    if($s.ToString() -and $line -ne $last){Write-Output ("[{0:HH:mm:ss}] {1}" -f (Get-Date),$line);$last=$line}
  }
  Start-Sleep -Milliseconds 300
}
Write-Output "=== 采集结束。再把 btrigger.log 最后80行一起贴回 ==="
if(Test-Path $log){ Get-Content $log -Tail 80 }
```

抓回后看日志：
- 好：Kimi 注入行带 `agent_hold` + `按住保持开录` + `真人节奏30ms`（开录）、
  `抬起(agent_hold, sendinput, 真人节奏30ms, ...)`（停录），如
  `注入 ctrl+f10 (agent_hold, sendinput, 真人节奏30ms, 按住保持开录, ...)`；
  千问仍带 `agent_tap` + `真人节奏30/80/30`；**没有** `[err] 注入异常`；进程没重启。
- 坏：Kimi 还是 `agent_tap` 字样（说明跑的还是旧包/没装干净），或出现 `[err]`、日志断档——把那条贴回来。

## 万一仍不进（下一步预案）

若 v0.4.15 的"带节奏 hold"仍不进 Kimi，说明 Kimi 的语音键对合成键的语义要求还有别的门道
（如必须真键的扫描码/上屏时序），届时再据日志单独评估。千问已证明通道和软件都没问题，
**不会再盲目换通道或让 B 机盲测改键**。
