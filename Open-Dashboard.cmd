@echo off
"%ProgramFiles%\PowerShell\7\pwsh.exe" -NoLogo -NoProfile -File "%~dp0scripts\wellmonitor-control.ps1" -Action Open %*
exit /b %errorlevel%
