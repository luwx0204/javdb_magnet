@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY_CMD=py"
where py >nul 2>nul
if errorlevel 1 set "PY_CMD=python"

%PY_CMD% --version >nul 2>nul
if errorlevel 1 (
    echo 未检测到 Python，请先安装 Python 3.10 或以上版本：https://www.python.org/downloads/
    echo 安装时请勾选 "Add Python to PATH"。
    echo.
    pause
    exit /b 1
)

%PY_CMD% -c "import curl_cffi, bs4, rich, dotenv, fake_useragent" >nul 2>nul
if errorlevel 1 (
    echo 检测到缺少依赖，正在自动安装（首次运行需要联网）...
    %PY_CMD% -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo 依赖安装失败，请手动运行 install.bat 或检查网络。
        echo.
        pause
        exit /b 1
    )
)

if /i "%~1"=="--monthly" (
    echo 正在啟動 JavDB 月榜磁力工具...
    echo.
    %PY_CMD% run_javdb_magnet.py
    echo.
    pause
    exit /b 0
)

%PY_CMD% start_menu.py %*
echo.
pause
