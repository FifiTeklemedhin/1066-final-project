#!/bin/bash
# Double-click me (Mac). First run installs the downloader (~1 minute), later runs start instantly.
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is needed. Install it from https://www.python.org/downloads/ then double-click this file again."
  read -n 1 -s -r -p "Press any key to close"; exit 1
fi
if [ ! -d .venv ]; then
  echo "First-time setup..."
  python3 -m venv .venv || { echo "Could not create environment."; read -n 1 -s -r; exit 1; }
fi
source .venv/bin/activate
echo "Checking for downloader updates (TikTok changes often)..."
pip install -q --upgrade "yt-dlp[default,curl-cffi]" 2>/dev/null || pip install -q --upgrade "yt-dlp[default]"
python app.py
