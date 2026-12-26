@echo off
rem Posture AI — universal launcher (Windows).
rem
rem Works from ANY folder: double-click this file, or run it from a command
rem prompt anywhere. It finds Python, creates .venv, installs the lab
rem dependencies, downloads the MediaPipe pose model (the AI), wires the
rem environment, and starts the lab. Nothing else to install by hand.
rem
rem Only prerequisite: Python 3.10+ (https://www.python.org/downloads/).
setlocal EnableDelayedExpansion
cd /d "%~dp0"
set "ROOT=%~dp0"
set "MODEL_URL=https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task"
set "MODEL=%ROOT%models\pose_landmarker_full.task"

rem --- 1) Find Python: existing venv, then the py launcher, then PATH ---
set "PY="
if exist "%ROOT%.venv\Scripts\python.exe" set "PY="%ROOT%.venv\Scripts\python.exe""
if not defined PY (py -3 -c "import sys" >nul 2>&1 && set "PY=py -3")
if not defined PY (python -c "import sys" >nul 2>&1 && set "PY=python")
if not defined PY (
  echo [ERROR] Python 3.10+ was not found.
  echo         Install it from https://www.python.org/downloads/
  echo         and tick "Add python.exe to PATH", then run this file again.
  pause
  exit /b 1
)

rem --- 2) Virtual environment (first run only) ---
if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo Creating virtual environment .venv ...
  %PY% -m venv "%ROOT%.venv" || goto :fail
  set "PY="%ROOT%.venv\Scripts\python.exe""
)

rem --- 3) Dependencies (only when missing) ---
%PY% -c "import posture_ai, mediapipe" >nul 2>&1 || (
  echo Installing dependencies (first run only, a few minutes) ...
  %PY% -m pip install --upgrade pip >nul
  %PY% -m pip install -e ".[lab]" || goto :fail
)

rem --- 4) Pose model: the AI itself (first run only, ~9 MB) ---
if not exist "%MODEL%" (
  echo Downloading pose model (MediaPipe, ~9 MB, first run only) ...
  if not exist "%ROOT%models" mkdir "%ROOT%models"
  powershell -NoProfile -Command "try { Invoke-WebRequest -Uri '%MODEL_URL%' -OutFile '%MODEL%' -UseBasicParsing } catch { exit 1 }" || curl -L "%MODEL_URL%" -o "%MODEL%" || goto :fail
  if not exist "%MODEL%" goto :fail
  for %%F in ("%MODEL%") do if %%~zF LSS 1000000 (
    echo [ERROR] Model download looks incomplete - delete "%MODEL%" and try again.
    goto :fail
  )
)

rem --- 5) Environment: absolute paths, so data always lands in this repo ---
set "POSTURE_AI_POSE_MODEL=%MODEL%"
set "POSTURE_AI_LAB_DB=%ROOT%data\lab\posture_lab.sqlite"

echo Starting the posture lab on http://127.0.0.1:8000 ...
start "" cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8000"
%PY% -m posture_ai.lab.web_ui
goto :eof

:fail
echo [ERROR] Setup failed - see the messages above.
pause
exit /b 1
