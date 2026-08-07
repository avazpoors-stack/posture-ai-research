@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Build Posture AI Capture Intake

where py >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3.10+ was not found. Install Python and enable Add Python to PATH.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [SETUP] Creating local Python environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -e ".[desktop]"
if errorlevel 1 goto :error

rmdir /s /q build 2>nul
rmdir /s /q local_release 2>nul
python -m PyInstaller --noconfirm --clean --windowed --name "Posture AI Capture Intake" --paths src --distpath local_release --workpath build tools\capture_intake_entry.py
if errorlevel 1 goto :error

echo.
echo [DONE] EXE created:
echo %CD%\local_release\Posture AI Capture Intake\Posture AI Capture Intake.exe
pause
exit /b 0

:error
echo.
echo [ERROR] Build failed. Copy this window's text and send it to the project assistant.
pause
exit /b 1
