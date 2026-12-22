@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0dist\offline-1.2.3\TCLevelEditor\TCLevelEditor.exe" (
  start "" "%~dp0dist\offline-1.2.3\TCLevelEditor\TCLevelEditor.exe" --preview %*
  exit /b
)
if exist "%~dp0dist\formal-1.2.3\TCLevelEditor\TCLevelEditor.exe" (
  start "" "%~dp0dist\formal-1.2.3\TCLevelEditor\TCLevelEditor.exe" --preview %*
  exit /b
)
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0run_editor.py" --preview %*
  exit /b
)
echo See README.md for setup instructions.
pause
