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

echo 正在安装依赖...
%PY_CMD% -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo 安装失败，请检查网络或尝试更换 pip 源。
) else (
    echo.
    echo 安装完成！现在可以双击 start.bat 使用。
)
echo.
pause
