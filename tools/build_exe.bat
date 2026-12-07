@echo off
rem Builds the Windows program into dist\WallThicknessAnalyzer\ (PyInstaller, one folder).
rem Usage: tools\build_exe.bat      (takes several minutes)
setlocal
call "%~dp0setup_env.bat" || exit /b 1
set "ROOT=%~dp0.."
set "VPY=%ROOT%\.venv\Scripts\python.exe"
"%VPY%" -m PyInstaller --version >nul 2>&1 || "%VPY%" -m pip install "pyinstaller>=6.0" || exit /b 1
"%VPY%" -m PyInstaller --noconfirm --clean --distpath "%ROOT%\dist" --workpath "%ROOT%\build" ^
    "%ROOT%\packaging\WallThicknessAnalyzer.spec" || exit /b 1
echo.
echo Built: %ROOT%\dist\WallThicknessAnalyzer\WallThicknessAnalyzer.exe
exit /b 0
