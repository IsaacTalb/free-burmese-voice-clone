@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [!] No .venv found - run setup.bat first ^(one-time install^).
  pause
  exit /b 1
)
echo Starting Voice Clone UI at http://127.0.0.1:7860 ...
".venv\Scripts\python.exe" "server.py"
if errorlevel 1 pause
