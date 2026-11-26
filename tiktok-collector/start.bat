@echo off
REM Double-click me (Windows). First run installs the downloader (~1 minute).
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3 is needed. Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then double-click this file again.
  pause
  exit /b 1
)
if not exist .venv (
  echo First-time setup...
  python -m venv .venv
)
call .venv\Scripts\activate.bat
echo Checking for downloader updates (TikTok changes often)...
pip install -q --upgrade "yt-dlp[default,curl-cffi]" || pip install -q --upgrade "yt-dlp[default]"
python app.py
pause
