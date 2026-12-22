@echo off
title FileFlow Desktop (Dev Runner)
cd /d "%~dp0"
python dev.py
set "fileflow_exit=%errorlevel%"
if "%fileflow_exit%"=="130" exit /b 130
if not "%fileflow_exit%"=="0" (
  echo.
  echo FileFlow could not start. The error is shown above.
  pause
)
exit /b %fileflow_exit%
