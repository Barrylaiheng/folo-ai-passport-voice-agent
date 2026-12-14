# B 机 v0.4.12 验收清单（修 v0.4.11 的崩溃：豆包/飞书/千问/Kimi 一按就弹框）

> 这是**测试包**，只为验证本次修复。上一版 v0.4.11 微信/QQ 已通过、但这 4 个一键就崩，v0.4.12 修的就是这个崩溃。
> 装包前先把 B 机上 v0.4.11 **完全退出**（托盘图标右键 → 退出），再解压安装 v0.4.12。

## 这次到底修了什么（一句话）

v0.4.11 里微信/QQ 能收音，是因为它们的键（`ctrl+win`/`win+alt`）恰好在程序的"键位表"里；
豆包（`space`）、飞书（`right-alt`）、千问（`ctrl+f11`）、Kimi（`ctrl+f10`）这 4 个键不在表里，
程序一查就报错、整个助手崩掉弹框、托盘消失。v0.4.12 把这 4 个键补进表（用 A 机已验证的相同键位），
并加了兜底：以后就算再遇到不认识的键，也只记一条日志、不再弹框崩溃。
**微信/QQ 已通过的键位一个字没动，前端界面也没改。**

## 怎么装

1. 拿到 `AI-Passport-btrigger-v0.4.12.zip`（B 机专用包，只含触发助手）。
2. 解压到新目录 → 进顶层 `AI-Passport-btrigger-v0.4.12/`。
3. 右键管理员运行 `setup-bmachine.cmd`（放行防火墙 + 注册开机自启）。
4. 托盘出现图标即启动成功。**先确认旧的 v0.4.11 已退出干净**，否则端口 33334 被占、新实例起不来。

## 必测：上次崩溃的 4 个（这次修复的重点）

对着设备按住说话，看软件有没有真的开始收音，以及**助手有没有弹报错框、托盘有没有消失**：

| # | 前台软件 | 期望结果 | v0.4.11（坏）的结果 |
|---|---|---|---|
| 1 | **豆包** | 豆包开始收音（空格键），无报错框 | 一按弹框、托盘消失 |
| 2 | **飞书** | 飞书按住开始、松开结束（right-alt），无报错框 | 一按弹框、托盘消失 |
| 3 | **千问** | 千问按住开始、松开结束（ctrl+f11），无报错框 | 一按弹框、托盘消失 |
| 4 | **Kimi** | Kimi 按住开始、松开结束（ctrl+f10），无报错框 | 一按弹框、托盘消失 |

**判定标准**：软件自己进入录音状态才算过；并且全程**不弹报错框、托盘图标一直在**。

## 回归：上次已通过的 4 个（确认没被改坏）

微信、QQ、WorkBuddy、Trae 各点一遍，确认还是能正常收音——本次"只增不改"键表，
这 4 个的键位定义一个没动，理论上不会坏，但**推断不等于真机通过**，顺手过一遍。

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

抓回后看日志：
- 好：`前台豆包 → 注入 space`、`前台千问 → 注入 ctrl+f11` 之类，且**没有** `[err] 注入异常`、进程没重启。
- 坏：出现 `[err] 注入异常的键名` 或日志断档/时间戳跳跃（说明还崩）——把那条贴回来。
