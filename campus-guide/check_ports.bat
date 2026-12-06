@echo off
chcp 936 >nul
cd /d "%~dp0"
setlocal enabledelayedexpansion

set BACKEND=0
set FRONTEND=0
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if not errorlevel 1 set BACKEND=1
netstat -ano | findstr ":8501" | findstr "LISTENING" >nul
if not errorlevel 1 set FRONTEND=1

if !BACKEND!==1 (echo 后端 8000：运行中) else (echo 后端 8000：未运行)
if !FRONTEND!==1 (echo 前端 8501：运行中) else (echo 前端 8501：未运行)

set BACKEND_HEALTH=不可用
if !BACKEND!==1 (
  for /f %%A in ('curl -s -o nul -w "%%{http_code}" http://127.0.0.1:8000/api/health 2^>nul') do set BACKEND_HEALTH=%%A
)
set FRONTEND_HEALTH=不可用
if !FRONTEND!==1 (
  for /f %%A in ('curl -s http://127.0.0.1:8501/_stcore/health 2^>nul') do set FRONTEND_HEALTH=%%A
)
echo 后端健康：!BACKEND_HEALTH!
echo 前端健康：!FRONTEND_HEALTH!

if !BACKEND!==1 if !FRONTEND!==1 (
  echo 服务检查通过。
  exit /b 0
)
echo 服务未完全启动，请查看后端/前端窗口的报错。
exit /b 1
