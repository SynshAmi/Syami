@echo off
rem Syami in a window. Double-click it. It uses the same workspaces, index and history as "syami lockin", and both can be
rem open at once. It needs Microsoft Edge (part of Windows) to show the window; nothing is sent over the network.
rem It uses this project's own environment only and never installs or downloads anything: setup.cmd does that.
setlocal
set "ROOT=%~dp0"
if not exist "%ROOT%.venv\Scripts\pythonw.exe" (
    echo Syami is not set up in this folder yet.
    echo.
    echo Double-click setup.cmd in "%ROOT%" ^(it needs the network once^), then start Syami again.
    pause
    exit /b 1
)
start "" "%ROOT%.venv\Scripts\pythonw.exe" -m syami.interface.desktop
