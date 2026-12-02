@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\build-windows.ps1" -UseProjectToolchain -SkipInstall
exit /b %errorlevel%
