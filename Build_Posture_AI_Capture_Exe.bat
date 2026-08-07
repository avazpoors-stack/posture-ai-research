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

REM Explicitly bundle Tcl/Tk data. This is needed for some uv-managed Python installations.
for /f "usebackq delims=" %%I in (`python -c "import sys; from pathlib import Path; print(next((Path(sys.base_prefix) / 'tcl').glob('tcl*')))"`) do set "TCL_SRC=%%I"
for /f "usebackq delims=" %%I in (`python -c "import sys; from pathlib import Path; print(next((Path(sys.base_prefix) / 'tcl').glob('tk*')))"`) do set "TK_SRC=%%I"

if not exist "%TCL_SRC%" (
  echo [ERROR] Tcl data was not found in this Python installation.
  goto :error
)
if not exist "%TK_SRC%" (
  echo [ERROR] Tk data was not found in this Python installation.
  goto :error
)

rmdir /s /q build 2>nul
rmdir /s /q local_release 2>nul
python -m PyInstaller --noconfirm --clean --windowed --name "Posture AI Capture Intake" --paths src --add-data "%TCL_SRC%;_tcl_data" --add-data "%TK_SRC%;_tk_data" --distpath local_release --workpath build tools\capture_intake_entry.py
if errorlevel 1 goto :error

echo.
echo [DONE] EXE created:
echo %CD%\local_release\Posture AI Capture Intake\Posture AI Capture Intake.exe
pause
exit /b 0

:error
echo.
echo [ERROR] Build failed. Use Run_Posture_AI_Capture_Python.bat as a temporary fallback, then send this window's text to the project assistant.
pause
exit /b 1
