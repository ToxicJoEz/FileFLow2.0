@echo off
setlocal
rem Only builds the installer wizard again, reusing the app that build_installer.bat already packaged.
rem Use it after build_installer.bat got to step 6 or 7 and then stopped.
call "%~dp0build_installer.bat" --installer-only
