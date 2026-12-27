@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "result=1"
call install.bat --check-venv
if errorlevel 1 goto failed
if not exist ".venv\pyvenv.cfg" goto failed
if not exist ".venv\Scripts\python.exe" goto failed
set "PYTHONHOME="
set "PYTHONPATH="
rem Keep the NumPy wheel's worker pool local and respect existing thread limits.
if not defined OPENBLAS_NUM_THREADS if not defined OPENBLAS_DEFAULT_NUM_THREADS (
    if not defined GOTO_NUM_THREADS if not defined OMP_NUM_THREADS set "OPENBLAS_NUM_THREADS=1"
)
".venv\Scripts\python.exe" -E -s -B auto_app.py
set "result=%errorlevel%"
if "%result%"=="0" goto finish
:failed
echo Launch failed. Run install.bat to check or repair the environment.
if not defined CI if not defined OVERLAY_NO_PAUSE pause
:finish
popd
exit /b %result%
