@echo off
rem Creates .venv and installs requirements on first run. Called by run.bat / analyze.bat.
set "ROOT=%~dp0.."
set "VPY=%ROOT%\.venv\Scripts\python.exe"
set "MARK=%ROOT%\.venv\.installed"

if exist "%MARK%" if exist "%VPY%" exit /b 0

if exist "%VPY%" goto :install

echo [Setup] First run: creating the Python environment in .venv ...
set "PYEXE="
where py >nul 2>&1 && py -3.12 -c "" >nul 2>&1 && set "PYEXE=py -3.12"
if not defined PYEXE where py >nul 2>&1 && set "PYEXE=py -3"
if not defined PYEXE where python >nul 2>&1 && set "PYEXE=python"
if not defined PYEXE goto :nopython
%PYEXE% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 || goto :nopython
%PYEXE% -m venv "%ROOT%\.venv" || exit /b 1

:install
echo [Setup] Installing packages (this takes a few minutes the first time) ...
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r "%ROOT%\requirements.txt" || exit /b 1
type nul > "%MARK%"
echo [Setup] Done.
exit /b 0

:nopython
echo [Setup] Python 3.10 or newer was not found.
echo         Install Python 3.12 from https://www.python.org/downloads/ and run again.
exit /b 1
