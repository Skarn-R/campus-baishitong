@echo off
rem Start the campus-guide backend (http://127.0.0.1:8000) and frontend (http://127.0.0.1:8501).
rem Any running backend or frontend is stopped first by end.bat.
setlocal
cd /d "%~dp0"
set "ROOT=%~dp0campus-guide"
set "PY=%ROOT%\.venv\Scripts\python.exe"

if not exist "%PY%" (
    echo [start] virtualenv not found: %PY%
    echo [start] create it first: see AGENTS.md
    exit /b 1
)

call "%~dp0end.bat"

echo [start] backend  http://127.0.0.1:8000
start "campus-backend" /D "%ROOT%" cmd /c ""%PY%" -u -m uvicorn agent.api:app --host 127.0.0.1 --port 8000"

echo [start] frontend http://127.0.0.1:8501
start "campus-frontend" /D "%ROOT%" cmd /c "set API_BASE_URL=http://127.0.0.1:8000&& "%PY%" -u -m streamlit run web/app.py --server.headless true --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false"

echo [start] launched. Close the "campus-backend" / "campus-frontend" windows or run end.bat to stop.
endlocal
