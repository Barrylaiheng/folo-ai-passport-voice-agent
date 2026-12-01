@echo off
chcp 65001 >nul
title AI Passport · B 机语音链路自检
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [!] 尚未部署，请先运行 setup-receiver.cmd。
  pause
  exit /b 1
)
".venv\Scripts\python.exe" check_chain.py
echo.
pause
