@echo off
rem Syami launcher (Windows). Double-click it, or run "syami" from this folder.
rem   syami                start a session (the same as: syami lockin)
rem   syami <arguments>    run the syami command with them, e.g.  syami models   or   syami search kalman notes --json
rem It uses this project's own environment only. It never installs packages or downloads models: if something is
rem missing it says what to run (see docs\SETUP.md). Syami itself reports a missing search or language model.
setlocal
set "ROOT=%~dp0"
set "SYAMI_EXE=%ROOT%.venv\Scripts\syami.exe"

if not exist "%SYAMI_EXE%" (
    echo Syami is not set up in this folder yet: "%ROOT%.venv" is missing.
    echo.
    echo Set it up once, from this folder, with a network connection:
    echo     uv sync --frozen
    echo     .venv\Scripts\python -m syami.infrastructure.embedding --download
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
    echo Syami stopped with an error ^(exit code %CODE%^). Details: the log under %%LOCALAPPDATA%%\Syami\logs
    pause
)
exit /b %CODE%
