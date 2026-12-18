@echo off
setlocal
rem Configure voice and model settings in Windows or the optional .env file.
cd /d "%~dp0"
rem V4 uses the house microphone. Use --dual-mic first for laptop music controls.
set "music_args=--music --esp32-music"
if /i "%~1"=="--dual-mic" set "music_args=--music"
py -3.10 -V >nul 2>&1
if not errorlevel 1 (
    py -3.10 racul.py %music_args% %*
) else if exist "%USERPROFILE%\AppData\Local\Programs\Python\Python310\python.exe" (
    "%USERPROFILE%\AppData\Local\Programs\Python\Python310\python.exe" racul.py %music_args% %*
) else (
    echo Python 3.10 was not found. Check your HomeGPT installation.
)
pause
