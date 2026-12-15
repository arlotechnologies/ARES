@echo off
rem Starts ARES with the orb page and voice. Close this window to stop ARES.
title ARES
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\ARES\venv\Scripts\python.exe"
if exist "%PY%" (
  "%PY%" -X utf8 -m ares ui --voice
) else (
  echo The voice environment was not found, so ARES starts with typed commands only.
  python -X utf8 -m ares ui
)
if errorlevel 1 pause
