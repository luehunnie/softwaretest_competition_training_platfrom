@echo off
setlocal
set "TRAINING_POLICY="
for /f %%P in ('powershell.exe -NoLogo -NoProfile -Command "if (-not ((Get-ExecutionPolicy -List).ExecutionPolicy -ne 'Undefined')) { 'RemoteSigned' }"') do set "TRAINING_POLICY=-ExecutionPolicy %%P"
powershell.exe -NoLogo -NoProfile %TRAINING_POLICY% -File "%~dp0setup.ps1" %*
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Setup stopped with exit code %RESULT%. See the message above.
pause
exit /b %RESULT%
