@echo off
rem Recaster release build: exe (PyInstaller, one-folder) + portable zip + per-user installer + SHA256SUMS.
rem
rem   tools\build.bat [folder-containing-ffmpeg.exe-and-ffprobe.exe]      (or set HC_FFMPEG_DIR=...)
rem
rem Needs: Python 3.10+ with  pip install -r requirements-dev.txt ; Inno Setup 6 for the installer
rem (winget install --id JRSoftware.InnoSetup -e). FFmpeg is NOT downloaded: point this script at a folder with
rem ffmpeg.exe/ffprobe.exe (e.g. from https://www.gyan.dev/ffmpeg/builds/ or https://github.com/BtbN/FFmpeg-Builds).
rem Output: dist\Recaster\ (app folder) and dist\release\ (Recaster-Setup.exe, Recaster-portable.zip,
rem SHA256SUMS.txt). Docs are taken from docs\*.pdf; rebuild them first with: python tools\build_docs.py
setlocal EnableExtensions
cd /d "%~dp0.."
set "FFDIR=%~1"
if not defined FFDIR set "FFDIR=%HC_FFMPEG_DIR%"

python -c "import PyInstaller" 2>nul || (echo PyInstaller missing: python -m pip install -r requirements-dev.txt & exit /b 1)
python tools\make_icon.py || goto :err
python tools\make_version_info.py || goto :err

python -m PyInstaller --noconfirm --clean --onedir --windowed --name Recaster ^
  --icon "%CD%\assets\Recaster.ico" --version-file "%CD%\build\version_info.txt" ^
  --specpath build --workpath build\pyi --distpath dist ^
  --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32com.client ^
  --hidden-import win32com.shell.shell --hidden-import win32com.shell.shellcon ^
  --hidden-import win32security --hidden-import ntsecuritycon --hidden-import win32pipe --hidden-import win32file ^
  --hidden-import win32event --hidden-import winerror ^
  --hidden-import comtypes.client --hidden-import comtypes.stream ^
  --hidden-import pillow_heif --hidden-import pypdfium2 --hidden-import pypdfium2.raw --hidden-import welcome --hidden-import extras --hidden-import PySide6.QtSvg ^
  --collect-submodules uiautomation --collect-data uiautomation ^
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
  --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtPdf ^
  --exclude-module PySide6.QtMultimedia --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtCharts ^
  --exclude-module PySide6.QtNetwork --exclude-module tkinter --exclude-module numpy --exclude-module lxml ^
  --exclude-module pymupdf --exclude-module fitz --exclude-module pytest --exclude-module psutil ^
  --paths src src\app.py || goto :err

rem Prune Qt parts Recaster never loads (QML/Quick/PDF/virtual keyboard, software OpenGL, translations, network).
set Q=dist\Recaster\_internal\PySide6
for %%F in (opengl32sw.dll Qt6Quick.dll Qt6Qml.dll Qt6QmlMeta.dll Qt6QmlModels.dll Qt6QmlWorkerScript.dll Qt6Pdf.dll Qt6VirtualKeyboard.dll Qt6Network.dll Qt6OpenGL.dll) do if exist "%Q%\%%F" del /q "%Q%\%%F"
if exist "%Q%\translations" rmdir /s /q "%Q%\translations"
if exist "%Q%\plugins\platforminputcontexts" rmdir /s /q "%Q%\plugins\platforminputcontexts"
if exist "%Q%\plugins\imageformats\qpdf.dll" del /q "%Q%\plugins\imageformats\qpdf.dll"
if exist "%Q%\plugins\tls" rmdir /s /q "%Q%\plugins\tls"
if exist "%Q%\plugins\networkinformation" rmdir /s /q "%Q%\plugins\networkinformation"

python tools\release.py "%FFDIR%" || goto :err
echo.
echo Done. See dist\release\
exit /b 0
:err
echo BUILD FAILED
exit /b 1
