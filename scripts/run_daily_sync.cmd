@echo off
setlocal enabledelayedexpansion

set "ROOT=C:\FYP2"
set "LOGDIR=%ROOT%\logs"
set "LOGFILE=%LOGDIR%\daily_sync.log"
set "PYEXE=C:\Users\Ayaan Azam\AppData\Local\Python\pythoncore-3.15-64\python.exe"

if not exist "%LOGDIR%" mkdir "%LOGDIR%"

cd /d "%ROOT%"
set "PYTHONPATH=%ROOT%"

echo ======================================================================== >> "%LOGFILE%"
echo [%DATE% %TIME%] START PSX_KMI30_Daily_Sync args=%* >> "%LOGFILE%"

if exist "%PYEXE%" (
    "%PYEXE%" "%ROOT%\scripts\run_pipeline.py" --mode daily-sync %* >> "%LOGFILE%" 2>&1
) else (
    py "%ROOT%\scripts\run_pipeline.py" --mode daily-sync %* >> "%LOGFILE%" 2>&1
)
set "RC=%ERRORLEVEL%"

echo [%DATE% %TIME%] END PSX_KMI30_Daily_Sync exit_code=%RC% >> "%LOGFILE%"
exit /b %RC%
