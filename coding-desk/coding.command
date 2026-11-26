#!/bin/bash
# Double-click me (Mac). Starts Coding Desk: collect TikTok and YouTube videos, then code them.
# The first start installs the video downloader (about a minute); later starts are instant.
cd "$(dirname "$0")"

# 1) Find a Python 3.10 or newer (the downloader needs it). Coding alone works with any Python 3.
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  if command -v python3 >/dev/null 2>&1; then
    echo
    echo "Collecting videos needs Python 3.10 or newer, and this Mac only has: $(python3 --version 2>&1)"
    echo "Coding will work, but the Collect tab won't. To fix it, install the current Python from"
    echo "https://www.python.org/downloads/ (or run: brew install python), then start this again."
    echo
    python3 coding_desk.py
    exit 0
  fi
  echo "Python 3 is needed. Install it from https://www.python.org/downloads/ then double-click this file again."
  read -n 1 -s -r -p "Press any key to close"; exit 1
fi

# 2) The setup folder (.venv) only holds downloaded helpers, so it is safe to rebuild if an old Python made it.
if [ -d .venv ] && ! .venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
  echo "The setup folder (.venv) was built with an older Python. Rebuilding it with $($PY --version)..."
  rm -rf .venv
fi
FIRST_RUN=0
if [ ! -d .venv ]; then
  echo "First-time setup..."
  "$PY" -m venv .venv || { echo "Could not create the setup folder."; read -n 1 -s -r; exit 1; }
  FIRST_RUN=1
fi
source .venv/bin/activate

install_requirements() {
  echo "Installing / updating the video downloader (this can take a minute)..."
  pip install -q --upgrade -r requirements.txt 2>/dev/null || pip install -q --upgrade "yt-dlp[default]>=2026.1.1" imageio-ffmpeg || {
    echo
    echo "The install failed (check your internet connection). Coding still works; the Collect tab won't until this succeeds."
  }
}

if [ "$FIRST_RUN" = "1" ] || ! python -c "import yt_dlp" 2>/dev/null; then
  install_requirements
else
  echo
  echo "Check for downloader updates first?"
  echo "(Worth doing if downloads have started failing. TikTok and YouTube change often.)"
  ans=""
  read -t 10 -n 1 -p "Press y to check, or any other key (or wait 10 seconds) to skip: " ans
  echo
  if [ "$ans" = "y" ] || [ "$ans" = "Y" ]; then install_requirements; else echo "Skipping update check."; fi
fi

# YouTube needs ffmpeg to join video and audio. Install the bundled one if it is missing (a few seconds, once).
if ! python -c "import imageio_ffmpeg" 2>/dev/null; then
  echo "Installing the video-joining helper (ffmpeg)..."
  pip install -q imageio-ffmpeg || echo "Could not install it. You can instead run: brew install ffmpeg"
fi

python coding_desk.py
