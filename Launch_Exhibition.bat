@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "VENV=%~dp0.venv-exhibition"
if exist "%VENV%\Scripts\python.exe" goto check
where py >nul 2>&1
if errorlevel 1 goto no_python
py -3.11 -c "import sys; assert sys.maxsize > 2**32" >nul 2>&1 && (py -3.11 -m venv "%VENV%" & goto created)
py -3.10 -c "import sys; assert sys.maxsize > 2**32" >nul 2>&1 && (py -3.10 -m venv "%VENV%" & goto created)
py -3.12 -c "import sys; assert sys.maxsize > 2**32" >nul 2>&1 && (py -3.12 -m venv "%VENV%" & goto created)
goto no_python
:created
if not exist "%VENV%\Scripts\python.exe" goto failed
:check
"%VENV%\Scripts\python.exe" -c "import PIL, yaml, numpy; from mediapipe.python.solutions import pose, selfie_segmentation; import posture_ai.lab.web_ui" >nul 2>&1
if not errorlevel 1 goto run
echo Installing dependencies. Internet is required for the first installation...
"%VENV%\Scripts\python.exe" -m pip install -e ".[lab]"
if errorlevel 1 goto failed
"%VENV%\Scripts\python.exe" -c "from mediapipe.python.solutions import pose, selfie_segmentation; import posture_ai.lab.web_ui"
if errorlevel 1 goto failed
:run
"%VENV%\Scripts\python.exe" tools\run_exhibition.py
if errorlevel 1 goto failed
exit /b 0
:no_python
echo Install 64-bit Python 3.10, 3.11 or 3.12 with the Python launcher, then run this file again.
pause
exit /b 1
:failed
echo Exhibition could not start. Check the error above and the installation guide.
pause
exit /b 1
