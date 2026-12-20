@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || goto project_error

if not exist "requirements.txt" goto requirements_error

set "VENV_PYTHON=venv\Scripts\python.exe"
set "CHECK_PYTHON=import sys, tkinter; tkinter.Tcl(); sys.exit(sys.version_info[:2] < (3, 10))"
if exist "%VENV_PYTHON%" goto install

set "BASE_PYTHON=py -3"
%BASE_PYTHON% -c "%CHECK_PYTHON%" >nul 2>&1
if not errorlevel 1 goto create_venv

set "BASE_PYTHON=python"
%BASE_PYTHON% -c "%CHECK_PYTHON%" >nul 2>&1
if errorlevel 1 goto python_error

:create_venv
echo Creating the local Python environment...
%BASE_PYTHON% -m venv venv
if errorlevel 1 goto venv_error

:install
"%VENV_PYTHON%" -c "%CHECK_PYTHON%" >nul 2>&1
if errorlevel 1 goto existing_venv_error
"%VENV_PYTHON%" -m pip --version >nul 2>&1
if errorlevel 1 (
    "%VENV_PYTHON%" -m ensurepip
    if errorlevel 1 goto pip_error
)

echo Installing Python dependencies...
"%VENV_PYTHON%" -m pip install -r "requirements.txt"
if errorlevel 1 goto pip_error
"%VENV_PYTHON%" -c "from PIL import Image, ImageDraw, ImageTk; from ttkbootstrap import Style"
if errorlevel 1 goto import_error

echo Checking ADB...
adb.exe version >nul 2>&1
if errorlevel 1 goto adb_error

echo Setup complete. Open the launch batch file to start Phigros Autoplay.
pause
popd
exit /b 0

:requirements_error
echo [ERROR] requirements.txt is missing. Extract the complete project and try again.
goto failed

:python_error
echo [ERROR] Install Python 3.10 or later with Tcl/Tk and add Python to PATH.
goto failed

:venv_error
echo [ERROR] Could not create the local Python environment.
goto failed

:existing_venv_error
echo [ERROR] The local venv could not run Python 3.10 or later with Tcl/Tk.
echo Rename the venv folder and run setup again to recreate it.
goto failed

:pip_error
echo [ERROR] Could not install the dependencies. Check the output above and retry.
goto failed

:import_error
echo [ERROR] The installed dependencies could not be loaded. See the output above.
goto failed

:adb_error
echo [WARNING] Python setup is complete. Install Android Platform Tools and add adb.exe to PATH for phone playback.
goto failed

:failed
popd
pause
exit /b 1

:project_error
echo [ERROR] Could not open the project folder.
pause
exit /b 1
