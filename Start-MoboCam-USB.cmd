@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-MoboCam.ps1" -Connection USB
pause
