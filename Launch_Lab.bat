@echo off
rem Posture AI — launch the local posture lab (Persian web UI).
rem Requires the install steps in README.md: python -m pip install -e ".[dev,lab]"
rem HEIC/HEIF phone photos need pillow-heif, which is a core dependency (installed above).
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
  set "PY=.venv\Scripts\python.exe"
) else (
  set "PY=python"
)

echo Starting the posture lab on http://127.0.0.1:8000 ...
start "" cmd /c "timeout /t 2 >nul & start http://127.0.0.1:8000"
"%PY%" -m posture_ai.lab.web_ui
