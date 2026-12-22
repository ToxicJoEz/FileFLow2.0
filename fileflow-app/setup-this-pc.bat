@echo off
setlocal EnableExtensions
rem FileFlow: get this computer ready after moving the FileFlow 2 folder here.
rem  1) Rebuilds the desktop UI (ui\dist) so the app shows the latest look.
rem  2) Installs/updates the app's Python packages (requirements.txt) for the
rem     "python" that start-dev.bat uses, and removes the old AGPL PyMuPDF.
rem  3) Gives semantic search its own Python environment for THIS computer
rem     (fileflow-semantic\.venv-%COMPUTERNAME%). The old .venv stays for the other PC.
rem Safe to run again any time.

set "APP=%~dp0"
set "SEM=%APP%..\fileflow-semantic"
set "VENV=%SEM%\.venv-%COMPUTERNAME%"
set "LOG=%APP%setup-this-pc.log"
echo FileFlow setup on %COMPUTERNAME% > "%LOG%"

echo.
echo [1/4] Rebuilding the desktop UI...
pushd "%APP%ui"
if not exist node_modules (call npm install >> "%LOG%" 2>&1)
call npm run build >> "%LOG%" 2>&1
if errorlevel 1 (echo     UI build FAILED - see setup-this-pc.log & popd & goto :end)
popd
echo     UI build OK.

echo.
echo [2/4] Installing the app's Python packages...
python -m pip install --disable-pip-version-check -r "%APP%requirements.txt" >> "%LOG%" 2>&1
if errorlevel 1 (echo     Package install FAILED - see setup-this-pc.log & goto :end)
rem PyMuPDF (AGPL) was replaced by pypdfium2; take it off this computer's Python.
python -m pip uninstall --disable-pip-version-check -y PyMuPDF PyMuPDFb >> "%LOG%" 2>&1
python -c "import pypdfium2" >> "%LOG%" 2>&1
if errorlevel 1 (echo     pypdfium2 did not install - see setup-this-pc.log & goto :end)
echo     App packages OK.

echo.
echo [3/4] Finding Python 3.10 to 3.12 for semantic search...
set "PY="
for %%V in (3.11 3.12 3.10) do (
  if not defined PY (py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V")
)
if not defined PY (
  python -c "import sys; raise SystemExit(0 if (3,10)<=sys.version_info[:2]<=(3,12) else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo     No Python 3.10-3.12 found. Install Python 3.11 from python.org, then run this again.
  goto :end
)
echo     Using: %PY%

if exist "%VENV%\Scripts\python.exe" (
  "%VENV%\Scripts\python.exe" -c "import sys" >nul 2>&1 || rmdir /s /q "%VENV%"
)
if not exist "%VENV%\Scripts\python.exe" (
  echo     Creating %VENV% ...
  %PY% -m venv "%VENV%" >> "%LOG%" 2>&1
)
rem Some Python installs make a venv without pip. Add it, or fall back to the main Python's pip.
set "PIPRUN="%VENV%\Scripts\python.exe" -m pip"
"%VENV%\Scripts\python.exe" -m pip --version >nul 2>&1
if errorlevel 1 (
  echo     Adding pip to the environment...
  "%VENV%\Scripts\python.exe" -m ensurepip --upgrade --default-pip >> "%LOG%" 2>&1
)
"%VENV%\Scripts\python.exe" -m pip --version >nul 2>&1
if errorlevel 1 (
  %PY% -m pip --version >nul 2>&1 || %PY% -m ensurepip --upgrade --default-pip >> "%LOG%" 2>&1
  set "PIPRUN=%PY% -m pip --python "%VENV%\Scripts\python.exe""
)
echo     Installing semantic packages (first time takes a few minutes)...
%PIPRUN% install --disable-pip-version-check -r "%SEM%\requirements.txt" >> "%LOG%" 2>&1
if errorlevel 1 (echo     Package install FAILED - see setup-this-pc.log & goto :end)

echo.
echo [4/4] Checking the semantic worker starts...
pushd "%APP%"
python -c "import sys;sys.path.insert(0,'engine');import semantic_client as s;r=s.component_path();print('    runtime:',s.runtime_path(r));p=s.runtime_problem(r);print('    problem:',p or 'none');s._start(lambda:False,True);print('    worker ready:',s.worker_info());s.stop()" 2>> "%LOG%"
if errorlevel 1 (echo     Worker check FAILED - see setup-this-pc.log) else (echo     Semantic search is ready on this computer.)
popd

:end
echo.
echo Done. Details are in fileflow-app\setup-this-pc.log
pause
