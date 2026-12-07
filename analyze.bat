@echo off
rem Wall Thickness Analyzer - batch analysis without the GUI.
rem Usage: analyze.bat model.step [--method sphere|raycast] [--preset quick|standard|fine|high]
rem                   [--no-sharp-edge MM] [--csv out.csv] [--npz out.npz]
setlocal
chcp 65001 >nul
call "%~dp0tools\setup_env.bat" || goto :error
set "PY=%~dp0.venv\Scripts\python.exe"

if "%~1"=="" (
    "%PY%" "%~dp0main.py" analyze --help
    echo.
    echo Example: analyze.bat part.step --method sphere --no-sharp-edge 1 --csv part.csv
    pause
    exit /b 0
)

"%PY%" "%~dp0main.py" analyze %*
set "RC=%errorlevel%"
rem Keep the window open when started by double-click or drag-and-drop.
echo %cmdcmdline% | find /i "/c" >nul && pause
exit /b %RC%

:error
echo.
echo Setup failed - see the messages above.
pause
exit /b 1
