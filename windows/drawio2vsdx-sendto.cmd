@echo off
rem "Send To -> drawio2vsdx (Visio)": converts the selected .drawio files (or folders)
rem into .vsdx files next to them. The window stays open when something went wrong.
setlocal
chcp 65001 >nul
"%~dp0drawio2vsdx.exe" %*
if errorlevel 1 (
    echo.
    echo Conversion failed - see the messages above.
    if not defined DRAWIO2VSDX_NOWAIT pause
    exit /b 1
)
echo.
echo Done. This window closes in 5 seconds.
if not defined DRAWIO2VSDX_NOWAIT timeout /t 5 >nul
exit /b 0
