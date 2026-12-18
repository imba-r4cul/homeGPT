@echo off
setlocal
set "mode="
cd /d "%~dp0"
rem The same Windows and .env settings apply to both launchers.
echo Exhibit Mode - Windows default speakers plus house speaker
echo Close any running HomeGPT controller before starting.
if "%~1"=="" (
    choice /c LHA /t 10 /d L /m "Microphone: Laptop, House, or Automatic"
    if errorlevel 255 exit /b 1
    if errorlevel 3 (set "mode=auto") else if errorlevel 2 (set "mode=house") else (set "mode=laptop")
)
if defined mode set "mode=--mic %mode%"
py -3.10 -V >nul 2>&1
if not errorlevel 1 (
    py -3.10 racul_exhibit.py %mode% %*
) else if exist "%USERPROFILE%\AppData\Local\Programs\Python\Python310\python.exe" (
    "%USERPROFILE%\AppData\Local\Programs\Python\Python310\python.exe" racul_exhibit.py %mode% %*
) else (
    echo Python 3.10 was not found.
)
pause
