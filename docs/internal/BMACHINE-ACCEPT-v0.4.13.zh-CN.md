# B 机 v0.4.13 验收清单（修千问/Kimi 真人按进录音、程序按不进）

> 这是**测试包**，只为验证本次修复。v0.4.12 已把崩溃修好（豆包/飞书/千问/Kimi 不再弹框），
> 但千问、Kimi 两个"键发出去了、软件不进录音"。v0.4.13 修的就是这两个。
> 装包前先把 B 机上 v0.4.12 **完全退出**（托盘图标右键 → 退出），再解压安装 v0.4.13。

## 这次到底修了什么（一句话）

千问、Kimi 的真人按键能被软件识别，但程序一直用的那种"模拟按键"（keybd_event）它俩不认。
v0.4.13 给这两个换成**屏幕键盘同款"模拟按键"（SendInput 扫描码）**——真人怎么按，程序就怎么按。
**已通过的 6 个（微信/QQ/豆包/飞书/WorkBuddy/Trae）用的按键方式一个字没动，前端界面也没改。**

## 怎么装

1. 拿到 `AI-Passport-btrigger-v0.4.13.zip`（B 机专用包，只含触发助手）。
2. 解压到新目录 → 进顶层 `AI-Passport-btrigger-v0.4.13/`。
3. 右键管理员运行 `setup-bmachine.cmd`（放行防火墙 + 注册开机自启）。
4. 托盘出现图标即启动成功。**先确认旧的 v0.4.12 已退出干净**，否则端口 33334 被占、新实例起不来。

## 必测：这次修的 2 个（判定看软件"真的进录音"）

对着设备按住说话，看软件有没有**真的开始收音**（出现录音/聆听状态），托盘显示对应软件名：

| # | 前台软件 | 期望结果 | v0.4.12（坏）的结果 |
|---|---|---|---|
| 1 | **千问** | 千问**开始录音**（Ctrl+F11，按下即录），托盘显示"话打到 → 千问" | 键发出去了，千问不进录音 |
| 2 | **Kimi** | Kimi **进入语音输入**（Ctrl+F10），托盘显示"话打到 → Kimi" | 键发出去了，Kimi 不进录音 |

**判定标准**：软件自己进入录音状态才算过。日志里写"注入成功"**不算数**——上次就是注入成功但软件不收。

## 回归：已通过的 6 个（确认没被改坏）

微信、QQ、豆包、飞书、WorkBuddy、Trae 各点一遍，确认还是能正常收音。
本次只给千问/Kimi 换通道、这 6 个的按键方式一个字没动，理论上不会坏，但**推断不等于真机通过**，顺手过一遍。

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
- 好：千问/Kimi 的注入行带 `sendinput` 字样，如 `注入 ctrl+f11 (sendinput, ...)`；**没有** `[err] 注入异常`；进程没重启。
- 坏：千问/Kimi 那两行还是 `keybd`（说明跑的还是旧包/没装干净），或出现 `[err]`、日志断档——把那条贴回来。
