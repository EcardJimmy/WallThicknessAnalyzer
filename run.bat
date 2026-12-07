@echo off
rem Wall Thickness Analyzer - start the desktop application.
rem Usage: run.bat [model.step]   (or drag a STEP file onto this file)
setlocal
call "%~dp0tools\setup_env.bat" || goto :error
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py" %*
exit /b 0

:error
echo.
echo Setup failed - see the messages above.
pause
exit /b 1
