@echo off
setlocal
where.exe pythonw.exe >nul 2>nul
if errorlevel 1 (
    echo Python for Windows with Tk is required. Install Python and add it to PATH.
    pause
    exit /b 1
)
start "" pythonw.exe -B "%~dp0translator.pyw"
