@echo off
chcp 65001 >nul
title AI Passport · B 机接收器（路线二）一键部署
setlocal
cd /d "%~dp0"
echo ============================================
echo  AI Passport 语音 · B 机自研接收器部署
echo  （路线二：一次安装，开机自启，长期免维护）
echo ============================================
echo.

REM 前置：Python 3.10+（带 launcher）
py -3 --version >nul 2>&1
if errorlevel 1 (
  echo [!] 未找到 Python 3.10+。请先安装 https://www.python.org/downloads/windows/
  echo     安装时勾选 "Add python.exe to PATH" 与 "Python launcher"，然后重跑本脚本。
  pause
  exit /b 1
)

REM 1) 建独立 venv 并装依赖（sounddevice + numpy，均在本目录，不碰 A 机环境）
echo [1/4] 建立独立 Python 环境并安装依赖...
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail

REM 2) 把系统默认录音设备切到 CABLE Output（动态查名，不写死 GUID）
echo [2/4] 设置默认录音设备为 CABLE Output...
".venv\Scripts\python.exe" set_cable_default.py

REM 3) 注册开机自启：往启动文件夹写一个调用本目录 pythonw 的 bat（路径用 %~dp0 动态生成，非写死）
echo [3/4] 注册开机自启...
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
if not exist "%STARTUP%" mkdir "%STARTUP%"
> "%STARTUP%\AI-Passport-B机接收器.bat" (
  echo @echo off
  echo cd /d "%~dp0"
  echo start "" /min "%CD%\.venv\Scripts\pythonw.exe" "%CD%\bmachine_daemon.py"
)
echo       OK: %STARTUP%\AI-Passport-B机接收器.bat

REM 4) 立即启动守护进程（每 3 秒检查 UDP 6980，掉了自动拉起）
echo [4/4] 立即启动守护进程...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='pythonw.exe'\" | Where-Object {$_.CommandLine -like '*bmachine_daemon.py*'} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1
start "" /min "%CD%\.venv\Scripts\pythonw.exe" "%CD%\bmachine_daemon.py"
echo       OK: 守护进程已启动（最小化运行）

echo.
echo ============================================
echo  部署完成！
echo  验证：双击本目录的 check-chain.cmd 做四步自检。
echo       全绿（情况 D）即链路正常。
echo  日常：开机自动运行，无需任何手工操作。
echo  停止：任务管理器结束 pythonw.exe，并删除启动文件夹里的
echo        AI-Passport-B机接收器.bat。
echo ============================================
pause
exit /b 0
:fail
echo [!] 安装失败，请看上方报错。常见原因：无网络（装不了 pip 包）、
echo     Python 版本过低。详见本目录 README.md 与 docs/AUDIO-ROUTES.zh-CN.md。
pause
exit /b 1
