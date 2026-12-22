@echo off
setlocal
rem Builds installer\FileFlow-Setup-<version>.exe. Needs Python 3.11 (64-bit), Node.js and internet.
rem Takes 10-20 minutes the first time (downloads, packaging, compressing the AI model).
cd /d "%~dp0.."
set "PY="
py -3.11 -c "import sys" >nul 2>&1 && set "PY=py -3.11"
if not defined PY python -c "import sys; raise SystemExit(sys.version_info[:2]!=(3,11))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3.11 is needed to build the installer. Install it from python.org and run this again.
  pause
  exit /b 1
)
%PY% -u build_scripts\build_installer.py %*
echo.
echo Log: fileflow-app\build_scripts\build_installer.log
pause
