@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
title Posture AI Capture Intake

set "APP_EXE=%CD%\local_release\Posture AI Capture Intake\Posture AI Capture Intake.exe"

if exist "%APP_EXE%" (
  start "Posture AI Capture Intake" "%APP_EXE%"
  exit /b 0
)

echo [FIRST RUN] Building the local EXE. This can take a few minutes.
call "%~dp0Build_Posture_AI_Capture_Exe.bat"
if errorlevel 1 exit /b 1

if exist "%APP_EXE%" (
  start "Posture AI Capture Intake" "%APP_EXE%"
) else (
  echo [ERROR] EXE was not created.
  pause
)
