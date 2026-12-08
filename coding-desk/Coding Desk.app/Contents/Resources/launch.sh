#!/bin/bash
# Coding Desk.app: find Python 3.10+, then hand over to tools/launch_app.py, which does the rest. (macOS lets Python,
# not a new unsigned app, read protected folders like Desktop, so this script touches no files in the project.)
DIR="$1"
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
