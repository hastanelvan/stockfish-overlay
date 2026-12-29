@echo off
setlocal EnableExtensions DisableDelayedExpansion
if /i "%~1"=="--check-venv" goto check_venv
rem Keep the NumPy wheel's worker pool local and respect existing thread limits.
if not defined OPENBLAS_NUM_THREADS if not defined OPENBLAS_DEFAULT_NUM_THREADS (
    if not defined GOTO_NUM_THREADS if not defined OMP_NUM_THREADS set "OPENBLAS_NUM_THREADS=1"
)
pushd "%~dp0" || exit /b 1
call :check_venv
if errorlevel 1 (
    set "result=1"
    goto finish
)
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYLAUNCHER_ALWAYS_INSTALL="
set "bootstrap="

if defined OVERLAY_PYTHON (
    set "candidate=%OVERLAY_PYTHON%"
    call :probe
) else (
    for /f "delims=" %%P in ('%SystemRoot%\System32\where.exe "$PATH:py.exe" "$PATH:python.exe" "$PATH:python3.exe" 2^>nul') do if not defined bootstrap (
        set "candidate=%%P"
        if /i "%%~nxP"=="py.exe" (
            call :probe -3
            for %%V in (3.15 3.14 3.13 3.12 3.11) do if not defined bootstrap call :probe -%%V
        ) else if /i not "%%~dpP"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" (
            call :probe
        )
    )
    if not defined bootstrap if exist ".venv\Scripts\python.exe" (
        set "candidate=.venv\Scripts\python.exe"
        call :probe
    )
)
if not defined bootstrap (
    echo No usable Python found. Install 64-bit Python 3.11 through 3.15 from https://www.python.org/downloads/
    echo Enable the py launcher, add Python to PATH, or set OVERLAY_PYTHON to the full path of python.exe.
    set "result=1"
    goto finish
)
"%bootstrap%" %selector% -I -S install.py
set "result=%errorlevel%"
:finish
popd
if not "%result%"=="0" if not defined CI if not defined OVERLAY_NO_PAUSE pause
exit /b %result%

:probe
if not exist "%candidate%" exit /b 0
"%candidate%" %1 -I -S -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if errorlevel 1 exit /b 0
set "bootstrap=%candidate%"
set "selector=%1"
exit /b 0

:check_venv
rem Check each parent before discovery can use a linked Python bootstrap.
for %%I in (".venv" ".venv\Scripts" ".venv\Scripts\python.exe" ".venv\pyvenv.cfg" ".venv\Lib" ".venv\Lib\site-packages") do (
    set "entryAttributes=%%~aI"
    call :check_attributes
    if errorlevel 1 exit /b 1
)
exit /b 0

:check_attributes
if not defined entryAttributes exit /b 0
if /i not "%entryAttributes:l=%"=="%entryAttributes%" (
    echo Refusing a .venv link or reparse point. Preserve it and use a fresh project directory.
    exit /b 1
)
exit /b 0
