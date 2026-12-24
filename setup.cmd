@echo off
rem Syami one-step setup (Windows). Double-click it, or run it from this folder:
rem   setup.cmd            set up or repair (needs the network once: packages and the search model)
rem   setup.cmd --check    verify only: changes nothing, uses no network
rem   setup.cmd --remove-command   take this folder's syami command off your user PATH
rem   setup.cmd --remove-shortcut  take this folder's Syami out of your Start menu
rem It finds 64-bit Python 3.12 (if it is missing, it offers to install it from python.org, only after a yes) and runs tools\setup_syami.py, which checks the computer, installs the pinned
rem environment into .venv with uv, downloads and verifies the search model, offers the `syami` command for any
rem terminal (adds this folder's bin to your user PATH, only after a yes) and a Start menu shortcut for the window
rem (only after a yes), and explains any failure.
rem It never touches Syami's data folder (%LOCALAPPDATA%\Syami). Details: docs\SETUP.md; log: setup.log.
setlocal
set "ROOT=%~dp0"
set "PY="
set "OWN_PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
where py >nul 2>nul
if not errorlevel 1 (
    py -3.12 -c "import struct,sys; sys.exit(0 if struct.calcsize('P')==8 else 1)" >nul 2>nul
    if not errorlevel 1 set "PY=py -3.12"
)
if not defined PY (
    python -c "import struct,sys; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)" >nul 2>nul
    if not errorlevel 1 set "PY=python"
)
rem Python 3.12's own folders (per user, all users): found without PATH or the py launcher.
if not defined PY call :probe "%OWN_PY%"
if not defined PY call :probe "%ProgramFiles%\Python312\python.exe"
if defined PY goto :run
rem Not found. A normal setup (not --check or --remove-..., which install nothing) offers to install it;
rem tools\install_python.ps1 asks first and does nothing without a typed yes.
if "%~1"=="--check" goto :manual
if "%~1"=="--remove-command" goto :manual
if "%~1"=="--remove-shortcut" goto :manual
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%tools\install_python.ps1" -Log "%ROOT%setup.log"
if errorlevel 1 goto :manual
call :probe "%OWN_PY%"
if defined PY goto :run
:manual
echo.
echo Syami needs Python 3.12 ^(64-bit^), and it was not found.
echo.
echo Install Python 3.12.10 from https://www.python.org/downloads/release/python-31210/
echo ^("Windows installer (64-bit)"; later 3.12 releases have no Windows installer^),
echo and tick "Add python.exe to PATH" on its first screen. Then run setup.cmd again.
if "%~1"=="" pause
exit /b 1
:run
%PY% "%ROOT%tools\setup_syami.py" %*
set "CODE=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %CODE%

:probe
if exist "%~1" "%~1" -c "import struct,sys; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)" >nul 2>nul && set PY="%~1"
exit /b 0
