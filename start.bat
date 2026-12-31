@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY_CMD=py"
where py >nul 2>nul
if errorlevel 1 set "PY_CMD=python"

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
