@echo off
rem Run Recaster from a source checkout.
rem First run: creates .venv in the project folder and installs the pinned requirements (needs Python 3.10+ and internet
rem for pip). Later runs start straight away. Converting never needs the internet.
setlocal EnableExtensions
cd /d "%~dp0.."

set "VENV=%CD%\.venv"
set "PY=%VENV%\Scripts\python.exe"
set "PYW=%VENV%\Scripts\pythonw.exe"
set "STAMP=%VENV%\requirements.installed"

if not exist "%PY%" (
  echo Creating a virtual environment in .venv ...
  py -3 -m venv "%VENV%" 2>nul || python -m venv "%VENV%" || goto :nopython
)

rem (Re)install when requirements.txt changed since the last install.
fc /b "requirements.txt" "%STAMP%" >nul 2>nul
if errorlevel 1 (
  echo Installing requirements ...
  "%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :piperr
  copy /y "requirements.txt" "%STAMP%" >nul
)

start "" "%PYW%" "%CD%\src\app.py"
exit /b 0

:nopython
echo.
echo Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/windows/
echo (tick "Add python.exe to PATH"), or use the ready-made installer from the Releases page instead.
pause
exit /b 1

:piperr
echo.
echo pip could not install the requirements. Check your internet connection and try again.
pause
exit /b 1
