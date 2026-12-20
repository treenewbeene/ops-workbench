@echo off
rem Start the mock SSH server and the backend, then open the browser.
rem Keep both windows open. Press Ctrl+C in a window to stop that service.
cd /d "%~dp0"

start "Mock SSH Server" cmd /k "cd backend && .venv\Scripts\python mock_ssh_server.py"
start "Ops Workbench Backend" cmd /k "cd backend && .venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000"

rem Give the backend a moment before opening the page
timeout /t 3 /nobreak >nul
start "" http://127.0.0.1:8000
