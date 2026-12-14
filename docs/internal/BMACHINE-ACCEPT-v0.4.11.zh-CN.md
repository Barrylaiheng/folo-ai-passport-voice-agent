# B 机 v0.4.11 验收清单（点微信/QQ/豆包不再跳 WorkBuddy）

> 这是**未发布的测试包**，只为验证本次修复。验收通过后才会重建正式包、更新资料库并发版。
> 装包前先把 B 机上旧的 v0.4.10 完全退出（托盘图标右键 → 退出），再解压安装 v0.4.11。

## 这次到底修了什么（一句话）

A 机早就跑通，B 机之前"点微信/QQ 却跳去 WorkBuddy"——不是键设错了，是 B 机查找表
漏装了微信/豆包、又认不出 QQ 的新进程名 `QQ.exe`。v0.4.11 把查找表补齐、认出 QQ、
并让每个软件按自己的键收音。**前端界面一个字没改**（你验收过的托盘还是那样）。

## 怎么装

1. 拿到 `AI-Passport-btrigger-v0.4.11.zip`（B 机专用包，只含触发助手）。
2. 解压到任意目录 → 进顶层 `AI-Passport-btrigger-v0.4.11/`。
3. 右键管理员运行 `setup-bmachine.cmd`（放行防火墙 + 注册开机自启）。
4. 托盘出现图标即启动成功。**确认托盘显示的版本/行为是新的**——旧的 v0.4.10 要先退出干净。

## 必测 4 条（这次修复的重点）

对着设备按住说话，看"话打到"哪个软件、那个软件有没有真的开始收音：

| # | 前台软件 | 期望结果 | 之前（坏）的结果 |
|---|---|---|---|
| 1 | **微信** | 微信开始收音，托盘显示"话打到 → 微信" | 跳去 WorkBuddy |
| 2 | **QQ** | QQ 开始收音 | 跳去 WorkBuddy |
| 3 | **豆包** | 豆包开始收音 | （同微信，没进查找表） |
| 4 | **飞书/千问/Kimi** | 按住开始、松开结束（成对，键不卡住） | 本来就是好的 |

判定标准：**软件自己进入录音状态**才算过（输入框出现语音波形/正在聆听），
光是"托盘显示了名字"不算——那是界面，不是功能。

## 顺带过一遍另外 5 个（上次没真机验，别跳过）

飞书、千问、Kimi、WorkBuddy、Trae——代码上推断没问题，但**推断不等于真机通过**。
每个点一下，确认收音落到自己身上、不串到别的软件。

## 出问题就抓这个（贴回日志，别自己猜）

在 B 机打开 PowerShell，粘贴运行下面这段，然后**依次把光标点进每个软件、对着设备说话**，
40 秒后把全部输出贴回：

```powershell
# 只读采集：记录每次前台窗口切换的真实标题 + 进程名，同时盯 btrigger 日志里的按键注入
$log = Join-Path (Get-Location) "btrigger.log"
Write-Output "=== 前台采集开始 (40秒) ==="
Write-Output "现在起依次点进 微信/QQ/飞书/千问/Kimi/豆包/Trae/WorkBuddy，每个停留2秒并对设备说话"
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

抓回后重点看日志里是不是还有 `注入 ctrl+d ... 找回 'WorkBuddy'`——那句话只要还在，
就说明跑的还是旧包或没装干净；v0.4.11 应该是"前台微信 → 注入 ctrl+win"之类。
