<#
    fetch_release.ps1 — 取本仓库「最新 release」的发布包并解压。

    为什么需要它: 只把仓库地址交给 AI 时, AI 不该自己猜版本号、去拼
    releases/download/vX.Y.Z/... 的 URL —— 猜错就下到旧版或 404。
    这个脚本直接问 GitHub "latest release 是哪个", 再把资产取下来。

    用法(Windows PowerShell 5.1+ 自带, 零依赖):
        powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target voice    -Dir D:\AI-Passport
        powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target btrigger -Dir D:\AI-Passport
        powershell -ExecutionPolicy Bypass -File tools\fetch_release.ps1 -Target all      -Dir D:\AI-Passport

    -Target  voice    = 主程序 AI-Passport-Voice-*.zip
             btrigger = B 机助手 AI-Passport-btrigger-*.zip
             all      = 两个都要
    -Dir     解压根目录(不存在会自动创建)

    认证: 匿名调用 GitHub API 限 60 次/小时/IP, 够用。若被限流, 设置环境变量
           GITHUB_TOKEN=<你的 PAT> 再跑即可(公开仓库读 release 不需要 token,
           设了只是提高配额)。
#>
param(
    [ValidateSet('voice', 'btrigger', 'all')][string]$Target = 'all',
    [string]$Dir = (Get-Location).Path,
    [string]$Repo = 'Barrylaiheng/folo-ai-passport-voice-agent'
)

$ErrorActionPreference = 'Stop'
# 关掉 Invoke-WebRequest / Expand-Archive 的进度条: 不关的话会刷几百行,
# AI 读日志时关键信息被埋掉(实测踩过)。
$ProgressPreference = 'SilentlyContinue'

$headers = @{ 'User-Agent' = 'AI-Passport-Setup' }
if ($env:GITHUB_TOKEN) { $headers['Authorization'] = "Bearer $env:GITHUB_TOKEN" }

Write-Host "[1/3] 查询最新 release ..." -ForegroundColor Cyan
$api = "https://api.github.com/repos/$Repo/releases/latest"
try {
    $rel = Invoke-RestMethod -Uri $api -Headers $headers -UseBasicParsing
} catch {
    Write-Host "!! 取 release 失败: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "   备用办法: 打开 https://github.com/$Repo/releases/latest 手动下载。" -ForegroundColor Yellow
    exit 2
}
Write-Host "      最新版本: $($rel.tag_name)  ($($rel.name))"

$want = switch ($Target) {
    'voice'    { @('AI-Passport-Voice') }
    'btrigger' { @('AI-Passport-btrigger') }
    'all'      { @('AI-Passport-Voice', 'AI-Passport-btrigger') }
}

foreach ($w in $want) {
    Write-Host "[2/3] 准备 $w ..." -ForegroundColor Cyan
    $asset = $rel.assets | Where-Object { $_.name -like "$w*.zip" } | Select-Object -First 1
    if (-not $asset) {
        Write-Host "!! 本次 release 里没有 $w 的 zip; 现有资产: $(($rel.assets.name) -join ', ')" -ForegroundColor Yellow
        continue
    }
    $zip = Join-Path $env:TEMP $asset.name
    Write-Host "      下载 $($asset.name) ($([math]::Round($asset.size / 1MB, 1)) MB) ..."
    try {
        Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zip -UseBasicParsing
    } catch {
        Write-Host "!! 下载失败: $($_.Exception.Message)" -ForegroundColor Red
        continue
    }

    Write-Host "[3/3] 解压到 $Dir ..." -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    Expand-Archive -Path $zip -DestinationPath $Dir -Force
    Remove-Item $zip -Force

    # 打印真实落地路径(zip 内还有一层版本号目录)
    $exe = Get-ChildItem -Path $Dir -Recurse -Filter '*.exe' -ErrorAction SilentlyContinue |
           Where-Object { $_.Name -like "$w*" -and $_.DirectoryName -notlike '*_internal*' } |
           Select-Object -First 1
    if ($exe) {
        Write-Host "  [OK] 程序: $($exe.FullName)" -ForegroundColor Green
    } else {
        Write-Host "  (已解压, 未在顶层找到 exe, 请自行查看 $Dir)" -ForegroundColor Yellow
    }
    $guide = Get-ChildItem -Path $Dir -Recurse -Filter '*装机清单*.md' -ErrorAction SilentlyContinue |
             Select-Object -First 1
    if ($guide) {
        Write-Host "  [清单] $($guide.FullName)" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "完成。下一步: 读上面那份《给AI的装机清单.md》, 按它继续。" -ForegroundColor Cyan
