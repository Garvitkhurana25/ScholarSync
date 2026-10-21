@echo off
setlocal
REM ============================================================
REM  ScholarSync - start backend (Django) and frontend (Vite)
REM
REM  Double-click this file, or run it from any terminal.
REM  It opens two labeled windows (one per server). Once the
REM  frontend window prints a localhost URL, open it in your
REM  browser. Press Ctrl+C inside a window to stop that server.
REM ============================================================

REM  %~dp0 = this file's folder (the project root), with trailing backslash.
set "ROOT=%~dp0"

echo [1/2] Starting Django backend on http://127.0.0.1:8000 ...
start "ScholarSync Backend" /d "%ROOT%" cmd /k "venv\Scripts\python.exe manage.py migrate && venv\Scripts\python.exe manage.py runserver"

echo [2/2] Starting Vite frontend on http://localhost:5173 ...
start "ScholarSync Frontend" /d "%ROOT%frontend" cmd /k "npm run dev"

echo.
echo Done - two windows opened. Open http://localhost:5173 in your browser.
endlocal
