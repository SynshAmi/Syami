@echo off
rem Installs Syami Desktop (Windows). Double-click it after unzipping. A window says what will be installed and asks first.
rem The work is done by tools\install_desktop.ps1. It does not change the syami command or Syami's data.
if not exist "%~dp0tools\install_desktop.ps1" (
    echo Unzip the whole Syami file first: right-click it, choose Extract All, then open install-desktop.cmd in the new folder.
    pause
    exit /b 1
)
start "" /min powershell -NoProfile -STA -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0tools\install_desktop.ps1"
