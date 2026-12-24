@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   3182人动漫语音包 (44K超清中文 + 赛马娘高清) · 一键安装环境
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python！请先安装 Python 3.10 ~ 3.12（安装时勾选 Add Python to PATH）：
    echo https://www.python.org/downloads/
    pause
    exit /b 1
)

echo [1/5] 正在创建独立虚拟环境 .venv ...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
)
if errorlevel 1 (
    echo [错误] 创建虚拟环境失败！
    pause
    exit /b 1
)

echo [2/5] 升级 pip ...
".venv\Scripts\python.exe" -m pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple

echo [3/5] 检测显卡并安装 PyTorch ...
where nvidia-smi >nul 2>nul
if %errorlevel%==0 (
    echo 检测到 NVIDIA 显卡，正在安装 CUDA GPU 加速版 PyTorch（合成更快）...
    ".venv\Scripts\python.exe" -m pip install torch --index-url https://download.pytorch.org/whl/cu124
) else (
    echo 未检测到 NVIDIA 显卡，正在安装 CPU 版 PyTorch（同样可用）...
    ".venv\Scripts\python.exe" -m pip install torch --index-url https://download.pytorch.org/whl/cpu
)

echo [4/5] 安装语音、星夜UI与 44K 超清中文依赖 ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo [5/5] 检查并自动下载 44K 超清中文 BERT 底座 (ModelScope 国内直连免梯子，约 2.4GB，支持断点续传) ...
if not exist "models\bv2_mihoyo_zh\bert\pytorch_model.bin" (
    ".venv\Scripts\python.exe" "download_44k_bert.py"
) else (
    echo [已就绪] 44K 超清中文 BERT 底座已存在，跳过下载！
)

echo.
echo ============================================================
echo   安装完成！以后直接双击「一键启动语音包.bat」即可使用！
echo ============================================================
pause
