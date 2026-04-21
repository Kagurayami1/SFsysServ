@echo off
setlocal

set "ROOT=%~dp0.."
set "VENV_PY=%ROOT%\.venv\Scripts\python.exe"
set "ENTRY=%ROOT%\SFsysPC\pcservice.py"
set "DIST=%ROOT%\dist"
set "BUILD=%ROOT%\build"

if not exist "%VENV_PY%" (
  echo [ERROR] Python not found: %VENV_PY%
  exit /b 1
)

echo [1/3] Install build dependency...
"%VENV_PY%" -m pip install -U pyinstaller
if errorlevel 1 exit /b 1

echo [2/3] Clean old artifacts...
if exist "%DIST%\SFsysPCConsole" rmdir /s /q "%DIST%\SFsysPCConsole"
if exist "%BUILD%\SFsysPCConsole" rmdir /s /q "%BUILD%\SFsysPCConsole"

echo [3/3] Build exe...
"%VENV_PY%" -m PyInstaller --noconfirm --clean --name SFsysPCConsole --windowed --onedir "%ENTRY%"
if errorlevel 1 exit /b 1

echo.
echo Build complete.
echo Output dir: %DIST%\SFsysPCConsole
echo EXE path: %DIST%\SFsysPCConsole\SFsysPCConsole.exe
endlocal
