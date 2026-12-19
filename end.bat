@echo off
rem Stop the campus-guide backend (port 8000) and frontend (port 8501).
rem Kills whatever process listens on those ports, including its child processes.
setlocal
echo [end] stopping backend (8000) and frontend (8501)...
for %%P in (8000 8501) do (
    for /f "tokens=5" %%A in ('netstat -ano ^| findstr /R /C:":%%P .*LISTENING"') do (
        echo [end] port %%P: killing PID %%A
        taskkill /PID %%A /T /F >nul 2>&1
    )
)
echo [end] done.
endlocal
