@echo off
setlocal EnableExtensions

set "PROJECT_ROOT=%~dp0"
if "%PROJECT_ROOT:~-1%"=="\" set "PROJECT_ROOT=%PROJECT_ROOT:~0,-1%"
cd /d "%PROJECT_ROOT%"

if not exist "%PROJECT_ROOT%\.cache\tmp" mkdir "%PROJECT_ROOT%\.cache\tmp" >nul 2>nul
set "TMP=%PROJECT_ROOT%\.cache\tmp"
set "TEMP=%PROJECT_ROOT%\.cache\tmp"

title Quick Meaning Finder - Stopping

set "QUIET=0"
for %%A in (%*) do (
    if /I "%%~A"=="--quiet" set "QUIET=1"
)

".venv\Scripts\python.exe" -c "import sys" >nul 2>nul
if errorlevel 1 goto fallback
".venv\Scripts\python.exe" "scripts\stop_app.py"
goto done

:fallback
python "scripts\stop_app.py"

:done
set "STOP_RESULT=%ERRORLEVEL%"
if "%QUIET%"=="0" timeout /t 2 /nobreak >nul
exit /b %STOP_RESULT%
