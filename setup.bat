@echo off
setlocal
cd /d "%~dp0"
set "PY="
call :try py -3.12
call :try py -3.11
call :try py -3.10
call :try py -3.9
call :try python
if defined PY goto found
echo FouMacro needs Python 3.9, 3.10, 3.11 or 3.12, and none of them was found.
echo Install Python 3.12 from https://www.python.org/downloads/ and run this again.
pause
exit /b 1

:try
if defined PY exit /b 0
%* -c "import sys; sys.exit(sys.version_info[:2] not in [(3, 9), (3, 10), (3, 11), (3, 12)])" >nul 2>&1
if not errorlevel 1 set "PY=%*"
exit /b 0

:found
echo Using %PY%. This takes a few minutes the first time.
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-ocr.txt
if errorlevel 1 echo The text reader could not be installed. FouMacro still opens, without buying, crafting and item use.
copy /y requirements.txt ".venv\ready.txt" >nul
if /i "%~1"=="auto" exit /b 0
echo.
echo Done. Open FouMacro with run.bat
pause
exit /b 0

:failed
echo.
echo Setup did not finish. The lines above say why.
pause
exit /b 1
