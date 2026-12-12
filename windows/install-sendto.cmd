@echo off
rem Double click to add "drawio2vsdx (Visio)" to Explorer's Send To menu (add -Uninstall to remove).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-sendto.ps1" %*
pause
