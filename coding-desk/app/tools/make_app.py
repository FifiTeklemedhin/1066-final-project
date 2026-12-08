#!/usr/bin/env python3
"""
Build "Coding Desk.app" (macOS): a double-clickable app that starts Coding Desk with no Terminal window.
Run from coding-desk/app/:   python3 tools/make_app.py
It writes coding-desk/Coding Desk.app. Keep the app inside the coding-desk folder (it runs the code in app/).

The app needs Python 3.10+ on the Mac (python.org's installer). On first launch it installs the video downloader
into coding-desk/app/.venv (about a minute, with a notification), then refreshes it every two weeks.
"""
import math
import os
import plistlib
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent        # coding-desk/app
BUNDLE = APP_DIR.parent / "Coding Desk.app"            # coding-desk/Coding Desk.app

LAUNCHER = r'''#!/bin/bash
# Coding Desk.app: find Python 3.10+, then hand over to tools/launch_app.py, which does the rest. (macOS lets Python,
# not a new unsigned app, read protected folders like Desktop, so this script touches no files in the project.)
BUNDLE="${0%/Contents/MacOS/*}"; DIR="${BUNDLE%/*}"
LOG="$HOME/Library/Logs/Coding Desk.log"; mkdir -p "$HOME/Library/Logs"; echo "--- $(date) launch" >>"$LOG"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$PATH"
dialog() { osascript -e "display dialog \"$1\" with title \"Coding Desk\" buttons {$2} default button 1 with icon note" 2>/dev/null; }
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  p="$(command -v "$c" 2>/dev/null)"; [ -n "$p" ] || continue
  if [ "$p" = "/usr/bin/python3" ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi   # would pop up an install prompt
  if "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then PY="$p"; break; fi
done
if [ -z "$PY" ]; then
  r="$(dialog "Coding Desk needs Python 3.10 or newer, which isn't on this Mac yet.\n\nInstall it from python.org (the standard installer), then open Coding Desk again." '"Get Python", "Cancel"')"
  case "$r" in *"Get Python"*) open "https://www.python.org/downloads/" ;; esac
  exit 1
fi
"$PY" "$DIR/app/tools/launch_app.py" >>"$LOG" 2>&1
rc=$?
if [ $rc -ne 0 ] && tail -5 "$LOG" | grep -q "Operation not permitted"; then
  r="$(dialog "macOS isn't letting Coding Desk read its folder (it's in a protected place like Desktop or Documents).\n\nAllow Python in System Settings > Privacy & Security > Files and Folders, or move the coding-desk folder to your home folder." '"Open Privacy Settings", "OK"')"
  case "$r" in *"Open Privacy"*) open "x-apple.systempreferences:com.apple.preference.security?Privacy_FilesAndFolders" ;; esac
fi
exit $rc
'''


# ---------- the icon, drawn here so no image tools or files are needed
def _rrect(x, y, x0, y0, x1, y1, r):
    """Signed distance to a rounded rectangle (negative inside)."""
    cx, cy = min(max(x, x0 + r), x1 - r), min(max(y, y0 + r), y1 - r)
    if x0 + r <= x <= x1 - r or y0 + r <= y <= y1 - r:
        return max(x0 - x, x - x1, y0 - y, y - y1)
    return math.hypot(x - cx, y - cy) - r


def _tri(x, y, pts):
    d = -1e9
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        nx, ny = by - ay, ax - bx
        ln = math.hypot(nx, ny)
        d = max(d, ((x - ax) * nx + (y - ay) * ny) / ln)
    return d


