@echo off
rem The `syami` command for any terminal. setup.cmd adds this bin folder to your user PATH (after you agree), so
rem `syami lockin` works from any folder in a new terminal. It runs the launcher in the Syami folder, which uses
rem that folder's own environment only. Remove it from PATH with: setup.cmd --remove-command
rem After a successful "syami update" this file is a new one, so nothing more of it may be read: the first line ends it.
call "%~dp0..\syami.cmd" %* && exit /b 0
exit /b %ERRORLEVEL%
