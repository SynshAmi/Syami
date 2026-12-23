@echo off
rem Syami uninstall (Windows). Double-click it, or run it from this folder:  .\uninstall.cmd
rem It lists what will be removed, asks before removing anything, and never touches your own files.
rem Details: docs\SETUP.md section 9; the work is done by tools\uninstall.ps1.
rem
rem One line on purpose: cmd reads it whole before this file is removed. It leaves the Syami folder first, so
rem Windows lets the folder be removed; "(goto)" then ends this file without looking for it again.
cd /d "%SystemRoot%" & powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\uninstall.ps1" && ((goto) 2>nul & cmd /c exit 0) || (cd /d "%~dp0" & exit /b 1)
