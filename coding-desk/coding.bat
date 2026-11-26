@echo off
REM Double-click me (Windows). Starts Coding Desk. Nothing to install.
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3 is needed. Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then double-click this file again.
  pause
  exit /b 1
)
python coding_desk.py
pause
