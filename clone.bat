@echo off
rem CLI wrapper: clone.bat "text" --voice my-voice -p ep1 -n hook
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
if not exist "%~dp0.venv\Scripts\python.exe" (
  echo No .venv found. Run setup.bat first.
  exit /b 1
)
"%~dp0.venv\Scripts\python.exe" "%~dp0clone.py" %*
exit /b %ERRORLEVEL%
