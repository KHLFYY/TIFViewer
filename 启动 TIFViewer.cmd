@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Please run setup-windows.ps1 first.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "src\tifviewer\main.py" %*
