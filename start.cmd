@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "TRAINING_VENV=%LOCALAPPDATA%\ERP-Test-Training\.venv"
set "TRAINING_PYTHON=%TRAINING_VENV%\Scripts\python.exe"
if exist "%TRAINING_PYTHON%" goto launch

py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m venv "%TRAINING_VENV%"
    if errorlevel 1 goto failed
    goto launch
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if errorlevel 1 (
    echo Python 3.10 or newer is required.
    goto failed
)
python -m venv "%TRAINING_VENV%"
if errorlevel 1 goto failed

:launch
"%TRAINING_PYTHON%" -X utf8 -m platform_app --open-browser %*
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo The training platform could not start.
pause
popd
exit /b 1
