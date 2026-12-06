@echo off
chcp 936 >nul
cd /d "%~dp0"
cls
echo ================================================
echo    校园百事通 · 服务管理
echo ================================================
echo    1. 启动项目
echo    2. 停止项目
echo    3. 检查服务状态
echo    0. 退出
echo ================================================
choice /c 1230 /n /m "请选择 [1启动 2停止 3检查 0退出]: "
if errorlevel 4 exit /b 0
if errorlevel 3 goto check
if errorlevel 2 goto stop
if errorlevel 1 goto start
exit /b 0

:start
call "%~dp0start_all.bat"
exit /b 0

:stop
call "%~dp0stop_all.bat" /y
exit /b 0

:check
call "%~dp0check_ports.bat"
pause
exit /b 0
