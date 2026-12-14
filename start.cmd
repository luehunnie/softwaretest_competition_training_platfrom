@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "TRAINING_PYTHON=%LOCALAPPDATA%\ERP-Test-Training\.venv\Scripts\python.exe"
if not exist "%TRAINING_PYTHON%" goto setup
"%TRAINING_PYTHON%" -I -c "import sys, selenium.webdriver, ddt, olefile, xlrd; sys.exit(sys.version_info < (3, 10) or sys.maxsize < 2**32)" >nul 2>&1 || goto setup
if not exist "windows-erp\" goto launch
"%TRAINING_PYTHON%" -I -c "import sys, pymysql, redis, cryptography.hazmat.primitives.asymmetric.rsa; from importlib.metadata import version; sys.exit(sys.version_info[:2] != (3, 13) or version('PyMySQL') != '1.1.2' or version('redis') != '5.2.1')" >nul 2>&1 && goto launch

:setup
chcp 65001 >nul
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File ".\赛后训练资料\02 Windows环境\setup.ps1" -PlatformOnly
if not "%ERRORLEVEL%"=="0" goto failed

:launch
"%TRAINING_PYTHON%" -X utf8 -m platform_app --open-browser %*
if not "%ERRORLEVEL%"=="0" goto failed
popd
exit /b 0

:failed
echo The training platform could not start.
pause
popd
exit /b 1
