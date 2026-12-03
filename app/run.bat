@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo   校园百事通 - 正在启动
echo ================================================
python server.py
if errorlevel 1 (
  echo.
  echo 启动失败：请确认已安装 Python 3.10 以上版本，并在命令行执行 python --version 检查。
)
pause
