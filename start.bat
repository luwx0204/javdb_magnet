@echo off
chcp 65001 >nul
cd /d "%~dp0"

if /i "%~1"=="--monthly" (
    echo 正在啟動 JavDB 月榜磁力工具...
    echo.
    py run_javdb_magnet.py
    pause
    exit /b 0
)

set "INPUT_FILE=%~1"
if not defined INPUT_FILE (
    for /f "usebackq delims=" %%F in (`powershell -NoProfile -STA -Command "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.OpenFileDialog; $d.Title = '选择番号清单文件'; $d.Filter = '文本文件 (*.txt)|*.txt|所有文件 (*.*)|*.*'; $d.InitialDirectory = (Get-Location).Path; if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Write-Output $d.FileName }"`) do set "INPUT_FILE=%%F"
)

if not defined INPUT_FILE (
    echo 未选择文件，已取消。
    pause
    exit /b 0
)

if not exist "%INPUT_FILE%" (
    echo 找不到文件: %INPUT_FILE%
    pause
    exit /b 1
)

set "PY_CMD=py"
where py >nul 2>nul
if errorlevel 1 set "PY_CMD=python"

set "JAVDB_CLI="
if exist "..\tools\javdb-cli\javdb.exe" set "JAVDB_CLI=..\tools\javdb-cli\javdb.exe"
if exist "tools\javdb-cli\javdb.exe" set "JAVDB_CLI=tools\javdb-cli\javdb.exe"

echo 已选择文件: %INPUT_FILE%
echo 正在查询番号磁力（字幕优先），请稍候...
echo.

if defined JAVDB_CLI (
    %PY_CMD% batch_subtitle_magnets.py "%INPUT_FILE%" --javdb-cli "%JAVDB_CLI%"
) else (
    %PY_CMD% batch_subtitle_magnets.py "%INPUT_FILE%"
)

echo.
echo 查询完成，结果已保存到 magnet 文件夹。
pause
