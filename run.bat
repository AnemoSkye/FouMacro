@echo off
cd /d "%~dp0"
fc /b requirements.txt ".venv\ready.txt" >nul 2>&1
if not errorlevel 1 goto start
echo Installing what FouMacro needs. This only happens the first time and after some updates.
call setup.bat auto
if errorlevel 1 exit /b 1

:start
start "" ".venv\Scripts\pythonw.exe" -m foumacro %*
