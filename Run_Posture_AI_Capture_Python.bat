@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Posture AI Capture Intake - Python Mode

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
python -m pip install -e ".[dev]"
if errorlevel 1 goto :error
python -m posture_ai.ui.capture_intake
exit /b 0

:error
echo [ERROR] Setup failed. Copy this window's text and send it to the project assistant.
pause
exit /b 1
