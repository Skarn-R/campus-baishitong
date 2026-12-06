@echo off
chcp 936 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo 未找到 .venv，请先执行：py -3.11 -m venv .venv
  pause
  exit /b 1
)

netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "CampusGuide Backend" /D "%~dp0" cmd /k ""%~dp0.venv\Scripts\python.exe" -m uvicorn agent.api:app --host 127.0.0.1 --port 8000"
) else (
  echo 后端已在 8000 端口运行
)

netstat -ano | findstr ":8501" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "CampusGuide Frontend" /D "%~dp0" cmd /k ""%~dp0.venv\Scripts\python.exe" -m streamlit run web/app.py --server.headless true --server.port 8501 --browser.gatherUsageStats false"
) else (
  echo 前端已在 8501 端口运行
)

echo 后端接口：http://127.0.0.1:8000/docs
echo 前端页面：http://127.0.0.1:8501
ping -n 9 127.0.0.1 >nul
call "%~dp0check_ports.bat"
start "" "http://127.0.0.1:8501"
pause
