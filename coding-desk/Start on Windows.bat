@echo off
REM Double-click me (Windows). Starts Coding Desk: collect TikTok and YouTube videos, then code them.
REM The first start installs the video downloader (about a minute); later starts are instant.
cd /d "%~dp0app"
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then double-click this again.
  pause
  exit /b 1
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo Collecting videos needs Python 3.10 or newer. Coding will work, but the Collect tab won't.
  echo To fix it, install the current Python from https://www.python.org/downloads/ and start this again.
  python coding_desk.py
  pause
  exit /b 0
)
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
  if errorlevel 1 (
    echo The setup folder ^(.venv^) was built with an older Python. Rebuilding it...
    rmdir /s /q .venv
  )
)
set FIRST_RUN=0
if not exist .venv (
  echo First-time setup...
  python -m venv .venv
  set FIRST_RUN=1
)
call .venv\Scripts\activate.bat
.venv\Scripts\python -c "import yt_dlp" 2>nul
if errorlevel 1 set FIRST_RUN=1
if "%FIRST_RUN%"=="1" goto install
echo.
echo Check for downloader updates first? Worth doing if downloads have started failing.
choice /c YN /t 10 /d N /m "Check now (Y) or skip (N, automatic after 10 seconds)"
if errorlevel 2 goto run
:install
echo Installing / updating the video downloader ^(this can take a minute^)...
.venv\Scripts\python -m pip install -q --upgrade -r requirements.txt || .venv\Scripts\python -m pip install -q --upgrade "yt-dlp[default]>=2026.1.1" imageio-ffmpeg
:run
.venv\Scripts\python -c "import imageio_ffmpeg" 2>nul
if errorlevel 1 .venv\Scripts\python -m pip install -q imageio-ffmpeg
.venv\Scripts\python coding_desk.py
pause
