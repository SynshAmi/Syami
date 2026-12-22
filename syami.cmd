@echo off
rem Syami launcher (Windows). Double-click it, or type "syami" in any terminal once setup.cmd added the command
rem (bin\syami.cmd, on your user PATH, runs this file).
rem   syami                start a session (the same as: syami lockin)
rem   syami <arguments>    run the syami command with them, e.g.  syami models   or   syami search kalman notes --json
rem It uses this project's own environment only. It never installs packages or downloads models: if something is
rem missing it says to run setup.cmd (see docs\SETUP.md). Syami itself reports a missing search or language model.
setlocal
set "ROOT=%~dp0"
set "SYAMI_EXE=%ROOT%.venv\Scripts\syami.exe"

if not exist "%SYAMI_EXE%" (
    echo Syami is not set up in this folder yet.
    echo.
    echo Double-click setup.cmd in "%ROOT%" ^(it needs the network once^), then start Syami again.
    echo Full steps: docs\SETUP.md
    if "%~1"=="" pause
    exit /b 1
)

if "%~1"=="" (
    "%SYAMI_EXE%" lockin
) else (
    "%SYAMI_EXE%" %*
)
set "CODE=%ERRORLEVEL%"
if "%~1"=="" if not "%CODE%"=="0" (
    echo.
    echo Syami stopped with an error ^(exit code %CODE%^). Details: the log in Syami's data folder ^(%%LOCALAPPDATA%%\Syami\logs^)
    pause
)
exit /b %CODE%