def icon_png(size=1024) -> bytes:
    s = size / 1024
    bg, paper, orange = (20, 32, 43), (246, 244, 239), (217, 72, 15)    # the app's navy, paper and orange
    play = [(452 * s, 348 * s), (452 * s, 552 * s), (618 * s, 450 * s)]
    if _tri(500 * s, 450 * s, play) > 0:              # keep the triangle's winding consistent
        play = play[::-1]
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            a = min(1, max(0, 0.5 - _rrect(px, py, 100 * s, 100 * s, 924 * s, 924 * s, 190 * s)))
            r, g, b = bg
            for shape, col in ((_rrect(px, py, 214 * s, 248 * s, 810 * s, 652 * s, 46 * s), paper),
                               (_tri(px, py, play), bg),
                               (_rrect(px, py, 214 * s, 706 * s, 640 * s, 748 * s, 21 * s), orange),
                               (_rrect(px, py, 214 * s, 786 * s, 500 * s, 828 * s, 21 * s), orange)):
                k = min(1, max(0, 0.5 - shape))
                if k:
                    r, g, b = (round(r + (c - r) * k) for c, r in zip(col, (r, g, b)))
            rows += bytes((r, g, b, round(255 * a)))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def build_icns(dest: Path):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "icon_1024.png"
        base.write_bytes(icon_png(1024))
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        for px in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                out = iconset / (f"icon_{px}x{px}" + ("@2x" if scale == 2 else "") + ".png")
                subprocess.run(["sips", "-z", str(px * scale), str(px * scale), str(base), "--out", str(out)], check=True, capture_output=True)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(dest)], check=True)


APPLET = r'''-- Coding Desk.app: macOS asks once for permission to read the coding-desk folder, then this runs the launcher.
set appPath to POSIX path of (path to me)
set dirPath to do shell script "dirname " & quoted form of appPath
try
	do shell script quoted form of (appPath & "Contents/Resources/launch.sh") & " " & quoted form of dirPath
end try
'''


def main():
    """An AppleScript applet (built with Apple's osacompile), so macOS shows its normal one-time folder-access prompt for
    "Coding Desk" and everything the app starts inherits that permission. The applet runs launch.sh (find Python), which
    runs tools/launch_app.py (setup, start, open the browser)."""
    if BUNDLE.exists():
        shutil.rmtree(BUNDLE)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "CodingDesk.applescript"
        src.write_text(APPLET)
        subprocess.run(["osacompile", "-o", str(BUNDLE), str(src)], check=True)
    res = BUNDLE / "Contents" / "Resources"
    launcher = res / "launch.sh"
    launcher.write_text(LAUNCHER.replace('BUNDLE="${0%/Contents/MacOS/*}"; DIR="${BUNDLE%/*}"', 'DIR="$1"'))
    launcher.chmod(0o755)
    info_path = BUNDLE / "Contents" / "Info.plist"
    with open(info_path, "rb") as f:
        info = plistlib.load(f)
    info.pop("CFBundleIconName", None)                # use our .icns, not the applet's built-in icon set
    (res / "Assets.car").unlink(missing_ok=True)
    info.update({"CFBundleName": "Coding Desk", "CFBundleDisplayName": "Coding Desk", "CFBundleIdentifier": "local.codingdesk.launcher",
                 "CFBundleShortVersionString": "1.0", "CFBundleIconFile": "applet",
                 "NSDesktopFolderUsageDescription": "Coding Desk keeps your videos and coding in its own folder.",
                 "NSDocumentsFolderUsageDescription": "Coding Desk keeps your videos and coding in its own folder.",
                 "NSDownloadsFolderUsageDescription": "Coding Desk keeps your videos and coding in its own folder."})
    with open(info_path, "wb") as f:
        plistlib.dump(info, f)
    try:
        build_icns(res / "applet.icns")               # replaces the generic script icon
    except Exception as e:                            # sips/iconutil are macOS-only: the app still works with the default icon
        print("Icon skipped:", e)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(BUNDLE)], capture_output=True)   # local ad-hoc signature
    os.utime(BUNDLE)                                  # nudge Finder to show the new icon
    print(f"Built {BUNDLE}")
    print("Double-click it to start Coding Desk. The first time, macOS asks to let it read this folder: click OK.")
    print("Keep it inside the coding-desk folder; you can drag it to the Dock.")


if __name__ == "__main__":
    main()
