@echo off
rem Creates a "Wall Thickness Analyzer" shortcut with the application icon on the desktop.
rem The shortcut starts run.bat (which sets up .venv on the first run).
setlocal
set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([IO.Path]::Combine([Environment]::GetFolderPath('Desktop'), 'Wall Thickness Analyzer.lnk'));" ^
  "$s.TargetPath = '%ROOT%\run.bat';" ^
  "$s.WorkingDirectory = '%ROOT%';" ^
  "$s.IconLocation = '%ROOT%\resources\icons\app.ico,0';" ^
  "$s.WindowStyle = 7;" ^
  "$s.Description = 'Wall Thickness Analyzer';" ^
  "$s.Save(); Write-Host ('Created ' + $s.FullName)"
if errorlevel 1 (
  echo Could not create the shortcut.
  exit /b 1
)
exit /b 0
