@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    echo Setup required. Run the first-use setup batch file listed in README.md.
    pause
    exit /b 1
)
"venv\Scripts\python.exe" main.py
if errorlevel 1 pause
