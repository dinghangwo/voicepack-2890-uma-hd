@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo 还没安装运行环境，请先双击运行「一键安装环境.bat」！
    pause
    exit /b 1
)

start "" ".venv\Scripts\pythonw.exe" "试听与合成工具.py"
