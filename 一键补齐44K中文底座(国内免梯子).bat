@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "download_44k_bert.py"
) else (
    python "download_44k_bert.py"
)
pause
