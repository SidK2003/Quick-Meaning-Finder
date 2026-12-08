@echo off
setlocal EnableExtensions

set "PROJECT_ROOT=%~dp0"
if "%PROJECT_ROOT:~-1%"=="\" set "PROJECT_ROOT=%PROJECT_ROOT:~0,-1%"
cd /d "%PROJECT_ROOT%"

if not exist "%PROJECT_ROOT%\.cache\tmp" mkdir "%PROJECT_ROOT%\.cache\tmp" >nul 2>nul
if not exist "%PROJECT_ROOT%\data" mkdir "%PROJECT_ROOT%\data" >nul 2>nul
set "TMP=%PROJECT_ROOT%\.cache\tmp"
set "TEMP=%PROJECT_ROOT%\.cache\tmp"
set "PIP_CACHE_DIR=%PROJECT_ROOT%\.cache\pip"

set "FORCE_SETUP=0"
if "%~1"=="" set "FORCE_SETUP=1"
for %%A in (%*) do (
    if /I "%%~A"=="--no-launch" set "FORCE_SETUP=1"
    if /I "%%~A"=="--setup" set "FORCE_SETUP=1"
)

set "NEED_SETUP=%FORCE_SETUP%"
set "NEED_VENV=0"
if not exist "%PROJECT_ROOT%\.venv\Scripts\python.exe" (
    set "NEED_VENV=1"
) else (
    "%PROJECT_ROOT%\.venv\Scripts\python.exe" -c "import tkinter, pystray, comtypes; from PIL import Image" >nul 2>nul
    if errorlevel 1 set "NEED_VENV=1"
)

if not exist ".venv\Scripts\pythonw.exe" set "NEED_VENV=1"
if "%NEED_VENV%"=="1" (
    set "NEED_SETUP=1"
) else (
    ".venv\Scripts\python.exe" -c "from src.config import load_config; from src.dictionary import DICTIONARY_PATH; c=load_config(); raise SystemExit(0 if DICTIONARY_PATH.is_file() and c.server_exe.is_file() and c.has_model() else 1)"
    if errorlevel 1 set "NEED_SETUP=1"
)
if not exist "%PROJECT_ROOT%\data\.onboarded" set "NEED_SETUP=1"

if "%NEED_SETUP%"=="0" (
    start "" "%PROJECT_ROOT%\.venv\Scripts\pythonw.exe" "%PROJECT_ROOT%\scripts\launch_app.py" %*
    exit /b 0
)

title Quick Meaning Finder - Settings
echo.
echo ====================================================================
echo   Quick Meaning Finder - Setup ^& Launch
echo ====================================================================
echo   All libraries, AI runtime, models, and cache stay strictly inside:
echo   "%PROJECT_ROOT%"
echo.

if "%NEED_VENV%"=="1" (
    echo [Setup] Setting up local Python environment inside .venv...
    echo.
    powershell -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_ROOT%\scripts\setup.ps1"
    if errorlevel 1 (
        echo.
        echo [ERROR] Python environment setup failed. Please review the error above.
        pause
        exit /b 1
    )
    echo.
)

"%PROJECT_ROOT%\.venv\Scripts\python.exe" "%PROJECT_ROOT%\scripts\onboarding.py" %*
if errorlevel 1 (
    echo.
    echo [ERROR] Setup did not complete. Please review the message above.
    pause
    exit /b 1
)

echo.
echo Setup complete. Press any key to continue . . .
pause >nul
exit /b 0
