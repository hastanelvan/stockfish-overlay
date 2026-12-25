@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "result=1"
call install.bat --check-venv
if errorlevel 1 goto failed
if not exist ".venv\pyvenv.cfg" goto failed
if not exist ".venv\Scripts\python.exe" goto failed
".venv\Scripts\python.exe" -E -s -B study_app.py
set "result=%errorlevel%"
if "%result%"=="0" goto finish
:failed
echo Study launch failed. Run install.bat to check or repair this environment.
if not defined CI if not defined OVERLAY_NO_PAUSE pause
:finish
popd
exit /b %result%
