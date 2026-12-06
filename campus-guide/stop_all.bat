@echo off
chcp 936 >nul
cd /d "%~dp0"
setlocal enabledelayedexpansion

set CONFIRM=Y
if /i not "%~1"=="/y" set /p CONFIRM=确认停止 8000/8501 上的校园百事通服务？(Y/N):
if /i not "%CONFIRM%"=="Y" (
  echo 已取消。
  pause
  exit /b 0
)

set FOUND=0
for %%P in (8000 8501) do (
  set PORT_HIT=0
  set LASTPID=
  for /f "tokens=5" %%A in ('netstat -ano ^| findstr ":%%P" ^| findstr "LISTENING"') do (
    set PID=%%A
    if not "!PID!"=="!LASTPID!" (
      set LASTPID=!PID!
      echo 端口 %%P：结束进程 !PID!
      taskkill /PID !PID! /F >nul 2>&1
      if errorlevel 1 (
        echo   失败：无法结束 PID !PID!
      ) else (
        echo   已结束
        set PORT_HIT=1
        set FOUND=1
      )
    )
  )
  if !PORT_HIT!==0 echo 端口 %%P：没有监听进程
)

if !FOUND!==0 (
  echo 没有发现运行中的校园百事通服务。
) else (
  echo 已停止。
)
pause
endlocal
