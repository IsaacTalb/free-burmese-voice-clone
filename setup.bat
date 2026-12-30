@echo off
rem One-time installer for free-burmese-voice-clone (Windows + NVIDIA GPU, Python 3.12).
setlocal
cd /d "%~dp0"

set "PY="
py -3.12 --version >nul 2>nul
if %errorlevel% equ 0 set "PY=py -3.12"
if defined PY goto :have_python
python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)" >nul 2>nul
if %errorlevel% neq 0 goto :no_python
set "PY=python"

:have_python
echo [1/4] Creating virtual environment .venv ...
%PY% -m venv .venv
if %errorlevel% neq 0 goto :failed

echo [2/4] Upgrading pip ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if %errorlevel% neq 0 goto :failed

echo [3/4] Installing packages - torch CUDA 12.8 + requirements, several GB, may take a while ...
".venv\Scripts\python.exe" -m pip install --extra-index-url https://download.pytorch.org/whl/cu128 -r requirements.txt
if %errorlevel% neq 0 goto :failed

echo [4/4] Downloading VoxCPM2 model - about 5 GB - into models\VoxCPM2 ...
".venv\Scripts\python.exe" download_model.py
if %errorlevel% neq 0 goto :failed

echo.
echo Setup complete. Start the app with start-ui.bat
pause
exit /b 0

:no_python
echo Python 3.12 was not found.
echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
echo then run setup.bat again.
pause
exit /b 1

:failed
echo.
echo Setup failed. Read the messages above, fix the problem, then run setup.bat again.
pause
exit /b 1
