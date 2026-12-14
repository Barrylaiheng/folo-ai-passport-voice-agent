# B 机前台窗口采集器 —— 供联调确认各软件真实 title / exe 进程名
# 用法: 运行后 40 秒内依次把光标点进每个软件(微信/QQ/飞书/千问/Kimi/豆包/Trae/WorkBuddy)
#       脚本自动记录每一次前台窗口切换的真实标题 + 进程名, 结束把输出贴回。
# 只读, 不注入按键, 不修改任何文件。

Add-Type @'
using System;
using System.Text;
using System.Runtime.InteropServices;
public class FG {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("kernel32.dll")] public static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);
  [DllImport("kernel32.dll", CharSet=CharSet.Unicode)] public static extern bool QueryFullProcessImageName(IntPtr h, uint flags, StringBuilder s, ref uint n);
  [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr h);
}
'@

function Get-ExeName([uint32]$procId) {
  $h = [FG]::OpenProcess(0x1000, $false, $procId)
  if (-not $h) { return "?" }
  try {
    $sb = New-Object System.Text.StringBuilder 512
    $n = [uint32]512
    if ([FG]::QueryFullProcessImageName($h, 0, $sb, [ref]$n)) {
      return [System.IO.Path]::GetFileName($sb.ToString())
    }
    return "?"
  } finally { [void][FG]::CloseHandle($h) }
}

Write-Output "=== 前台窗口采集开始 (40秒) ==="
Write-Output "现在起依次把光标点进: 微信 / QQ / 飞书 / 千问 / Kimi / 豆包 / Trae / WorkBuddy"
Write-Output "每个软件停留 2 秒以上。格式: 时间 | 窗口标题 | exe进程名"
Write-Output "------------------------------------------------------------"

$last = ""
$deadline = (Get-Date).AddSeconds(40)
while ((Get-Date) -lt $deadline) {
  $h = [FG]::GetForegroundWindow()
  if ($h -ne [IntPtr]::Zero) {
    $sb = New-Object System.Text.StringBuilder 512
    [void][FG]::GetWindowText($h, $sb, 512)
    $title = $sb.ToString()
    $procId = [uint32]0
    [void][FG]::GetWindowThreadProcessId($h, [ref]$procId)
    $exe = Get-ExeName $procId
    if ($title -and ($exe -ne "?")) {
      $line = "$($title) | $($exe)"
      if ($line -ne $last) {
        Write-Output ("[{0:HH:mm:ss}] {1}" -f (Get-Date), $line)
        $last = $line
      }
    }
  }
  Start-Sleep -Milliseconds 300
}
Write-Output "=== 采集结束, 请把以上输出全部贴回 ==="
