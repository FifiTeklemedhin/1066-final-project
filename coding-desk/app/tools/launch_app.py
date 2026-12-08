#!/usr/bin/env python3
"""
What "Coding Desk.app" runs (macOS): set up the downloader the first time, start Coding Desk with no Terminal window,
open the browser. The app's own script only finds Python and hands over to this file, because macOS lets Python
(not a new, unsigned app) read folders like Desktop and Documents.
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent          # coding-desk/app: the program
PORT = int(os.environ.get("CD_PORT", "8766"))
URL = f"http://127.0.0.1:{PORT}/"
LOG = Path.home() / "Library" / "Logs" / "Coding Desk.log"
VENV_PY = DIR / ".venv" / "bin" / "python"
STAMP = DIR / ".venv" / ".downloader_updated"
PRIVACY = "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders"


def osa(script: str) -> str:
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return r.stdout


def note(msg: str):
    osa(f'display notification "{msg}" with title "Coding Desk"')


def dialog(msg: str, buttons=("OK",)) -> str:
    b = ", ".join(f'"{x}"' for x in buttons)
    return osa(f'display dialog "{msg}" with title "Coding Desk" buttons {{{b}}} default button 1 with icon note')


def running() -> bool:
    try:
        with urllib.request.urlopen(URL, timeout=2) as r:
            return b"<title>Coding Desk" in r.read(4000)
    except Exception:
        return False


def blocked_help():
    r = dialog("macOS isn't letting Coding Desk read its folder (it's in a protected place like Desktop or Documents).\\n\\n"
               "Either allow it: System Settings > Privacy & Security > Files and Folders (or Full Disk Access) > turn on Python, "
               "or move the coding-desk folder to your home folder and open the app again.",
               ("Open Privacy Settings", "OK"))
    if "Open Privacy" in r:
        subprocess.run(["open", PRIVACY])


def open_browser():
    """Open Coding Desk in Chrome if it's installed (video playback is tested there), else the default browser."""
    if subprocess.run(["open", "-a", "Google Chrome", URL], capture_output=True).returncode != 0:
        subprocess.run(["open", URL])


def run(cmd, **kw) -> bool:
    with open(LOG, "a") as log:
        return subprocess.run(cmd, stdout=log, stderr=log, cwd=DIR, **kw).returncode == 0


def main():
    try:
        if not (DIR / "coding_desk.py").is_file():
            dialog("Keep Coding Desk.app inside the coding-desk folder (next to the app folder), then open it again.")
            return 1
    except PermissionError:
        blocked_help(); return 1
    if running():                                     # already open: just bring it back
        open_browser(); return 0
    ok_venv = VENV_PY.exists() and subprocess.run([str(VENV_PY), "-c", "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"],
                                                  capture_output=True).returncode == 0
    if not ok_venv:
        note("Setting up Coding Desk for the first time (about a minute)...")
        if not run([sys.executable, "-m", "venv", "--clear", str(DIR / ".venv")]):
            dialog("Coding Desk couldn't set itself up. Details: ~/Library/Logs/Coding Desk.log"); return 1
    has = subprocess.run([str(VENV_PY), "-c", "import yt_dlp, imageio_ffmpeg"], capture_output=True).returncode == 0
    stale = not STAMP.exists() or time.time() - STAMP.stat().st_mtime > 14 * 86400      # TikTok and YouTube change often
    if not has or stale:
        note("Installing the video downloader (about a minute)..." if not has else "Updating the video downloader...")
        if run([str(VENV_PY), "-m", "pip", "install", "-q", "--upgrade", "-r", "requirements.txt"]):
            STAMP.touch()
        elif not has:
            note("Couldn't install the downloader (no internet?). Coding works; collecting will once it installs.")
    note("Starting Coding Desk...")
    with open(LOG, "a") as log:
        subprocess.Popen([str(VENV_PY), str(DIR / "coding_desk.py")], cwd=DIR, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                         start_new_session=True,       # keeps running after this launcher exits
                         env={**os.environ, "CD_NO_BROWSER": "1"})   # this launcher opens the browser, not the server
    for _ in range(80):
        if running():
            open_browser(); return 0
        time.sleep(0.25)
    if "Operation not permitted" in LOG.read_text(errors="replace")[-3000:]:
        blocked_help()
    else:
        dialog("Coding Desk didn't start. Details: ~/Library/Logs/Coding Desk.log")
    return 1


if __name__ == "__main__":
    sys.exit(main())
