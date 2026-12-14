# B 机 v0.4.14 验收清单（千问/Kimi 改 A 机同款真人节奏手法）

> 这是**测试包**，只为验证本次修复。v0.4.13 已确认 SendInput 通道生效，但千问/Kimi
> **仍不进录音**。事件簿 §35 定位到真根因不是通道、不是过滤，而是**发键手法**：
> 同一版本的 A 机用"真人节奏点按"能录，B 机用"按住 5 秒"不行。v0.4.14 把 A 机的手法搬过来。
> 装包前先把 B 机上 v0.4.13 **完全退出**（托盘图标右键 → 退出），再解压安装 v0.4.14。

## 这次到底修了什么（一句话）

A 机触发千问/Kimi 是"**点一下开录、再点一下停**"（点按，带真人打字节奏 30/80/30ms，
注入前先把光标聚焦到输入框）；B 机旧版是"**按住键 5 秒**"。软件只认前者。v0.4.14 把 B 机
千问/Kimi 的触发改成和 A 机一模一样的手法。**键值（Ctrl+F11 / Ctrl+F10）、注入通道
（SendInput）、已通过的 6 个软件、前端界面/托盘/勾选菜单一个字没动。**

## 怎么装

1. 拿到 `AI-Passport-btrigger-v0.4.14.zip`（B 机专用包，只含触发助手）。
2. 解压到新目录 → 进顶层 `AI-Passport-btrigger-v0.4.14/`。
3. 右键管理员运行 `setup-bmachine.cmd`（放行防火墙 + 注册开机自启）。
4. 托盘出现图标即启动成功。**先确认旧的 v0.4.13 已退出干净**，否则端口 33334 被占、新实例起不来。

## 必测：这次修的 2 个（判定看软件"真的进录音"）

对着设备按住说话，看软件有没有**真的开始收音**（出现录音/聆听状态），托盘显示对应软件名：

| # | 前台软件 | 期望结果 | v0.4.13（坏）的结果 |
|---|---|---|---|
| 1 | **千问** | 千问**开始录音**（Ctrl+F11，点一下即录），托盘显示"话打到 → 千问" | 通道已生效，仍不进录音 |
| 2 | **Kimi** | Kimi **进入语音输入**（Ctrl+F10，点一下开/再点一下停），托盘显示"话打到 → Kimi" | 通道已生效，仍不进录音 |

**判定标准**：软件自己进入录音状态才算过。日志里写"注入成功"**不算数**——必须看软件真的进录音。

## 回归：已通过的 6 个（确认没被改坏）

微信、QQ、豆包、飞书、WorkBuddy、Trae 各点一遍，确认还是能正常收音。
本次只改千问/Kimi 的触发手法，这 6 个的键值/通道/手势一个字没动。

## 顺带补一项（§35.6 欠的对照证据）

事件簿 §35 的结论是"A 机源码 + 用户实测 + B 机日志"三方印证，**还欠 A 机现场日志**。
如方便，在 A 机上对着千问/Kimi 各说一次话，把 `forwarder.log` 最后 40 行贴回，
确认 A 机的注入时序确实是 `agent_tap` 那种 30/80/30 节奏（便于最终闭环）。不作验收阻塞项。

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
- 好：千问/Kimi 的注入行带 `agent_tap` + `真人节奏30/80/30` 字样，
  如 `注入 ctrl+f11 (agent_tap, sendinput, 真人节奏30/80/30, ...)`；**没有** `[err] 注入异常`；进程没重启。
- 坏：还是 `sendinput`/`keybd` 旧字样（说明跑的还是旧包/没装干净），或出现 `[err]`、日志断档——把那条贴回来。

## 万一仍不进（下一步预案）

若 v0.4.14 的 A 机同款手法仍不进录音，说明搜狗/Electron 全局钩子过滤一切键盘注入事件
（真人真键与合成键的分界）。下一步只能**放弃键盘模拟、走 UIAutomation 直接点软件的录音按钮**，
这是另一条路线，到时另行评估出包——不会再盲目换通道或改手法。
