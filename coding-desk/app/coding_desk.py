#!/usr/bin/env python3
"""
Coding Desk - collect TikTok and YouTube videos, then watch, pause, type a note, and it is coded into a spreadsheet.

  * Collect tab: paste links (or YouTube search keywords). Videos, details, captions and comments are saved
    into ./library/tiktok/ and ./library/youtube/ (see collectors/). Needs yt-dlp: coding.command installs it.
  * Code tab: press N (or just start typing) while a video plays: the video pauses and the timestamp is
    captured. Codes form a tree (Humor > Dark humor), with colors, hotkeys and a type-to-search picker.
    Describe each video as a whole with your own "video properties" (uses music? AI? emotional tone?).
  * Everything autosaves to ./coding_data/ as separate, joinable files: videos.csv (one row per video),
    coded_notes.csv (one row per note) and codebook.csv.

It codes the videos in ./library, or any folder of videos you point it at in Settings.

Safety: runs only on your own computer (127.0.0.1), needs a random per-launch token,
refuses requests from other websites, and only serves video/caption files from the
library folder. Coding needs no internet; only the Collect tab goes online.
"""
import csv
import html
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

try:                                    # the Collect tab: TikTok and YouTube downloaders (need yt-dlp, see requirements.txt)
    from collectors import tiktok as _tiktok, youtube as _youtube
    COLLECTORS = {"tiktok": _tiktok, "youtube": _youtube}
    COLLECT_ERROR = ""
except Exception as e:                  # coding still works without them
    COLLECTORS, COLLECT_ERROR = {}, f"{type(e).__name__}: {e}"

HOST = "127.0.0.1"
PORT = int(os.environ.get("CD_PORT", "8766"))
ROOT = Path(__file__).resolve().parent              # coding-desk/app: the program itself
HOME = ROOT.parent                                  # coding-desk: what people see (the launchers, the guide, projects/)
PROJECTS_DIR = HOME / "projects"
MAIN_DIR = PROJECTS_DIR / "main"                    # the built-in "Main project"
DATA_DIR = MAIN_DIR / "coding_data"
DATA_FILE = DATA_DIR / "coding_data.json"
NOTES_FILE = DATA_DIR / "coded_notes.csv"
CODEBOOK_FILE = DATA_DIR / "codebook.csv"
VIDEOS_FILE = DATA_DIR / "videos.csv"
OLD_EXPORTS = (DATA_DIR / "coding_export.csv", DATA_DIR / "videos_export.csv")   # names used by earlier versions
CODEBOOK_LOG_FILE = DATA_DIR / "codebook_changes.csv"
LIBRARY_DIR = MAIN_DIR / "library"   # the Collect tab saves here: library/tiktok/..., library/youtube/...
PLATFORM_DIRS = ("tiktok", "youtube")
# Projects: each has its own coding data and its own video library, in projects/<id>/ (or a folder the researcher chose).
# APP_SETTINGS (kept inside app/, per computer) remembers which one is open.
APP_SETTINGS = ROOT / "app_settings.json"
PROJECT = "main"
TOKEN = secrets.token_urlsafe(24)
VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v", ".mkv"}
COL_TYPES = ("bool", "text", "number", "choice")
CODE_PALETTE = ["#d9480f", "#1971c2", "#2f9e44", "#9c36b5", "#e8a900", "#0c8599", "#c2255c", "#5f3dc4", "#495057", "#a61e4d"]
MAX_CODE_DEPTH = 4            # a code, its sub-code, its sub-sub-code, ...

# Metadata a researcher can choose to see and to have added to every exported row.
# (key, label, group, hint). Keys double as the CSV column names.
META_CATALOG = [
    ("platform", "Platform", "About the video", "TikTok or YouTube"),
    ("creator_handle", "Creator handle", "About the video", "Like @name"),
    ("creator_name", "Creator display name", "About the video", ""),
    ("title", "Title or caption (short)", "About the video", "First 120 characters"),
    ("description", "Full caption or description", "About the video", "Can be long"),
    ("hashtags", "Hashtags", "About the video", "Found in the caption"),
    ("tags", "YouTube tags", "About the video", "YouTube only"),
    ("category", "YouTube category", "About the video", "YouTube only"),
    ("language", "Language", "About the video", "Only when the platform reports one"),
    ("url", "Link to the original", "About the video", ""),
    ("video_id", "Video ID", "About the video", ""),
    ("posted_at", "Posted: date and time (UTC)", "Dates", ""),
    ("posted_date", "Posted: date only", "Dates", "Handy for sorting"),
    ("posted_month", "Posted: year and month", "Dates", "Handy for comparing across time"),
    ("scraped_at", "Date collected (scraped)", "Dates", "When the collector saved it"),
    ("views", "Views", "Engagement", ""),
    ("likes", "Likes", "Engagement", ""),
    ("comments_count", "Comment count", "Engagement", ""),
    ("shares", "Shares", "Engagement", "TikTok only"),
    ("saves", "Saves", "Engagement", "TikTok only"),
    ("subscribers", "Channel subscribers", "Engagement", "YouTube only"),
    ("duration_sec", "Length (seconds)", "Format", ""),
    ("sound", "Sound or music", "Format", "TikTok only"),
]
META_KEYS = [c[0] for c in META_CATALOG]
META_PRESETS = {
    "recommended": ["platform", "creator_handle", "posted_at", "scraped_at", "title", "hashtags", "views", "likes", "url"],
    "minimal": ["platform", "creator_handle", "posted_at", "scraped_at"],
    "everything": list(META_KEYS),
}
META_PRESETS = {name: [k for k in META_KEYS if k in set(keys)] for name, keys in META_PRESETS.items()}   # catalog order

DEFAULT_SETTINGS = {
    "coder_name": "",
    "library_path": "",          # blank = auto-detect the collector's downloads folder
    "empty_bool": "0",           # what an unticked yes/no column becomes: 0 | FALSE | no | blank
    "empty_number": "blank",     # blank | 0
    "empty_text": "blank",       # blank | NA
    "seek_step": 5,              # seconds for the arrow keys
    "pause_on_typing": True,     # start typing -> pause + capture the time
    "resume_after_save": True,   # keep watching after you save a note
    "metadata_fields": list(META_PRESETS["recommended"]),   # which metadata to show and export
    "setup_done": False,         # False until the person has chosen their metadata (first-run screen)
    "repeat_video_info": False,  # True = also copy each video's metadata + properties onto every note row (one flat sheet)
    "rollup_codes": True,        # True = coding a sub-code (Dark humor) also counts toward its parent (Humor) in the exports
    "column_names": "full",      # full = 'Humor > Dark humor' | short = humor_dark_humor (safe for R / Stata)
    "blind_coding": False,       # True = each coder sees only their own notes, properties and progress (independent coding)
}
# Video properties: questions about the video as a whole (a "property sheet" for each video), unlike note codes
# which tag a single moment. These three are starter examples; they can be edited or deleted.
DEFAULT_PROPERTIES = [
    {"id": "p_music", "name": "Uses music", "type": "bool", "choices": [], "definition": "Music or a trending sound is part of the video"},
    {"id": "p_ai", "name": "AI-generated or AI voice", "type": "bool", "choices": [], "definition": "Any sign that images, video or the voice were made with AI"},
    {"id": "p_tone", "name": "Emotional tone", "type": "choice", "choices": ["Neutral", "Humorous", "Angry", "Sad", "Hopeful", "Other"], "definition": "The overall emotional feel"},
]
DEFAULT_COLUMNS = [
    {"id": "c_theme1", "name": "Theme 1", "type": "bool", "choices": [], "definition": "", "parent": "", "color": CODE_PALETTE[0], "hotkey": 1},
    {"id": "c_theme2", "name": "Theme 2", "type": "bool", "choices": [], "definition": "", "parent": "", "color": CODE_PALETTE[1], "hotkey": 2},
    {"id": "c_theme3", "name": "Theme 3", "type": "bool", "choices": [], "definition": "", "parent": "", "color": CODE_PALETTE[2], "hotkey": 3},
]

lock = threading.RLock()
state = {}
EXPORT_PROBLEM = ""            # set when the CSVs in coding_data couldn't be updated; shown in the app


# ------------------------------------------------------------------ codes: a tree of yes/no columns
def normalize_codes(cols: list) -> list:
    """Bring older codebooks up to date: every yes/no column is a code with a parent, color and hotkey.
    Older versions used Alt+1..9 for the first nine columns, so those become each code's hotkey."""
    legacy = not any("hotkey" in c for c in cols if c.get("type") == "bool")
    n_key, n_root = 0, 0
    for c in cols:
        if c.get("type") != "bool":
            for k in ("parent", "color", "hotkey"):
                c.pop(k, None)
            continue
        c.setdefault("parent", "")
        if legacy:
            n_key += 1
            c["hotkey"] = n_key if n_key <= 9 else None
        else:
            c.setdefault("hotkey", None)
        if not c["parent"]:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", c.get("color") or ""):
                c["color"] = CODE_PALETTE[n_root % len(CODE_PALETTE)]
            n_root += 1
        else:
            c.setdefault("color", "")
    return cols


def code_tables(cols: list):
    """(by_id, path_of, ancestors_of) for the yes/no codes. path_of['c_x'] is 'Humor > Dark humor'."""
    by_id = {c["id"]: c for c in cols if c.get("type") == "bool"}
    path_of, anc = {}, {}
    for cid, c in by_id.items():
        names, ids, cur, seen = [], [], c, set()
        while cur is not None and cur["id"] not in seen:
            seen.add(cur["id"])
            names.append((cur.get("name") or "").strip() or "code")
            ids.append(cur["id"])
            cur = by_id.get(cur.get("parent") or "")
        path_of[cid] = " > ".join(reversed(names))
        anc[cid] = ids[1:]
    return by_id, path_of, anc


def applied_codes(vals: dict, by_id: dict, anc: dict, rollup: bool):
    """(direct, effective): the codes ticked on a note, and those plus their ancestors when roll-up is on."""
    direct = {cid for cid, v in (vals or {}).items() if v is True and cid in by_id}
    eff = set(direct)
    if rollup:
        for cid in direct:
            eff.update(anc.get(cid, []))
    return direct, eff


# ------------------------------------------------------------------ storage
def load_state():
    global state
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    data = {}
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except Exception:
            bak = DATA_FILE.with_suffix(".json.bak")
            if bak.exists():
                data = json.loads(bak.read_text(encoding="utf-8"))
    settings = dict(DEFAULT_SETTINGS)
    settings.update(data.get("settings", {}))
    chosen = set(map(str, settings.get("metadata_fields") or []))
    settings["metadata_fields"] = [k for k in META_KEYS if k in chosen]
    state = {
        "settings": settings,
        "columns": normalize_codes(data.get("columns") or json.loads(json.dumps(DEFAULT_COLUMNS))),
        "properties": data["properties"] if "properties" in data else json.loads(json.dumps(DEFAULT_PROPERTIES)),
        "videos": data.get("videos", {}),
        "archive": data.get("archive", []),               # removed codes / fields / properties, restorable
        "codebook_log": data.get("codebook_log", []),     # every codebook change: the audit trail
        "schema_version": int(data.get("schema_version", 0)),   # bumps on each codebook save (stale-tab check)
        "imports": data.get("imports", []),               # coder files merged into this project
    }


def save_state():
    with lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = DATA_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        if DATA_FILE.exists():
            shutil.copy2(DATA_FILE, DATA_FILE.with_suffix(".json.bak"))
        os.replace(tmp, DATA_FILE)
    schedule_exports()


_export_timer = None


def schedule_exports(delay: float = 0.8):
    """Rebuild the spreadsheets shortly after a save, in the background: the coding itself is already safe in the JSON,
    and a burst of saves (coding fast) becomes one rebuild instead of one per note."""
    global _export_timer
    with lock:
        if _export_timer:
            _export_timer.cancel()
        _export_timer = threading.Timer(delay, write_exports)
        _export_timer.daemon = True
        _export_timer.start()


def flush_exports():
    """Write any pending spreadsheet rebuild now (on quit)."""
    global _export_timer
    t = _export_timer
    if t and t.is_alive():
        t.cancel()
        write_exports()


def write_exports():
    with lock:
        # The spreadsheets are rebuilt from the JSON. If that fails, the coding is still safe in the JSON, but the CSVs
        # are stale: say so in the app (and the terminal) instead of failing quietly.
        global EXPORT_PROBLEM, _export_timer
        _export_timer = None
        problem = ""
        try:
            NOTES_FILE.write_bytes(build_export())
            CODEBOOK_FILE.write_bytes(build_codebook())
            if state.get("codebook_log"):
                CODEBOOK_LOG_FILE.write_bytes(build_codebook_log())
            for old in OLD_EXPORTS:                          # earlier versions' files would now be stale copies
                if old.exists():
                    old.unlink()
            vids = build_videos_export(max_videos=3000)       # skipped automatically for very large libraries
            if vids is not None:
                VIDEOS_FILE.write_bytes(vids)
            else:
                problem = ("videos.csv is no longer updated automatically (over 3,000 videos). Use Download > Videos (CSV) "
                           "to get a current copy.")
        except PermissionError as e:
            problem = (f"Couldn't update the spreadsheets in coding_data ({Path(e.filename or '').name or 'a file'} is locked; "
                       "is it open in Excel?). Your coding itself is saved. Close the file, then make any change to update them.")
        except Exception as e:
            problem = (f"Couldn't update the spreadsheets in coding_data ({type(e).__name__}: {str(e)[:160]}). "
                       "Your coding itself is saved; use the Download menu for current copies.")
        if problem and problem != EXPORT_PROBLEM:
            print("WARNING:", problem)
        EXPORT_PROBLEM = problem


# ------------------------------------------------------------------ library
def library_root() -> Path:
    """Where videos are read from: the built-in library (what the Collect tab saves), unless Settings names another folder."""
    s = (state["settings"].get("library_path") or "").strip()
    if s:
        return Path(s).expanduser()
    return LIBRARY_DIR


def platform_home(p: Path, root: Path):
    """The collector folder a video was saved under (library/tiktok or library/youtube), if any: it holds metadata.csv."""
    try:
        first = p.relative_to(root).parts[0]
    except (ValueError, IndexError):
        return None
    home = root / first
    return home if first in PLATFORM_DIRS and home.is_dir() else None


def rel_parts(p: Path, root: Path) -> tuple:
    """The video's path inside its collector folder: (creator, file) for TikTok, (channel, post time, file) for YouTube."""
    home = platform_home(p, root)
    return p.relative_to(home or root).parts


_meta_cache = {}


def _details(p: Path) -> dict:
    """What the platform told the collector about this video: YouTube's details.json, or TikTok's <id>.info.json."""
    for d in (p.parent / "details.json", p.with_name(p.stem + ".info.json")):
        try:
            key = (str(d), d.stat().st_mtime)
        except OSError:
            continue
        try:
            if key not in _meta_cache:
                _meta_cache[key] = json.loads(d.read_text(encoding="utf-8"))
            return _meta_cache[key]
        except Exception:
            return {}
    return {}


def detect_platform(info: dict) -> str:
    ek = (str(info.get("extractor_key", "")) + " " + str(info.get("extractor", ""))).lower()
    host = (urlparse(str(info.get("webpage_url", "") or "")).hostname or "").lower()
    if "tiktok" in ek or "tiktok" in host:
        return "TikTok"
    if "youtube" in ek or "youtube" in host or host == "youtu.be":
        return "YouTube"
    return ""


def local_to_utc(s: str) -> str:
    """The collectors' metadata.csv records local time; show it in UTC like the post time."""
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.mktime(time.strptime(s[:19], "%Y-%m-%d %H:%M:%S"))))
    except Exception:
        return s


_scrape_cache = {}


def scrape_index(path: Path):
    """When each video was collected, read from a collector's metadata.csv."""
    try:
        key = (str(path), path.stat().st_mtime)
    except OSError:
        return {}, {}
    cache = _scrape_cache.setdefault(str(path), {"key": None, "by_folder": {}, "by_id": {}})
    if cache["key"] != key:
        by_folder, by_id = {}, {}
        try:
            with open(path, newline="", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    ca = r.get("collected_at", "")
                    if not ca or r.get("status", "ok") != "ok":
                        continue
                    if r.get("folder"):
                        by_folder[Path(r["folder"]).as_posix()] = ca
                    if r.get("id"):
                        by_id.setdefault(r["id"], ca)
        except Exception:
            pass
        cache.update(key=key, by_folder=by_folder, by_id=by_id)
    return cache["by_folder"], cache["by_id"]


def scraped_for(p: Path, root: Path, info: dict) -> str:
    """Date collected: the collector's own stamp if present, else its metadata.csv, else the file's date."""
    if info.get("scraped_at"):
        return str(info["scraped_at"])
    home = platform_home(p, root) or root.parent       # older layout: metadata.csv sat next to a downloads folder
    by_folder, by_id = scrape_index(home / "metadata.csv")
    try:
        folder = p.parent.relative_to(home).as_posix()
    except ValueError:
        folder = ""
    ca = by_folder.get(folder) or by_id.get(str(info.get("id", "")))
    if ca:
        return local_to_utc(ca)
    try:
        mt = (p.parent / "details.json").stat().st_mtime
    except OSError:
        try:
            mt = p.stat().st_mtime
        except OSError:
            return ""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(mt))


def meta_for(p: Path, root: Path) -> dict:
    info = _details(p)
    rp = rel_parts(p, root)
    in_folder = len(rp) >= (2 if platform_home(p, root) else 3)     # the first folder is the creator's
    if detect_platform(info) == "YouTube":       # the handle (without @), like TikTok's, so lists group consistently
        creator = str(info.get("uploader_id") or "").lstrip("@") or info.get("uploader") or ""
    else:
        creator = info.get("uploader") or ""
    creator = creator or (rp[0] if in_folder else "")
    ts = info.get("timestamp")
    posted = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts)) if ts else ""
    if not posted and len(rp) >= 3 and re.match(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}", rp[-2]):
        posted = rp[-2][:10] + " " + rp[-2][11:19].replace("-", ":")
    if str(info.get("extractor_key", "")).lower().startswith("youtube") and info.get("title"):
        desc = info["title"]
    else:
        desc = info.get("description") or info.get("title") or p.stem
    return {
        "creator": creator, "posted": posted, "description": desc,
        "id": str(info.get("id", "")), "url": info.get("webpage_url", ""),
        "name": info.get("channel", ""),
        "platform": detect_platform(info), "scraped": scraped_for(p, root, info),
    }


def full_meta(p: Path, root: Path) -> dict:
    """Every catalog field for one video (blank when the platform doesn't provide it)."""
    info, m = _details(p), meta_for(p, root)
    platform = m["platform"]
    desc = str(info.get("description") or "")
    title = str(info.get("title") or desc)
    rp = rel_parts(p, root)
    if platform == "YouTube":
        handle = info.get("uploader_id") or ""
        name = info.get("uploader") or info.get("channel") or ""
    else:
        handle = info.get("uploader") or ""
        name = info.get("channel") or ""
    if not handle and len(rp) >= (2 if platform_home(p, root) else 3):
        handle = rp[0]
    if handle and not str(handle).startswith("@"):
        handle = "@" + str(handle)
    tags_in_text = re.findall(r"#([^\s#@.,!?;:()\"']+)", title + " " + desc)
    sound = " - ".join(x for x in (str(info.get("track") or ""), ", ".join(info.get("artists") or []) or str(info.get("artist") or "")) if x)
    yt = platform == "YouTube"
    tt = platform == "TikTok"
    out = {
        "platform": platform, "creator_handle": handle, "creator_name": name,
        "title": re.sub(r"\s+", " ", title).strip()[:120], "description": desc,
        "hashtags": " ".join("#" + t for t in dict.fromkeys(tags_in_text)),
        "tags": "; ".join(info.get("tags") or []) if yt else "",
        "category": "; ".join(info.get("categories") or []) if yt else "",
        "language": info.get("language") or "",
        "url": info.get("webpage_url") or "", "video_id": str(info.get("id", "")),
        "posted_at": m["posted"], "posted_date": m["posted"][:10], "posted_month": m["posted"][:7],
        "scraped_at": m["scraped"],
        "views": info.get("view_count"), "likes": info.get("like_count"), "comments_count": info.get("comment_count"),
        "shares": info.get("repost_count") if tt else None, "saves": info.get("save_count") if tt else None,
        "subscribers": info.get("channel_follower_count") if yt else None,
        "duration_sec": info.get("duration"), "sound": sound if tt else "",
    }
    return {k: ("" if v is None else v) for k, v in out.items()}


def scan_library() -> list:
    root = library_root()
    out = []
    if not root.is_dir():
        return out
    n = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in sorted(filenames):
            if Path(fn).suffix.lower() in VIDEO_EXT:
                p = Path(dirpath) / fn
                rel = p.relative_to(root).as_posix()
                m = meta_for(p, root)
                v = state["videos"].get(rel, {})
                out.append({"key": rel, "creator": m["creator"], "posted": m["posted"],
                            "description": m["description"][:140], "notes": len(visible_notes(v)) if v else 0,
                            "done": done_for(v, me()) if v else False, "platform": m["platform"], "scraped": m["scraped"],
                            "props": v.get("props", {})})
                n += 1
                if n > 20000:
                    break
    out.sort(key=lambda x: (x["creator"].lower(), x["posted"]), reverse=False)
    return out


def resolve_video(rel: str):
    root = library_root().resolve()
    try:
        p = (root / rel).resolve()
    except Exception:
        return None
    if p.is_file() and p.suffix.lower() in VIDEO_EXT and (root == p.parent or root in p.parents):
        return p
    return None


def parse_captions(text: str) -> list:
    cues, recent = [], []
    rx = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})")
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = [l for l in block.split("\n") if l.strip()]
        for i, l in enumerate(lines):
            m = rx.search(l)
            if not m:
                continue
            g = m.groups()
            a = int(g[0] or 0) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3]) / 1000
            b = int(g[4] or 0) * 3600 + int(g[5]) * 60 + int(g[6]) + int(g[7]) / 1000
            texts = [re.sub(r"\s*>>\s*", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip() for x in lines[i + 1:]]   # >> marks a new speaker
            texts = [t for t in texts if t]
            fresh = [t for t in texts if t not in recent]       # rolling captions repeat the previous line
            recent = (recent + texts)[-3:]
            txt = " ".join(fresh).strip()
            if txt:
                cues.append({"start": round(a, 2), "end": round(b, 2), "text": txt})
            break
        if len(cues) > 5000:
            break
    return cues


def captions_for(p: Path) -> list:
    files = sorted(p.parent.glob("*.vtt")) + sorted(p.parent.glob("*.srt"))
    mine = [f for f in files if f.name.startswith(p.stem + ".") or f.name.startswith("captions")]
    others = [f for f in p.parent.iterdir() if f.suffix.lower() in VIDEO_EXT and f != p] if not mine else []
    files = mine if mine or others else files        # a folder of several videos: never show another video's captions
    files.sort(key=lambda f: (not f.name.startswith("captions"), f.name))
    for f in files:
        try:
            cues = parse_captions(f.read_text(encoding="utf-8", errors="replace"))
            if cues:
                return cues
        except Exception:
            pass
    return []


# ------------------------------------------------------------------ export
# ------------------------------------------------------------------ spreadsheet safety
_FORMULA_START = re.compile(r"^[=+\-@\t\r]")
_PLAIN_NUMBER = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


def sheet_safe(v):
    """Text starting with = + - @ can run as a formula when a CSV is opened in Excel or Sheets (collected comments and
    notes are untrusted). Prefix such text with an apostrophe so it shows as text; plain numbers like -0.5 are left alone."""
    if isinstance(v, str) and v and _FORMULA_START.match(v) and not _PLAIN_NUMBER.match(v.strip()):
        return "'" + v
    return v


class SafeCSV:
    """csv.writer that neutralizes formula-like text in every cell."""
    def __init__(self, buf):
        self.w = csv.writer(buf)

    def writerow(self, row):
        self.w.writerow([sheet_safe(x) for x in row])


def sheet_safe_csv(data: bytes) -> bytes:
    """Re-write a CSV file's bytes with formula-like text neutralized (for the collectors' raw spreadsheets)."""
    import io
    text = data.decode("utf-8-sig", errors="replace")
    buf = io.StringIO()
    w = SafeCSV(buf)
    for row in csv.reader(io.StringIO(text)):
        w.writerow(row)
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def bool_strings(settings):
    e = settings.get("empty_bool", "0")
    return {"0": ("1", "0"), "FALSE": ("TRUE", "FALSE"), "no": ("yes", "no"), "blank": ("1", "")}.get(e, ("1", "0"))


def fmt_clock(t):
    tt = int(round(float(t) * 10))
    m, s = divmod(tt, 600)
    return f"{m}:{s / 10:04.1f}"


def cell_value(col, val, settings):
    yes, no = bool_strings(settings)
    if col["type"] == "bool":
        return yes if val is True else no
    if col["type"] == "number":
        if val is None or val == "":
            return "0" if settings.get("empty_number") == "0" else ""
        return str(int(val)) if float(val) == int(val) else str(val)
    if val is None or val == "":
        return "NA" if settings.get("empty_text") == "NA" else ""
    return str(val)


def fixed_headers():
    return {"coder", "coders", "properties_by", "finished_by", "video_folder", "video_file", "screenshots", "timestamp", "timestamp_sec", "note", "codes", "video_memo", "video_memo_by_coder", "noted_at",
            "status", "notes_count"} | set(META_KEYS)


def safe_name(text: str, maxlen: int = 32) -> str:
    """A column name R and Stata accept: lowercase letters, digits and _, starting with a letter, at most 32 characters."""
    out = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_") or "x"
    if not out[0].isalpha():
        out = "v_" + out
    return out[:maxlen].rstrip("_")


def _unique(base: str, taken: set, maxlen: int = 32) -> str:
    cand, n = base[:maxlen].rstrip("_"), 2
    while cand in taken:
        suf = f"_{n}"
        cand, n = base[:maxlen - len(suf)].rstrip("_") + suf, n + 1
    taken.add(cand)
    return cand


def short_names(cols) -> dict:
    """{column id: short name} for codes and note fields. A sub-code is its top-level code's first word plus its own
    name (Polarizing rhetoric > Out-group derogation > Mockery -> polarizing_mockery), so names stay short and readable."""
    by_id, _, anc = code_tables(cols)
    taken = {h.lower() for h in fixed_headers()} | set(META_KEYS)
    out = {}
    for c in cols:
        if c["type"] == "bool" and anc.get(c["id"]):
            top = by_id[anc[c["id"]][-1]]
            base = safe_name(top["name"]).split("_")[0][:12] + "_" + safe_name(c["name"])
        else:
            base = safe_name(c["name"])
        out[c["id"]] = _unique(base, taken)
    return out


def short_mode() -> bool:
    return state["settings"].get("column_names") == "short"


def prop_headers(props, prefix=""):
    """Column names for video properties. In the videos file they are plain; on the flat notes sheet they get a
    'video_' prefix so they can't be confused with a note code of the same name."""
    if short_mode():
        taken = {h.lower() for h in fixed_headers()} | set(META_KEYS)
        return [_unique(safe_name(prefix + (p["name"] or "property")), taken) for p in props]
    taken, out = {h.lower() for h in fixed_headers()}, []
    for p in props:
        base = prefix + ((p["name"] or "").strip() or "property")
        name = base + "_prop" if base.lower() in taken else base
        cand, n = name, 2
        while cand.lower() in taken:
            cand, n = f"{name}_{n}", n + 1
        taken.add(cand.lower())
        out.append(cand)
    return out


def unique_headers(cols, avoid=()):
    """Column names for the coding columns. Yes/no codes use their full path ('Humor > Dark humor') so a sub-code
    can never be confused with another code of the same name."""
    if short_mode():
        sn, taken = short_names(cols), {h.lower() for h in avoid}
        return [_unique(sn[c["id"]], taken) for c in cols]
    _, paths, _ = code_tables(cols)
    seen, out = {}, []
    reserved = {h.lower() for h in fixed_headers()} | {h.lower() for h in avoid}
    for c in cols:
        base = (paths.get(c["id"]) if c["type"] == "bool" else c["name"]) or "column"
        base = base.strip() or "column"
        name = base + "_code" if base.lower() in reserved else base
        n = seen.get(name.lower(), 0) + 1
        seen[name.lower()] = n
        out.append(name if n == 1 else f"{name}_{n}")
    return out


def build_export() -> bytes:
    """coded_notes.csv: one row per note, with its codes. The video's own details live in videos.csv and are
    joined on video_file. (With the 'repeat video info' setting on, they are also copied onto every row.)"""
    import io
    root = library_root()
    s, cols, props = state["settings"], state["columns"], state["properties"]
    flat = bool(s.get("repeat_video_info"))
    sel = [k for k in META_KEYS if k in set(s.get("metadata_fields", []))] if flat else []
    pheads = prop_headers(props, "video_") if flat else []
    buf = io.StringIO()
    w = SafeCSV(buf)
    by_id, paths, anc = code_tables(cols)
    rollup = bool(s.get("rollup_codes", True))
    head = ["coder", "video_file", "video_folder"] + sel + pheads + ["timestamp", "timestamp_sec", "note", "codes", "screenshots"] \
        + unique_headers(cols, avoid=pheads) + (["video_memo"] if flat else []) + ["noted_at"]
    w.writerow(head)
    for key in sorted(state["videos"]):
        v = state["videos"][key]
        notes = sorted(v.get("notes", []), key=lambda n: n.get("t", 0))
        if not notes and not (flat and v.get("done")):
            continue
        folder = str(Path(key).parent.as_posix())
        mvals, pvals = [], []
        if flat:
            p = root / key
            try:
                fm = full_meta(p, root) if p.exists() else {}
            except Exception:
                fm = {}
            mvals = [fm.get(k, "") for k in sel]
            vp = v.get("props", {})
            pvals = [cell_value(pr, vp.get(pr["id"]), s) for pr in props]
        memo = [memo_for(v, primary_coder(v))] if flat else []
        if not notes:
            w.writerow([v.get("props_by", "").lower(), key, folder] + mvals + pvals + ["", "", "(no notes)", "", ""]
                       + [cell_value(c, None, s) for c in cols] + memo + [""])
        for n in notes:
            vals = n.get("vals", {})
            direct, eff = applied_codes(vals, by_id, anc, rollup)
            listed = "; ".join(paths[c["id"]] for c in cols if c["id"] in direct)
            w.writerow([(n.get("coder") or s.get("coder_name", "")).lower(), key, folder] + mvals + pvals
                       + [fmt_clock(n.get("t", 0)), round(float(n.get("t", 0)), 2), n.get("text", ""), listed, "; ".join(n.get("shots") or [])]
                       + [cell_value(c, (True if c["id"] in eff else None) if c["type"] == "bool" else vals.get(c["id"]), s) for c in cols]
                       + ([memo_for(v, n.get("coder") or s.get("coder_name", ""))] if flat else []) + [n.get("created", "")])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_videos_export(max_videos=None):
    """videos.csv: one row per video in the library: its metadata, your video properties, memo, progress, and how
    many of its notes carry each yes/no code. Join it to coded_notes.csv on video_file (unique per video;
    video_folder is not, since TikTok keeps a creator's videos in one folder).
    coders = everyone with notes on the video; properties_by = who last saved its video properties."""
    import io
    root = library_root()
    s, cols, props = state["settings"], state["columns"], state["properties"]
    keys = [x["key"] for x in scan_library()]
    if max_videos is not None and len(keys) > max_videos:
        return None
    chosen = set(s.get("metadata_fields", []))
    sel = [k for k in META_KEYS if k in chosen]
    bools = [c for c in cols if c["type"] == "bool"]
    by_id, paths, anc = code_tables(cols)
    rollup = bool(s.get("rollup_codes", True))
    tagged = []
    if short_mode():                                       # n_<short name>, still within 32 characters
        sn, taken = short_names(cols), set()
        tagged = [_unique("n_" + sn[c["id"]], taken) for c in bools]
    for c in (bools if not short_mode() else []):
        base, n = "notes_tagged_" + (paths.get(c["id"]) or "code"), 2
        name = base
        while name.lower() in {t.lower() for t in tagged}:
            name, n = f"{base}_{n}", n + 1
        tagged.append(name)
    buf = io.StringIO()
    w = SafeCSV(buf)
    w.writerow(["video_file", "video_folder", "coders"] + sel + prop_headers(props) + ["properties_by", "video_memo", "video_memo_by_coder", "status", "finished_by", "notes_count"] + tagged)
    for key in keys:
        v = state["videos"].get(key, {})
        notes = v.get("notes", [])
        try:
            fm = full_meta(root / key, root)
        except Exception:
            fm = {}
        status = "finished" if v.get("done") else ("in progress" if notes else "not started")
        vp = v.get("props", {})
        coders = sorted({n.get("coder") or "" for n in notes} - {""}, key=str.lower)
        w.writerow([key, str(Path(key).parent.as_posix()), "; ".join(c.lower() for c in coders)]
                   + [fm.get(k, "") for k in sel]
                   + [cell_value(pr, vp.get(pr["id"]), s) for pr in props]
                   + [v.get("props_by", "").lower() if vp else "", v.get("memo", ""), memos_by_coder(v), status,
                      "; ".join(c.lower() for c in sorted(set(coders_of(v)) | set(v.get("done_by") or {}), key=str.lower) if done_for(v, c)), len(notes)]
                   + [sum(1 for n in notes if c["id"] in applied_codes(n.get("vals", {}), by_id, anc, rollup)[1]) for c in bools])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


ZIP_GUIDE = """Coding Desk export
==================
videos.csv       One row per video: its metadata, your video properties, memos (video_memo_by_coder has every coder's) and progress.
coded_notes.csv  One row per coded moment (note): timestamp, note text and your codes.
codebook.csv     What every column in your codes and video properties means (removed ones are listed as archived).
codebook_changes.csv  Every change to the codebook: what, when, by whom, and how many notes used it.
screenshots/     Frames saved while coding. coded_notes.csv's screenshots column names the ones attached to each note.

To combine them, join coded_notes.csv to videos.csv on the video_file column
(VLOOKUP / XLOOKUP in Excel, or merge() in R and pandas).

Text that starts with = + - or @ is saved with a leading apostrophe (') so spreadsheet programs show it as text
instead of running it as a formula. Strip that apostrophe if you need the original text. Use video_file, not video_folder:
a TikTok creator's videos share one folder.

Column names: by default codes are named by their full path ('Humor > Dark humor'). Settings can switch to short
names safe for R and Stata (humor_dark_humor); codebook.csv's short_name column always maps one to the other.

Who coded what: coded_notes.csv's coder column is the person who wrote each note. In videos.csv,
coders lists everyone with notes on that video, and properties_by is who last saved its video properties.
"""


def build_zip() -> bytes:
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("videos.csv", build_videos_export() or b"")
        z.writestr("coded_notes.csv", build_export())
        z.writestr("codebook.csv", build_codebook())
        z.writestr("codebook_changes.csv", build_codebook_log())
        z.writestr("README.txt", ZIP_GUIDE)
        if shots_dir().is_dir():                           # the saved frames, for replicable write-ups
            for f in sorted(shots_dir().rglob("*")):
                if f.is_file() and f.suffix.lower() in (".jpg", ".png"):
                    z.write(f, f.relative_to(DATA_DIR).as_posix())
    return buf.getvalue()


def build_codebook() -> bytes:
    import io
    buf = io.StringIO()
    w = SafeCSV(buf)
    w.writerow(["column", "short_name", "type", "choices or range", "definition", "applies_to", "parent", "hotkey", "status"])
    label = {"bool": "yes/no", "text": "text", "number": "number", "choice": "pick one"}
    by_id, paths, _ = code_tables(state["columns"])
    sn = short_names(state["columns"])
    taken = {h.lower() for h in fixed_headers()} | set(META_KEYS)
    psn = [_unique(safe_name(c["name"] or "property"), taken) for c in state["properties"]]
    for c in state["columns"]:
        if c["type"] == "bool":
            parent = paths.get(c.get("parent") or "", "")
            w.writerow([paths[c["id"]], sn[c["id"]], "yes/no", "", c.get("definition", ""), "each note", parent, c.get("hotkey") or "", "active"])
        else:
            w.writerow([c["name"], sn[c["id"]], label[c["type"]], number_range(c) if c["type"] == "number" else "; ".join(c.get("choices", [])),
                        c.get("definition", ""), "each note", "", "", "active"])
    for c, short in zip(state["properties"], psn):
        w.writerow([c["name"], short, label[c["type"]], number_range(c) if c["type"] == "number" else "; ".join(c.get("choices", [])),
                    c.get("definition", ""), "whole video", "", "", "active"])
    for a in state.get("archive", []):                     # removed items keep their meaning on record
        c = a["item"]
        w.writerow([a.get("path") or c.get("name", ""), safe_name(c.get("name", "")), label.get(c.get("type"), c.get("type", "")),
                    number_range(c) if c.get("type") == "number" else "; ".join(c.get("choices", []) or []), c.get("definition", ""),
                    "whole video" if a.get("kind") == "property" else "each note", "", "", f"archived {a.get('removed_at', '')[:10]} ({a.get('used_in', 0)} uses)"])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ------------------------------------------------------------------ validation
def clean_val(col, val):
    if val is None or val == "":
        return None
    if col["type"] == "bool":
        return True if val is True else None
    if col["type"] == "number":
        try:
            f = float(val)
        except (TypeError, ValueError):
            return None
        if f != f or abs(f) >= 1e15:
            return None
        if (col.get("min") is not None and f < col["min"]) or (col.get("max") is not None and f > col["max"]):
            return None                                   # outside the range the codebook allows
        return f
    s = str(val)[:2000]
    if col["type"] == "choice" and s not in col.get("choices", []):
        return None
    return s


def clean_note(body, existing=None):
    try:
        t = float(body.get("t", 0))
    except (TypeError, ValueError):
        t = 0.0
    t = max(0.0, min(t, 86400.0))
    cols = {c["id"]: c for c in state["columns"]}
    vals = {}
    for cid, val in (body.get("vals") or {}).items():
        if cid in cols:
            cv = clean_val(cols[cid], val)
            if cv is not None:
                vals[cid] = cv
    note = existing or {"id": secrets.token_hex(4), "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                        "coder": state["settings"].get("coder_name", "")}
    note.update({"t": round(t, 2), "text": str(body.get("text", ""))[:20000], "vals": vals})
    return note


def _num_or_none(v):
    try:
        f = float(v)
        return f if f == f and abs(f) < 1e15 else None
    except (TypeError, ValueError):
        return None


def number_range(c) -> str:
    """'1 to 5', 'at least 0', 'at most 10', or '' for a number column."""
    fmt = lambda x: str(int(x)) if float(x).is_integer() else str(x)
    lo, hi = c.get("min"), c.get("max")
    if lo is not None and hi is not None:
        return f"{fmt(lo)} to {fmt(hi)}"
    if lo is not None:
        return f"at least {fmt(lo)}"
    if hi is not None:
        return f"at most {fmt(hi)}"
    return ""


# ------------------------------------------------------------------ codebook history: archive, change log, usage
def codebook_usage() -> dict:
    """{id: {"notes": n, "videos": n}} for codes and note fields (notes that use them) and video properties (videos)."""
    use = {}
    for key, v in state["videos"].items():
        seen = set()
        for n in v.get("notes", []):
            for cid, val in (n.get("vals") or {}).items():
                if val is None or val == "" or val is False:
                    continue
                u = use.setdefault(cid, {"notes": 0, "videos": 0})
                u["notes"] += 1
                if cid not in seen:
                    seen.add(cid); u["videos"] += 1
        for pid, val in (v.get("props") or {}).items():
            if val is not None and val != "":
                u = use.setdefault(pid, {"notes": 0, "videos": 0}); u["videos"] += 1
    return use


def _kind(c, prefix):
    return "property" if prefix == "p" else ("code" if c.get("type") == "bool" else "note field")


def _diff_schema(old, new, prefix, paths_old, paths_new, usage, who, now):
    """Log what changed between two versions of the codes/fields (prefix c) or properties (prefix p); archive removals."""
    log, archive = [], []
    o, n = {c["id"]: c for c in old}, {c["id"]: c for c in new}
    label = lambda c, paths: paths.get(c["id"]) or c.get("name", "")
    entry = lambda action, c, frm="", to="", paths=paths_new: {"at": now, "by": who, "action": action, "kind": _kind(c, prefix), "item_id": c["id"],
        "item": label(c, paths), "from": frm, "to": to, "used_in": usage.get(c["id"], {}).get("notes" if prefix == "c" else "videos", 0)}
    for cid, c in o.items():
        if cid not in n:
            log.append(entry("removed", c, paths=paths_old))
            moved_kids = [k for k, kc in n.items() if k in o and o[k].get("parent") == cid and kc.get("parent") != cid]
            archive.append({"item": c, "kind": _kind(c, prefix), "path": label(c, paths_old), "removed_at": now, "removed_by": who,
                            "used_in": usage.get(cid, {}).get("notes" if prefix == "c" else "videos", 0), "children": moved_kids})
    for cid, c in n.items():
        if cid not in o:
            log.append(entry("added", c)); continue
        was = o[cid]
        renamed, moved = was.get("name") != c.get("name"), (was.get("parent") or "") != (c.get("parent") or "")
        if renamed or moved:          # a sub-code whose parent was renamed hasn't changed itself, so it isn't logged
            log.append(entry("renamed" if renamed else "moved", c, label(was, paths_old), label(c, paths_new)))
        if (was.get("definition") or "") != (c.get("definition") or ""):
            log.append(entry("redefined", c, was.get("definition") or "", c.get("definition") or ""))
        if was.get("type") != c.get("type"):
            log.append(entry("type changed", c, was.get("type", ""), c.get("type", "")))
        if was.get("choices") != c.get("choices") and c.get("type") == "choice":
            log.append(entry("choices changed", c, "; ".join(was.get("choices") or []), "; ".join(c.get("choices") or [])))
        if c.get("type") == "number" and (was.get("min"), was.get("max")) != (c.get("min"), c.get("max")):
            log.append(entry("range changed", c, number_range(was), number_range(c)))
    return log, archive


def apply_schema(body) -> dict:
    """Save a new codebook (codes + fields and/or properties), logging every change and archiving what was removed."""
    who, now = state["settings"].get("coder_name", ""), time.strftime("%Y-%m-%d %H:%M:%S")
    usage = codebook_usage()
    _, paths_old, _ = code_tables(state["columns"])
    out, log, archive = {}, [], []
    if "columns" in body:
        raw = [dict(c) for c in (body["columns"] or [])]
        sent, old_parent = {c.get("id") for c in raw}, {c["id"]: c.get("parent") or "" for c in state["columns"]}
        for c in raw:                                      # sub-codes of a removed code move up to its parent (not to the top)
            par, hops = c.get("parent") or "", 0
            while par and par not in sent and par in old_parent and hops < 10:
                par, hops = old_parent[par], hops + 1
            if hops:
                c["parent"] = par
        new = clean_columns(raw, "c")
        _, paths_new, _ = code_tables(new)
        l, a = _diff_schema(state["columns"], new, "c", paths_old, paths_new, usage, who, now)
        log += l; archive += a
        state["columns"] = out["columns"] = new
    if "properties" in body:
        new = clean_columns(body["properties"] or [], "p")
        l, a = _diff_schema(state["properties"], new, "p", {}, {}, usage, who, now)
        log += l; archive += a
        state["properties"] = out["properties"] = new
    state["codebook_log"].extend(log)
    state["archive"].extend(archive)
    state["schema_version"] += 1
    out.update(version=state["schema_version"], changes=len(log))
    return out


def restore_archived(item_id: str) -> dict:
    """Put a removed code / field / property back, with its original id, so everything coded with it reappears."""
    idx = next((i for i in range(len(state["archive"]) - 1, -1, -1) if state["archive"][i]["item"]["id"] == item_id), None)
    if idx is None:
        raise ValueError("That item isn't in the archive.")
    a = state["archive"][idx]
    item, is_prop = dict(a["item"]), a["kind"] == "property"
    target = state["properties"] if is_prop else state["columns"]
    if any(c["id"] == item_id for c in target):
        raise ValueError("It's already in the codebook.")
    if item.get("type") == "bool":
        if item.get("parent") and not any(c["id"] == item["parent"] for c in state["columns"]):
            item["parent"] = ""                            # its parent is gone too: it comes back at the top level
        item["hotkey"] = None
    del state["archive"][idx]
    if is_prop:
        state["properties"] = clean_columns(state["properties"] + [item], "p")
    else:
        cols = state["columns"] + [item]
        for kid in a.get("children", []):              # sub-codes that moved up when it was removed go back under it
            for c in cols:
                if c["id"] == kid and (c.get("parent") or "") == (item.get("parent") or ""):
                    c["parent"] = item_id
        state["columns"] = clean_columns(cols, "c")
    _, paths, _ = code_tables(state["columns"])
    state["codebook_log"].append({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "by": state["settings"].get("coder_name", ""), "action": "restored",
                                  "kind": a["kind"], "item_id": item_id, "item": paths.get(item_id) or item.get("name", ""), "from": "", "to": "",
                                  "used_in": a.get("used_in", 0)})
    state["schema_version"] += 1
    return {"columns": state["columns"], "properties": state["properties"], "version": state["schema_version"]}


# ------------------------------------------------------------------ team coding: per-coder answers, blind view, coder files
def pick_folder(prompt: str = "Choose a folder", start: str = "") -> str | None:
    """Show the computer's own folder picker (the browser can't reveal full paths). Returns the chosen path, or None if
    the person cancelled. Raises RuntimeError when no picker is available on this computer."""
    try:
        if sys.platform == "darwin":
            script = f'POSIX path of (choose folder with prompt {json.dumps(prompt)}'
            if start and Path(start).is_dir():
                script += f' default location (POSIX file {json.dumps(str(Path(start)))})'
            r = subprocess.run(["osascript", "-e", script + ")"], capture_output=True, text=True, timeout=600)
            if r.returncode != 0:
                if "-128" in r.stderr or "cancel" in r.stderr.lower():   # the person pressed Cancel
                    return None
                raise RuntimeError(r.stderr.strip() or "The folder picker didn't open.")
            return r.stdout.strip().rstrip("/") or None
        if os.name == "nt":
            ps = ("Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.FolderBrowserDialog; "
                  f"$d.Description = {json.dumps(prompt)}; " + (f"$d.SelectedPath = {json.dumps(str(Path(start)))}; " if start else "")
                  + "if ($d.ShowDialog() -eq 'OK') { $d.SelectedPath }")
            r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], capture_output=True, text=True, timeout=600)
            return r.stdout.strip() or None
        import tkinter, tkinter.filedialog                   # Linux and others
        root = tkinter.Tk(); root.withdraw()
        try:
            return tkinter.filedialog.askdirectory(title=prompt, initialdir=start or None) or None
        finally:
            root.destroy()
    except (OSError, ImportError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"No folder picker available here ({type(e).__name__}). Type the path instead.")


def me() -> str:
    return state["settings"].get("coder_name", "")


def primary_coder(v) -> str:
    """Whose answers v["props"] / v["done"] are: whoever saved them first (older projects: the first note's coder)."""
    return v.get("props_by") or next((n.get("coder") for n in v.get("notes", []) if n.get("coder")), "")


def props_for(v, coder) -> dict:
    if primary_coder(v) in ("", coder):
        return v.get("props", {})
    return ((v.get("reliability") or {}).get(coder) or {}).get("props", {})


def set_props(v, coder, vals):
    """Each coder's video properties are kept apart, so one coder never overwrites another's answers."""
    if primary_coder(v) in ("", coder) or not v.get("props"):
        v["props"], v["props_by"] = vals, coder
    else:
        v.setdefault("reliability", {}).setdefault(coder, {})["props"] = vals


def memo_for(v, coder) -> str:
    """Each coder writes their own overall memo. Older projects kept one memo per video: it belongs to the primary coder."""
    if coder in (v.get("memo_by") or {}):
        return v["memo_by"][coder]
    return v.get("memo", "") if primary_coder(v) in ("", coder) else ""


def set_memo(v, coder, text: str):
    v.setdefault("memo_by", {})[coder] = text
    if primary_coder(v) in ("", coder):
        v["memo"] = text                              # the primary coder's memo stays in "memo", as before


def memos_by_coder(v) -> str:
    """Every coder's memo for videos.csv, labelled: "coder a: ... | coder b: ..."."""
    out = {c: t for c, t in (v.get("memo_by") or {}).items() if c and t}
    if v.get("memo") and primary_coder(v) not in out:
        out.setdefault(primary_coder(v), v["memo"])
    return " | ".join(f"{c.lower() or 'unnamed'}: {t}" for c, t in sorted(out.items(), key=lambda x: x[0].lower()))


def done_for(v, coder) -> bool:
    if coder in (v.get("done_by") or {}):
        return bool(v["done_by"][coder])
    rel = (v.get("reliability") or {}).get(coder)
    if rel and "done" in rel:
        return bool(rel["done"])
    return bool(v.get("done")) if primary_coder(v) in ("", coder) else False


def set_done(v, coder, val: bool):
    v.setdefault("done_by", {})[coder] = bool(val)
    if primary_coder(v) in ("", coder):
        v["done"] = bool(val)


def visible_notes(v) -> list:
    """Blind coding: you see only your own notes (so another coder's work can't influence yours)."""
    notes = v.get("notes", [])
    if state["settings"].get("blind_coding"):
        notes = [n for n in notes if (n.get("coder") or "") == me()]
    return sorted(notes, key=lambda n: n["t"])


def coders_of(v) -> list:
    return sorted({n.get("coder") or "" for n in v.get("notes", [])} - {""}, key=str.lower)


def team_summary() -> dict:
    out = {}
    for key, v in state["videos"].items():
        for c in coders_of(v) + [c for c in (v.get("done_by") or {}) if c]:
            row = out.setdefault(c, {"coder": c, "notes": 0, "videos": 0, "finished": 0})
        for c in coders_of(v):
            out[c]["videos"] += 1
            out[c]["notes"] += sum(1 for n in v["notes"] if n.get("coder") == c)
            out[c]["finished"] += 1 if done_for(v, c) else 0
    return {"coders": sorted(out.values(), key=lambda r: (-r["notes"], r["coder"].lower())), "imports": state.get("imports", [])[-20:],
            "me": me(), "blind": bool(state["settings"].get("blind_coding"))}


def build_coder_file(coder: str = None) -> dict:
    """One coder's work in this project, to send to whoever merges the team's coding (Team > Export my coding)."""
    coder = coder if coder is not None else me()
    videos = []
    for key, v in state["videos"].items():
        mine = [n for n in v.get("notes", []) if (n.get("coder") or "") == coder]
        props, done = props_for(v, coder), done_for(v, coder)
        if not (mine or props or done or memo_for(v, coder)):
            continue
        p = resolve_video(key)
        info = _details(p) if p else {}
        videos.append({"key": key, "video_id": str(info.get("id", "")), "notes": mine, "props": props, "done": done, "memo": memo_for(v, coder)})
    name = next((x["name"] for x in list_projects() if x["id"] == PROJECT), PROJECT)
    return {"format": "coding-desk-coder-file", "version": 1, "coder": coder, "project": name,
            "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"), "codebook": {"columns": state["columns"], "properties": state["properties"]},
            "videos": videos}


def import_coder_file(pkg: dict, force: bool = False) -> dict:
    """Merge one coder's file into this project. Codes are matched by id, else by their full path (else added and
    logged); videos by path, else by platform id (else reported). Re-importing replaces that coder's earlier notes."""
    if not isinstance(pkg, dict) or pkg.get("format") != "coding-desk-coder-file":
        raise ValueError("That isn't a Coding Desk coder file (Team > Export my coding makes one).")
    coder = str(pkg.get("coder") or "").strip()[:80]
    if not coder:
        raise ValueError("The file doesn't say whose coding it is.")
    if coder == me() and not force:
        raise ValueError(f"This file is coding by \"{coder}\", the name you're coding as here. Importing it would replace your own notes.")
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    cb = pkg.get("codebook") or {}
    # --- codebook: map the file's ids to this project's
    pcols = [c for c in (cb.get("columns") or []) if isinstance(c, dict) and c.get("id")]
    _, pkg_paths, _ = code_tables(pcols)
    _, our_paths, _ = code_tables(state["columns"])
    by_path = {path: cid for cid, path in our_paths.items()}
    ours = {c["id"]: c for c in state["columns"]}
    idmap, added = {}, []
    by_pid = {c["id"]: c for c in pcols}
    def depth(c, n=0):
        par = by_pid.get(c.get("parent") or "")
        return n if not par or n > 8 else depth(par, n + 1)
    for c in sorted(pcols, key=depth):                     # parents first
        cid = c["id"]
        if cid in ours and ours[cid].get("type") == c.get("type"):
            idmap[cid] = cid
        elif c.get("type") == "bool" and pkg_paths.get(cid) in by_path:
            idmap[cid] = by_path[pkg_paths[cid]]
        elif c.get("type") != "bool" and any(o.get("name") == c.get("name") and o.get("type") == c.get("type") for o in state["columns"]):
            idmap[cid] = next(o["id"] for o in state["columns"] if o.get("name") == c.get("name") and o.get("type") == c.get("type"))
        else:
            new = dict(c)
            if new["id"] in ours:
                new["id"] = "c_" + secrets.token_hex(4)
            if new.get("type") == "bool":
                new["parent"] = idmap.get(c.get("parent") or "", "")
                new["hotkey"] = None
            idmap[cid] = new["id"]; added.append(new)
    added_props = []
    pprops = [c for c in (cb.get("properties") or []) if isinstance(c, dict) and c.get("id")]
    our_props = {c["id"]: c for c in state["properties"]}
    pmap = {}
    for c in pprops:
        if c["id"] in our_props and our_props[c["id"]].get("type") == c.get("type"):
            pmap[c["id"]] = c["id"]
        else:
            same = next((o for o in state["properties"] if o.get("name") == c.get("name") and o.get("type") == c.get("type")), None)
            if same:
                pmap[c["id"]] = same["id"]
            else:
                new = dict(c, id=c["id"] if c["id"] not in our_props else "p_" + secrets.token_hex(4)); pmap[c["id"]] = new["id"]; added_props.append(new)
    if added or added_props:
        state["columns"] = clean_columns(state["columns"] + added, "c")
        state["properties"] = clean_columns(state["properties"] + added_props, "p")
        _, paths_now, _ = code_tables(state["columns"])
        for a, kind in [(a, "code" if a.get("type") == "bool" else "note field") for a in added] + [(a, "property") for a in added_props]:
            state["codebook_log"].append({"at": now, "by": me(), "action": "added", "kind": kind, "item_id": a["id"],
                                          "item": paths_now.get(a["id"]) or a.get("name", ""), "from": "", "to": f"imported from {coder}'s file", "used_in": 0})
        state["schema_version"] += 1
    cols = {c["id"]: c for c in state["columns"]}
    props_known = {c["id"]: c for c in state["properties"]}
    # --- videos
    lib = {item["key"] for item in scan_library()}
    by_vid = {}
    for k in lib:
        p = resolve_video(k)
        vid = str(_details(p).get("id", "")) if p else ""
        if vid:
            by_vid.setdefault(vid, k)
    matched, missing, n_notes, replaced = 0, [], 0, 0
    taken_ids = {n["id"] for v in state["videos"].values() for n in v.get("notes", [])}
    for pv in pkg.get("videos") or []:
        key = pv.get("key") if pv.get("key") in lib else by_vid.get(str(pv.get("video_id") or ""))
        if not key:
            missing.append(pv.get("key") or pv.get("video_id") or "?"); continue
        matched += 1
        v = state["videos"].setdefault(key, {"notes": [], "memo": "", "done": False})
        before = len(v["notes"])
        v["notes"] = [n for n in v["notes"] if (n.get("coder") or "") != coder]      # re-import replaces this coder's notes
        replaced += before - len(v["notes"])
        for n in pv.get("notes") or []:
            vals = {}
            for cid, val in (n.get("vals") or {}).items():
                nid = idmap.get(cid)
                if nid in cols:
                    cv = clean_val(cols[nid], val)
                    if cv is not None:
                        vals[nid] = cv
            note_id = str(n.get("id") or secrets.token_hex(4))
            if note_id in taken_ids:
                note_id = secrets.token_hex(4)
            taken_ids.add(note_id)
            try:
                t = max(0.0, min(float(n.get("t", 0)), 86400.0))
            except (TypeError, ValueError):
                t = 0.0
            v["notes"].append({"id": note_id, "created": str(n.get("created", ""))[:19], "coder": coder, "t": round(t, 2),
                               "text": str(n.get("text", ""))[:20000], "vals": vals})
            n_notes += 1
        props = {}
        for pid, val in (pv.get("props") or {}).items():
            nid = pmap.get(pid)
            if nid in props_known:
                cv = clean_val(props_known[nid], val)
                if cv is not None:
                    props[nid] = cv
        if props:
            set_props(v, coder, props)
        if "done" in pv:
            set_done(v, coder, bool(pv["done"]))
        if isinstance(pv.get("memo"), str):
            set_memo(v, coder, pv["memo"][:20000])
    summary = {"at": now, "by": me(), "coder": coder, "videos": matched, "notes": n_notes, "replaced": replaced,
               "missing": len(missing), "missing_examples": missing[:5], "codes_added": len(added) + len(added_props)}
    state.setdefault("imports", []).append(summary)
    return summary


# ------------------------------------------------------------------ screenshots: saved frames, kept with the project
def shots_dir() -> Path:
    return DATA_DIR / "screenshots"


def save_screenshot(key: str, t: float, data_url: str) -> dict:
    """Save one video frame (a JPEG or PNG data URL from the browser) under coding_data/screenshots/<video>/."""
    import base64
    m = re.match(r"^data:image/(jpeg|png);base64,([A-Za-z0-9+/=\s]+)$", str(data_url or ""))
    if not m:
        raise ValueError("That isn't an image.")
    raw = base64.b64decode(m[2])
    ext = {"jpeg": ".jpg", "png": ".png"}[m[1]]
    if not (raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"\x89PNG")):
        raise ValueError("That isn't an image.")
    if len(raw) > 12_000_000:
        raise ValueError("That screenshot is too large.")
    t = max(0.0, min(float(t), 86400.0))
    p = resolve_video(key)
    vid = str(_details(p).get("id", "")) if p else ""
    folder = safe_name(vid or (Path(key).parent.name + "_" + Path(key).stem), 60)
    d = shots_dir() / folder
    d.mkdir(parents=True, exist_ok=True)
    base = (f"{int(t // 3600)}h" if t >= 3600 else "") + f"{int(t % 3600 // 60):02d}m{t % 60:04.1f}s".replace(".", "_")   # e.g. 01m12_3s
    name, n = base + ext, 2
    while (d / name).exists():
        name, n = f"{base}_{n}{ext}", n + 1
    (d / name).write_bytes(raw)
    shot = {"file": f"screenshots/{folder}/{name}", "t": round(t, 2), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "by": me()}
    state["videos"].setdefault(key, {"notes": [], "memo": "", "done": False}).setdefault("shots", []).append(shot)
    return shot


def screenshot_path(rel: str):
    """The file for a screenshot path, only if it really is inside this project's screenshots folder."""
    base = shots_dir().resolve()
    try:
        f = (DATA_DIR / str(rel)).resolve()
    except Exception:
        return None
    return f if f.is_file() and base in f.parents and f.suffix.lower() in (".jpg", ".png") else None


def delete_screenshot(key: str, rel: str) -> bool:
    v = state["videos"].get(key) or {}
    before = len(v.get("shots", []))
    v["shots"] = [x for x in v.get("shots", []) if x.get("file") != rel]
    if len(v["shots"]) == before:
        return False
    for n in v.get("notes", []):
        if rel in (n.get("shots") or []):
            n["shots"] = [x for x in n["shots"] if x != rel]
    f = screenshot_path(rel)
    if f:
        f.unlink(missing_ok=True)
    return True


def build_codebook_log() -> bytes:
    import io
    buf = io.StringIO()
    w = SafeCSV(buf)
    w.writerow(["when", "who", "action", "what", "item", "from", "to", "used_in", "item_id"])
    for e in state["codebook_log"]:
        w.writerow([e.get("at", ""), e.get("by", "").lower(), e.get("action", ""), e.get("kind", ""), e.get("item", ""), e.get("from", ""), e.get("to", ""),
                    e.get("used_in", ""), e.get("item_id", "")])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def clean_columns(raw, prefix="c"):
    out, ids = [], set()
    for c in raw[:200]:
        name = str(c.get("name", "")).strip()[:60]
        if not name:
            continue
        typ = c.get("type") if c.get("type") in COL_TYPES else "bool"
        cid = str(c.get("id") or "")
        if not re.fullmatch(prefix + r"_[A-Za-z0-9_]{1,24}", cid) or cid in ids:
            cid = prefix + "_" + secrets.token_hex(4)
        ids.add(cid)
        choices = [str(x).strip()[:60] for x in (c.get("choices") or []) if str(x).strip()][:30]
        entry = {"id": cid, "name": name, "type": typ, "choices": choices if typ == "choice" else [],
                 "definition": str(c.get("definition", ""))[:500]}
        if typ == "number":                               # optional allowed range, like 1 to 5
            lo, hi = _num_or_none(c.get("min")), _num_or_none(c.get("max"))
            if lo is not None and hi is not None and lo > hi:
                lo, hi = hi, lo
            entry["min"], entry["max"] = lo, hi
        if prefix == "c" and typ == "bool":
            color = str(c.get("color") or "")
            entry["parent"] = str(c.get("parent") or "")
            entry["color"] = color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else ""
            hk = c.get("hotkey")
            entry["hotkey"] = int(hk) if isinstance(hk, (int, float)) and not isinstance(hk, bool) and 1 <= int(hk) <= 9 else None
        out.append(entry)
    if prefix == "c":
        codes = {e["id"]: e for e in out if e["type"] == "bool"}
        for e in codes.values():                          # a parent must be another code, with no loops, not too deep
            par, seen, depth, cur = e["parent"], {e["id"]}, 1, e
            while par:
                if par not in codes or par in seen or depth >= MAX_CODE_DEPTH:
                    e["parent"] = ""
                    break
                seen.add(par)
                cur = codes[par]
                par, depth = cur["parent"], depth + 1
        used = set()
        for e in out:                                      # each hotkey belongs to one code: the first one listed
            if e["type"] == "bool" and e["hotkey"]:
                if e["hotkey"] in used:
                    e["hotkey"] = None
                used.add(e["hotkey"])
        n_root = 0
        for e in out:                                      # top-level codes always have a color
            if e["type"] == "bool" and not e["parent"]:
                if not e["color"]:
                    e["color"] = CODE_PALETTE[n_root % len(CODE_PALETTE)]
                n_root += 1
    return out


SETTING_RULES = {
    "empty_bool": ("0", "FALSE", "no", "blank"),
    "empty_number": ("blank", "0"),
    "empty_text": ("blank", "NA"),
    "column_names": ("full", "short"),
}


# ------------------------------------------------------------------ web
INDEX_HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Coding Desk</title>
<link rel="stylesheet" href="/web/analyze.css">
<link rel="stylesheet" href="/web/tour.css">
<style>
  :root {
    --bg:#e9edf1; --panel:#ffffff; --sunk:#f2f5f8; --ink:#141a21; --muted:#5b6774; --line:#d2d9e0;
    --mark:#d9480f; --mark-ink:#ffffff; --ok:#1c7a46; --bad:#b4412f; --stage:#0f1318;
    --yt:#c4161c; --tt:#c2185b; --chan:#0b6e79; --prog:#9a6200;
    --mono: ui-monospace,"SF Mono","Cascadia Mono",Menlo,Consolas,monospace;
    --sans:"Avenir Next","Segoe UI",system-ui,-apple-system,Roboto,sans-serif;
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#0d1115; --panel:#161c22; --sunk:#10151a; --ink:#e7edf3; --muted:#97a4b1; --line:#28323c;
            --mark:#ff7a3d; --mark-ink:#1b0c04; --ok:#4cc486; --bad:#ef8a78; --stage:#05080b;
            --yt:#ff6b6b; --tt:#f783ac; --chan:#4fc8d4; --prog:#f0b34a; }
  }
  * { box-sizing:border-box; }
  [hidden] { display:none !important; }
  html,body { height:100%; }
  body { margin:0; background:var(--bg); color:var(--ink); font:14px/1.45 var(--sans); }
  button,input,select,textarea { font:inherit; color:inherit; }
  button { cursor:pointer; border:1px solid var(--line); background:var(--panel); border-radius:7px; padding:7px 12px; }
  button:hover { border-color:var(--muted); }
  button.primary { background:var(--mark); color:var(--mark-ink); border-color:var(--mark); font-weight:650; }
  button.ghost { background:transparent; border-color:transparent; color:var(--muted); }
  button:disabled { opacity:.45; cursor:not-allowed; }
  :focus-visible { outline:3px solid color-mix(in srgb,var(--mark) 55%,transparent); outline-offset:1px; }
  input[type=text],input[type=number],select,textarea { background:var(--sunk); border:1px solid var(--line); border-radius:7px; padding:7px 9px; width:100%; }
  textarea { resize:vertical; }
  kbd { font:11.5px var(--mono); border:1px solid var(--line); border-bottom-width:2px; border-radius:4px; padding:0 5px; color:var(--muted); background:var(--sunk); }
  code { font-family:var(--mono); font-size:12.5px; }
  .mono { font-family:var(--mono); font-variant-numeric:tabular-nums; }

  .app { display:grid; grid-template-rows:auto 1fr auto; height:100vh; }
  header { display:flex; gap:10px; align-items:center; padding:10px 16px; background:var(--panel); border-bottom:1px solid var(--line); }
  header h1 { font-size:17px; margin:0 10px 0 0; letter-spacing:-.01em; white-space:nowrap; }
  header .who { white-space:nowrap; }
  header { flex-wrap:wrap; row-gap:6px; }
  header .sp { flex:1; }
  header .who { color:var(--muted); font-size:13px; background:transparent; border-color:transparent; padding:5px 8px; }
  header .who:hover { border-color:var(--line); background:var(--sunk); }
  header .proj select { width:auto; max-width:220px; padding:5px 8px; font-weight:600; background:var(--sunk); }
  .sr { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
  header .tourbtn { width:32px; height:32px; padding:0; border-radius:50%; font-weight:700; color:var(--chan); }
  header .who .edit { color:var(--chan); font-weight:600; margin-left:4px; }
  .grid { display:grid; grid-template-columns:260px minmax(330px,430px) minmax(380px,1fr); gap:12px; padding:12px; min-height:0; }
  .grid.nolib { grid-template-columns:38px minmax(330px,430px) minmax(380px,1fr); }
  .libhd { display:flex; align-items:center; justify-content:space-between; padding:6px 8px 0 12px; font-weight:650; }
  .libtog { padding:2px 9px; font-size:16px; line-height:1.2; }
  .librail { display:none; }
  .grid.nolib #lib > :not(.librail) { display:none; }
  .grid.nolib .librail { display:flex; flex-direction:column; align-items:center; gap:10px; flex:1; border:0; background:none; padding:10px 0; cursor:pointer; color:var(--muted); font-weight:650; }
  .grid.nolib .librail:hover { color:var(--ink); }
  .librail .vlab { writing-mode:vertical-rl; letter-spacing:.04em; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:10px; min-height:0; display:flex; flex-direction:column; }
  .card > .hd { padding:10px 12px; border-bottom:1px solid var(--line); font-weight:650; display:flex; gap:8px; align-items:center; }
  .scroll { overflow:auto; min-height:0; flex:1; }

  /* library */
  #lib .tools { padding:8px; border-bottom:1px solid var(--line); }
  .grp { padding:10px 12px 4px; font-weight:650; font-size:13px; color:var(--muted); }
  .vid { display:grid; width:100%; text-align:left; border:0; border-bottom:1px solid var(--line); border-radius:0; border-left:3px solid transparent; padding:9px 12px; background:transparent; gap:2px; }
  .vid:hover { background:var(--sunk); }
  .vid.on { background:var(--sunk); border-left-color:var(--mark); }
  .vid .vtitle { font-size:13.5px; font-weight:600; line-height:1.3; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; overflow-wrap:anywhere; }
  .vid .vch { font-size:12.5px; font-weight:600; color:var(--chan); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .vid .vwhen { font-size:12px; color:var(--muted); font-variant-numeric:tabular-nums; display:flex; flex-wrap:wrap; align-items:center; gap:2px 6px; }
  .plat { --pc:var(--muted); font-size:11px; font-weight:700; letter-spacing:.02em; color:var(--pc); border:1px solid color-mix(in srgb,var(--pc) 45%,transparent); background:color-mix(in srgb,var(--pc) 10%,transparent); border-radius:5px; padding:0 6px; line-height:1.55; }
  .plat.yt { --pc:var(--yt); } .plat.tt { --pc:var(--tt); }
  .vid .vn { --sc:var(--muted); justify-self:start; margin-top:3px; font-size:11.5px; font-weight:600; color:var(--sc); background:color-mix(in srgb,var(--sc) 12%,transparent); border-radius:99px; padding:1px 9px; }
  .vid .vn.done { --sc:var(--ok); } .vid .vn.prog { --sc:var(--prog); }
  .empty { color:var(--muted); padding:14px; }

  /* stage */
  .stage { overflow:auto; }
  .screen { background:var(--stage); display:flex; flex-direction:column; align-items:center; padding:10px 10px 6px; border-radius:10px 10px 0 0; }
  video { max-height:40vh; max-width:100%; background:#000; border-radius:6px; }
  .bar { position:relative; height:22px; margin-top:6px; background:color-mix(in srgb,#fff 10%,transparent); border-radius:4px; cursor:pointer; width:100%; }
  .bar .tick { position:absolute; top:0; bottom:0; width:4px; margin-left:-2px; background:var(--mark); border-radius:2px; }
  .bar .tick:hover { width:7px; margin-left:-3.5px; }
  .bar .head { position:absolute; top:-3px; bottom:-3px; width:2px; margin-left:-1px; background:#fff; pointer-events:none; }
  .ctrl { display:flex; gap:6px; align-items:center; flex-wrap:wrap; padding:6px 12px; border-bottom:1px solid var(--line); }
  .ctrl .sp { flex:1; }
  .ctrl select { width:auto; padding:5px 6px; }
  #playerr { margin:8px 12px; padding:8px 10px; border:1px solid var(--bad); color:var(--bad); border-radius:7px; }
  .composer { padding:10px 12px 8px; display:grid; gap:8px; }
  .tsrow { display:flex; gap:8px; align-items:center; }
  .tsrow input { width:110px; font-family:var(--mono); font-size:16px; font-weight:650; text-align:center; }
  .tsrow .hint { color:var(--muted); font-size:12.5px; }
  .codes { display:grid; grid-template-columns:repeat(auto-fill,minmax(118px,1fr)); gap:6px 8px; }
  .codes label.chk { display:flex; gap:6px; align-items:center; padding:4px 7px; font-size:13px; border:1px solid var(--line); border-radius:7px; background:var(--sunk); cursor:pointer; }
  .codes label.chk:has(input:checked) { border-color:var(--mark); background:color-mix(in srgb,var(--mark) 14%,transparent); }
  .codes .fld { display:grid; gap:2px; font-size:12.5px; color:var(--muted); }
  .actions { display:flex; gap:8px; align-items:center; position:sticky; bottom:0; background:var(--panel); padding:8px 0 2px; border-top:1px solid var(--line); }
  .actions .sp { flex:1; }
  .editing { color:var(--mark); font-weight:650; }

  /* right panel */
  .tabs { display:flex; gap:2px; padding:6px 8px 0; border-bottom:1px solid var(--line); }
  .tab, .ktab { border:0; border-bottom:3px solid transparent; border-radius:0; background:transparent; padding:8px 12px; color:var(--muted); }
  .tab.on, .ktab.on { color:var(--ink); border-bottom-color:var(--mark); font-weight:650; }
  .pane { display:none; flex:1; min-height:0; }
  .pane.on { display:flex; flex-direction:column; }
  table { border-collapse:collapse; width:100%; font-size:13px; }
  th { position:sticky; top:0; background:var(--panel); text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); font-weight:650; white-space:nowrap; max-width:130px; overflow:hidden; text-overflow:ellipsis; }
  td { padding:7px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
  td.t button { font:13px var(--mono); padding:2px 7px; }
  td.n { min-width:160px; white-space:pre-wrap; word-break:break-word; }
  td.c { color:var(--ink); }
  .rng { color:var(--muted); font-weight:400; font-size:11.5px; }
  input.bad { border-color:var(--bad); outline:2px solid color-mix(in srgb,var(--bad) 35%,transparent); }
  .colrow .range { display:flex; gap:6px; align-items:center; color:var(--muted); font-size:12.5px; }
  .colrow .range input { width:70px; }
  td.c.num { text-align:center; font-variant-numeric:tabular-nums; }
  tr.on td { background:color-mix(in srgb,var(--mark) 10%,transparent); }
  tr.now td { background:color-mix(in srgb,var(--mark) 9%,transparent); }
  tr.now td:first-child { box-shadow:inset 3px 0 0 var(--mark); }
  .cue { display:grid; grid-template-columns:62px 1fr auto; gap:8px; padding:6px 12px; border-bottom:1px solid var(--line); align-items:start; }
  .cue.now { background:color-mix(in srgb,var(--mark) 10%,transparent); }
  .cue .tm { font:12.5px var(--mono); color:var(--muted); cursor:pointer; background:none; border:0; padding:0; text-align:left; }
  .cue button { padding:2px 8px; font-size:12px; }
  .vtab { padding:14px; display:grid; gap:12px; align-content:start; overflow:auto; }
  .vtab dl { margin:0; display:grid; grid-template-columns:90px 1fr; gap:4px 10px; }
  .vtab dt { color:var(--muted); } .vtab dd { margin:0; word-break:break-word; }
  footer { padding:6px 16px; color:var(--muted); font-size:12.5px; border-top:1px solid var(--line); background:var(--panel); display:flex; gap:14px; flex-wrap:wrap; }
  footer .sp { flex:1; }
  footer .exportwarn { flex-basis:100%; color:var(--bad); font-weight:600; }
  #toast { position:fixed; bottom:44px; left:50%; transform:translateX(-50%); background:var(--ink); color:var(--bg); padding:8px 14px; border-radius:8px; opacity:0; pointer-events:none; transition:opacity .18s; }
  #toast.on { opacity:1; }

  .menu { position:relative; }
  .menu summary { list-style:none; cursor:pointer; border:1px solid var(--line); background:var(--panel); border-radius:7px; padding:7px 12px; }
  .menu summary::-webkit-details-marker { display:none; }
  .menu[open] summary { border-color:var(--muted); }
  .menu .items { position:absolute; right:0; top:calc(100% + 4px); z-index:20; background:var(--panel); border:1px solid var(--line); border-radius:9px; min-width:290px; box-shadow:0 8px 24px rgba(0,0,0,.18); padding:4px; display:grid; }
  .menu .items button { text-align:left; border:0; background:transparent; padding:8px 10px; border-radius:6px; }
  .menu .items button:hover { background:var(--sunk); }
  .menu .items small { display:block; color:var(--muted); font-size:12px; }
  .codebox { display:grid; gap:8px; }
  .picker { position:relative; }
  .applied { display:flex; flex-wrap:wrap; gap:5px; }
  .chip { --cc:#7a8794; display:inline-flex; align-items:center; gap:6px; padding:2px 3px 2px 8px; border-radius:99px; border:1px solid var(--cc); background:color-mix(in srgb,var(--cc) 14%,transparent); font-size:12.5px; line-height:1.4; }
  .chip.sm { padding:1px 8px; font-size:12px; }
  .chip .x { border:0; background:transparent; padding:0 6px; cursor:pointer; color:var(--muted); border-radius:99px; }
  .chip .x:hover { color:var(--ink); background:color-mix(in srgb,var(--cc) 25%,transparent); }
  .cdot { width:9px; height:9px; border-radius:50%; background:var(--cc,#7a8794); flex:none; display:inline-block; }
  .dd { position:absolute; z-index:15; left:0; right:0; top:calc(100% + 3px); background:var(--panel); border:1px solid var(--line); border-radius:8px; box-shadow:0 8px 24px rgba(0,0,0,.18); max-height:250px; overflow:auto; }
  .dd .opt { display:flex; align-items:center; gap:8px; padding:6px 10px; cursor:pointer; font-size:13px; }
  .dd .opt.on, .dd .opt:hover { background:var(--sunk); }
  .dd .opt .pth { color:var(--muted); font-size:12px; }
  .dd { max-height:300px; }
  .dd.up { top:auto; bottom:calc(100% + 3px); box-shadow:0 -8px 24px rgba(0,0,0,.18); }
  .dd .opt { gap:6px; padding-top:5px; padding-bottom:5px; }
  .dd .opt .tog { width:20px; height:20px; flex:none; display:inline-grid; place-items:center; border:0; padding:0; border-radius:5px; background:transparent; color:var(--muted); font-size:12px; line-height:1; }
  .dd .opt button.tog:hover { background:var(--line); color:var(--ink); }
  .dd .opt.ctx .nm { color:var(--muted); }
  .dd .opt.applied .nm { font-weight:650; }
  .dd .opt .ok { margin-left:auto; color:var(--ok); font-size:11.5px; font-weight:600; }
  .dd .opt .hk { margin-left:auto; } .dd .opt .ok + .hk { margin-left:8px; }
  .dd .none { padding:8px 10px; color:var(--muted); font-size:13px; }
  .codes label.chk { border-left:4px solid var(--cc, var(--line)); }
  .codes label.chk:has(input:checked) { border-color:var(--cc, var(--mark)); background:color-mix(in srgb,var(--cc, var(--mark)) 16%,transparent); }
  td.cc { white-space:normal; min-width:150px; max-width:220px; }
  .tags { display:flex; flex-wrap:wrap; gap:4px; }
  .tag { --cc:#7a8794; display:inline-block; max-width:100%; font-size:12px; line-height:1.35; padding:2px 7px 2px 6px; border-radius:4px;
         border-left:3px solid var(--cc); background:color-mix(in srgb,var(--cc) 13%,transparent); color:var(--ink); overflow-wrap:anywhere; }
  .tag:hover { background:color-mix(in srgb,var(--cc) 24%,transparent); }
  .colrow.code { grid-template-columns:24px 38px minmax(170px,1fr) auto minmax(0,max-content); align-items:center; }
  .colrow.code .def { grid-column:1 / -1; }
  .colrow.code input[type=color] { width:34px; height:34px; padding:2px; border-radius:7px; cursor:pointer; background:var(--sunk); border:1px solid var(--line); }
  .colrow.code.child input[type=color] { opacity:.65; }
  .colrow .btns { flex-wrap:wrap; justify-content:flex-end; }
  .dsub { padding:10px 18px 0; color:var(--muted); font-size:13px; }
  #dlgCols .db { max-height:50vh; }
  #dlgCols { width:min(1040px,96vw); }
  .hh { font-size:14px; margin:4px 0 0; }
  .histrow { display:flex; gap:12px; align-items:center; justify-content:space-between; padding:9px 10px; border:1px solid var(--line); border-radius:9px; background:var(--sunk); }
  .histrow small { display:block; color:var(--muted); font-size:12px; }
  .histrow small.def { font-style:italic; }
  .histlog { font-size:12.5px; }
  .histlog th { position:static; }
  .histlog td small { display:block; color:var(--muted); font-size:11.5px; }
  .histlog td:nth-child(-n+3) { white-space:nowrap; }
  .trow { display:flex; gap:8px; } .trow input { flex:1; }
  .trow2 { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
  .tblind { display:flex; gap:10px; align-items:flex-start; padding:10px 12px; border:1px solid var(--line); border-radius:9px; background:var(--sunk); }
  .tblind input { margin-top:3px; } .tblind small { display:block; color:var(--muted); font-size:12.5px; margin-top:2px; }
  .tcoders { font-size:13px; } .tcoders th { position:static; } .tcoders td.n { text-align:right; font-variant-numeric:tabular-nums; }
  .tcoders tr.me td:first-child { font-weight:650; }
  .tresult { border:1px solid var(--ok); color:var(--ink); background:color-mix(in srgb,var(--ok) 9%,transparent); border-radius:9px; padding:10px 12px; font-size:13px; }
  .tresult.bad { border-color:var(--bad); background:color-mix(in srgb,var(--bad) 8%,transparent); }
  .thow { font-size:13px; color:var(--muted); } .thow summary { cursor:pointer; } .thow li { margin:4px 0; }
  .shotsp { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .shotsp small { color:var(--muted); font-size:12.5px; }
  .shotchip { position:relative; display:inline-block; }
  .shotchip img { height:46px; border-radius:5px; border:1px solid var(--line); display:block; }
  .shotchip .x { position:absolute; top:-7px; right:-7px; width:20px; height:20px; padding:0; border-radius:50%; font-size:13px; line-height:1; background:var(--panel); }
  .nshots { display:flex; gap:6px; margin-top:6px; flex-wrap:wrap; }
  .nshots img { height:54px; border-radius:5px; border:1px solid var(--line); display:block; }
  .gallery { display:grid; grid-template-columns:repeat(auto-fill,minmax(120px,1fr)); gap:10px; }
  .gallery figure { margin:0; border:1px solid var(--line); border-radius:8px; overflow:hidden; background:var(--sunk); }
  .gallery img { width:100%; aspect-ratio:16/10; object-fit:cover; display:block; cursor:pointer; background:#000; }
  .gallery figcaption { display:flex; justify-content:space-between; align-items:center; padding:2px 4px; }
  .gallery figcaption button { padding:2px 6px; font:12px var(--mono); }
  .screen.flash { animation:shotflash .35s ease-out; }
  @keyframes shotflash { from { box-shadow:inset 0 0 0 400px rgba(255,255,255,.55); } }
  .ncoder { display:inline-block; margin-top:3px; font-size:11px; color:var(--muted); border:1px solid var(--line); border-radius:99px; padding:0 7px; }
  .followbar { display:flex; align-items:center; justify-content:space-between; gap:8px; padding:5px 12px; font-size:12.5px; color:var(--muted); border-bottom:1px solid var(--line); background:var(--sunk); }
  .followbar[hidden] { display:none; } .followbar button { padding:2px 10px; font-size:12px; }
  .blindnote { padding:6px 12px; font-size:12.5px; color:var(--muted); border-bottom:1px solid var(--line); background:var(--sunk); }
  .filters { margin-top:8px; font-size:13px; }
  .filters summary { cursor:pointer; color:var(--muted); }
  .fgrid { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:6px 8px; margin:8px 0 4px; }
  .fgrid label { display:grid; gap:2px; color:var(--muted); font-size:12px; }
  .fgrid select, .fgrid input { padding:4px 6px; font-size:12px; width:100%; min-width:0; }
  dialog:focus-visible, dialog .db:focus-visible { outline:none; }
  .fgrid .wide { grid-column:1 / -1; }
  .libcount { color:var(--muted); font-size:12px; padding:6px 2px 0; }
  .presets { display:flex; gap:6px; flex-wrap:wrap; align-items:center; }
  .metagroup { border:1px solid var(--line); border-radius:9px; padding:8px 12px 10px; margin:0 0 10px; }
  .metagroup legend { font-weight:650; padding:0 6px; }
  .metagrid { display:grid; grid-template-columns:repeat(auto-fill,minmax(230px,1fr)); gap:8px 14px; }
  .metagrid label { display:flex; gap:8px; align-items:flex-start; }
  .metagrid label small { color:var(--muted); display:block; }
  .vtab a { color:var(--mark); word-break:break-all; }
  dialog { border:1px solid var(--line); border-radius:12px; background:var(--panel); color:var(--ink); padding:0; width:min(760px,94vw); max-height:90vh; }
  dialog::backdrop { background:rgba(0,0,0,.5); }
  dialog .dh { padding:14px 18px; border-bottom:1px solid var(--line); font-weight:650; font-size:16px; }
  dialog .db { padding:16px 18px; overflow:auto; max-height:64vh; display:grid; gap:14px; }
  dialog .df { padding:12px 18px; border-top:1px solid var(--line); display:flex; gap:8px; justify-content:flex-end; }
  .row2 { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  .fld2 { display:grid; gap:4px; } .fld2 > span { font-weight:600; } .fld2 small { color:var(--muted); }
  .colrow { display:grid; grid-template-columns:1.1fr 110px 1fr auto; gap:8px; align-items:start; padding:10px; border:1px solid var(--line); border-radius:9px; background:var(--sunk); }
  .colrow .def { grid-column:1 / -1; }
  .colrow .btns { display:flex; gap:4px; }
  .colrow .btns button { padding:4px 8px; }
  @media (max-width:1100px) { .grid, .grid.nolib { grid-template-columns:1fr; overflow:auto; } .app { height:auto; min-height:100vh; } }

  /* mode switch + Collect view */
  .seg { display:inline-flex; border:1px solid var(--line); border-radius:8px; padding:2px; background:var(--sunk); }
  .seg button { border:0; background:transparent; padding:5px 14px; border-radius:6px; color:var(--muted); }
  .seg button.on { background:var(--panel); color:var(--ink); font-weight:650; box-shadow:0 1px 2px rgba(0,0,0,.12); }
  body.collecting .codeonly, body.analyzing .codeonly { display:none !important; }
  .collect { overflow:auto; min-height:0; padding:18px 16px 40px; }
  .collect .wrap { max-width:920px; margin:0 auto; display:grid; gap:14px; }
  .collect .intro { margin:0; color:var(--muted); max-width:70ch; }
  .collect .card { padding:0; }
  .collect .tabs { padding:6px 12px 0; }
  .collect .body { padding:16px 18px 18px; display:grid; gap:12px; }
  .collect label.big { font-weight:650; }
  .collect textarea { min-height:110px; font:13.5px/1.5 var(--mono); }
  .shub { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
  .shub button { display:grid; gap:2px; text-align:left; padding:10px 12px; }
  .shub small { color:var(--muted); font-weight:400; font-size:12.5px; }
  .helpq { width:22px; height:22px; border-radius:50%; padding:0; font-size:13px; font-weight:700; margin-left:6px; vertical-align:middle; line-height:1; }
  .thowpop { margin:12px 18px 0; padding:10px 14px; border:1px solid var(--line); border-radius:9px; background:var(--sunk); font-size:13.5px; }
  .thowpop ol { margin:6px 0 0; padding-left:20px; display:grid; gap:4px; }
  .addsub { justify-self:start; border:1.5px dashed var(--mark); background:color-mix(in srgb,var(--mark) 8%,transparent); color:var(--mark); font-weight:650; font-size:13px; padding:7px 14px; border-radius:8px; }
  .addsub:hover { background:color-mix(in srgb,var(--mark) 16%,transparent); }
  .colrow .btns button:disabled { opacity:.35; cursor:default; }
  .colrow .btns button { white-space:nowrap; font-size:12.5px; }
  .colrow .btns .subbtn { color:var(--mark); border-color:var(--mark); font-weight:650; }
  .colrow .tog { width:24px; height:24px; padding:0; border:0; background:none; cursor:pointer; color:var(--muted); font-size:13px; }
  .colrow .tog.none { visibility:hidden; }
  .colrow .kids { font-size:12px; color:var(--muted); white-space:nowrap; }
  .colrow select.hk { width:auto; font:12px/1.2 var(--mono); padding:3px 6px; border-radius:6px; color:var(--muted); background:var(--panel); border:1px solid var(--line); }
  .colrow select.hk.set { color:var(--ink); border-color:var(--ink); }
  .chead h2 { margin:0 0 4px; font-size:20px; }
  .cgroups { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:12px; font-size:13.5px; }
  .cgroup { border:1px solid var(--line); border-radius:9px; padding:8px 12px 12px; margin:0; display:grid; gap:9px; align-content:start; }
  .cgroup legend { font-weight:650; font-size:12px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); padding:0 4px; }
  .cgroup label { display:flex; gap:8px; align-items:flex-start; }
  .cgroup input[type=checkbox] { margin-top:3px; }
  .cgroup .num { display:flex; gap:8px; align-items:center; justify-content:space-between; }
  .cgroup .num input, .cgroup .num select { width:auto; max-width:120px; }
  .cgroup input[type=number] { width:80px; }
  .cgroup small { display:block; color:var(--muted); font-size:12.5px; }
  .cfail { margin:0 18px 16px; border:1px solid var(--line); border-radius:9px; padding:8px 12px; font-size:13.5px; }
  .cfail summary { cursor:pointer; font-weight:650; }
  .cfail p { margin:8px 0 4px; } .cfail ol { margin:4px 0 4px; padding-left:22px; display:grid; gap:3px; }
  .cpop { width:min(460px,92vw); }
  .cpop .dh { display:flex; justify-content:space-between; align-items:center; }
  .cpop .dh .x { border:0; background:none; font-size:20px; line-height:1; padding:0 4px; cursor:pointer; color:var(--muted); }
  .cpop .db p { margin:0; }
  .copts { display:grid; grid-template-columns:repeat(auto-fit,minmax(250px,1fr)); gap:10px 24px; font-size:13.5px; }
  .copts label { display:flex; gap:8px; align-items:flex-start; }
  .copts input[type=checkbox] { margin-top:3px; }
  .copts .num { display:flex; gap:8px; align-items:center; justify-content:space-between; }
  .copts .num input, .copts .num select { width:auto; max-width:120px; }
  .copts input[type=number] { width:80px; }
  .copts small, .chint { display:block; color:var(--muted); font-size:12.5px; }
  .csearch { display:flex; gap:8px; flex-wrap:wrap; align-items:center; font-size:13.5px; }
  .csearch input[type=text] { flex:1; min-width:200px; width:auto; }
  .csearch input[type=number] { width:76px; }
  .crow { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  .cmsg { color:var(--bad); font-size:13.5px; min-height:1.2em; }
  .banner { border:1px solid var(--bad); color:var(--bad); background:color-mix(in srgb,var(--bad) 8%,transparent); border-radius:9px; padding:10px 14px; font-size:13.5px; display:grid; gap:4px; }
  .banner.info { border-color:var(--line); color:var(--ink); background:var(--panel); }
  .job { border-top:1px solid var(--line); padding:12px 0; }
  .job:first-child { border-top:0; padding-top:0; }
  .jobhead { display:flex; justify-content:space-between; gap:10px; flex-wrap:wrap; align-items:center; }
  .pill { font-size:12px; padding:1px 9px; border-radius:99px; border:1px solid var(--line); color:var(--muted); }
  .pill.running { color:var(--mark); border-color:var(--mark); } .pill.finished { color:var(--ok); border-color:var(--ok); }
  .collect .body { grid-template-columns:minmax(0,1fr); } .collect .body > *, .collect .wrap > * { min-width:0; }   /* a long link can't stretch the page */
  .job table { width:100%; } .job table td:last-child { overflow-wrap:anywhere; }
  .jcur { font:12px var(--mono); color:var(--muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-top:3px; }
  .job table td { padding:5px 8px 5px 0; }
  .job td.st { white-space:nowrap; font-weight:650; width:1%; } .job td.st.ok { color:var(--ok); } .job td.st.fail { color:var(--bad); } .job td.st.skip { color:var(--muted); }
  .job td.id { font:12px var(--mono); color:var(--muted); white-space:nowrap; width:1%; }
  .collect details summary { cursor:pointer; color:var(--muted); }
</style>
</head>
<body>
<div class="app">
  <header>
    <h1>Coding Desk</h1>
    <label class="proj" title="Each project has its own videos and coding"><span class="sr">Project</span><select id="projSel"></select></label>
    <div class="seg" role="tablist" aria-label="Mode"><button id="modeCollect" type="button" role="tab">Collect</button><button id="modeCode" type="button" role="tab" class="on">Code</button><button id="modeAnalyze" type="button" role="tab">Analyze</button></div>
    <span class="sp"></span>
    <button class="who" id="btnWho" type="button" title="Your name, blind coding, and sharing or merging coders' work">Coding as <strong id="coder"></strong> <span class="edit">Team</span></button>
    <details class="menu" id="dlMenu"><summary>Download</summary><div class="items">
      <button id="dlVideos" type="button">Videos (CSV)<small>One row per video: metadata, your properties, progress</small></button>
      <button id="dlNotes" type="button">Coded notes (CSV)<small>One row per note, with its codes</small></button>
      <button id="dlBook" type="button">Codebook (CSV)<small>What each column means</small></button>
      <button id="dlBookLog" type="button">Codebook history (CSV)<small>Every change: what, when, who</small></button>
      <button id="dlAll" type="button">Everything (zip)<small>All three, plus a short guide to joining them</small></button>
    </div></details>
    <button id="btnSettings">Settings</button>
    <button id="btnQuit" type="button" class="ghost" title="Stop Coding Desk. Your work is already saved.">Quit</button>
    <button id="btnTour" class="tourbtn" type="button" title="Take the tour" aria-label="Take the tour">?</button>
  </header>

  <div class="collect" id="collect" hidden>
    <div class="wrap">
      <div class="chead"><h2>Video Collectors</h2>
      <p class="intro">Coding Desk downloads YouTube and TikTok videos with their details, captions and comments. New videos show up in the Code tab automatically. All data is saved on this computer.</p></div>
      <div class="banner" id="cBanner" hidden role="alert"></div>
      <div class="banner info" id="cLibNote" hidden></div>
      <section class="card">
        <div class="tabs" role="tablist">
          <button class="tab on" type="button" data-plat="tiktok">TikTok</button>
          <button class="tab" type="button" data-plat="youtube">YouTube</button>
        </div>
        <div class="body" data-form="tiktok">
          <label class="big" for="ttUrls">TikTok links, one per line</label>
          <textarea id="ttUrls" placeholder="https://www.tiktok.com/@username/video/1234567890&#10;https://www.tiktok.com/@username&#10;https://www.tiktok.com/tag/midterms2026&#10;https://vm.tiktok.com/AbCdEf/"></textarea>
          <small class="chint">A video, profile, hashtag, collection, sound page or vm.tiktok.com link.</small>
          <div class="cgroups">
            <fieldset class="cgroup"><legend>General</legend>
              <label><input type="checkbox" id="ttSkip" checked><span>Skip videos already collected</span></label>
              <div class="num"><span>Max videos per profile or tag</span><input type="number" id="ttLimit" value="30" min="1" max="500"></div>
              <div class="num"><span>Pause between videos (sec)</span><input type="number" id="ttDelay" value="3" min="1" max="30"></div>
            </fieldset>
            <fieldset class="cgroup"><legend>Captions</legend>
              <label><input type="checkbox" id="ttCaptions"><span>Save captions when available<small>Many TikToks have none.</small></span></label>
            </fieldset>
            <fieldset class="cgroup"><legend>Comments</legend>
              <label><input type="checkbox" id="ttComments" data-pop="popTtComments"><span>Collect comments</span></label>
              <div class="num"><span>Max comments per video</span><input type="number" id="ttMaxc" value="200" min="1" max="5000"></div>
            </fieldset>
            <fieldset class="cgroup"><legend>Login</legend>
              <label><input type="checkbox" id="ttCookies" data-pop="popTtCookies"><span>Use my Chrome login to reduce blocking</span></label>
            </fieldset>
          </div>
        </div>
        <div class="body" data-form="youtube" hidden>
          <label class="big" for="ytUrls">YouTube links, one per line</label>
          <textarea id="ytUrls" placeholder="https://www.youtube.com/watch?v=...&#10;https://www.youtube.com/shorts/...&#10;https://www.youtube.com/@channelname&#10;https://www.youtube.com/playlist?list=...&#10;https://youtu.be/..."></textarea>
          <div class="csearch">
            <label for="ytQ" style="font-weight:650">Or search YouTube for</label>
            <input type="text" id="ytQ" placeholder="e.g. SAVE Act married women">
            <span>up to</span><input type="number" id="ytN" value="20" min="1" max="200">
            <label><input type="checkbox" id="ytByDate"> newest first</label>
          </div>
          <div class="cgroups">
            <fieldset class="cgroup"><legend>General</legend>
              <label><input type="checkbox" id="ytSkip" checked><span>Skip videos already collected</span></label>
              <div class="num"><span>Video quality</span><select id="ytQuality"><option value="720">Up to 720p</option><option value="480">Up to 480p</option><option value="360">360p (smallest)</option></select></div>
              <div class="num"><span>Skip videos longer than (min, 0 = no limit)</span><input type="number" id="ytMaxMin" value="60" min="0" max="1000"></div>
              <div class="num"><span>Max videos per channel, playlist or search</span><input type="number" id="ytLimit" value="30" min="1" max="500"></div>
              <div class="num"><span>Pause between videos (sec)</span><input type="number" id="ytDelay" value="3" min="1" max="30"></div>
            </fieldset>
            <fieldset class="cgroup"><legend>Captions</legend>
              <label><input type="checkbox" id="ytCaptions" checked><span>Save captions and a transcript<small>Includes auto-generated captions.</small></span></label>
              <div class="num"><span>Caption languages</span><input type="text" id="ytLangs" value="en" style="width:90px"></div>
            </fieldset>
            <fieldset class="cgroup"><legend>Comments</legend>
              <label><input type="checkbox" id="ytComments"><span>Collect comments<small>No login needed.</small></span></label>
              <div class="num"><span>Max comments per video</span><input type="number" id="ytMaxc" value="200" min="1" max="10000"></div>
              <div class="num"><span>Which comments</span><select id="ytSort"><option value="top">Top first</option><option value="new">Newest first</option></select></div>
              <label><input type="checkbox" id="ytReplies"><span>Include replies<small>Up to 20 per comment; counts toward the max.</small></span></label>
            </fieldset>
            <fieldset class="cgroup"><legend>Login</legend>
              <label><input type="checkbox" id="ytCookies" data-pop="popYtCookies"><span>Use my Chrome login (only if YouTube asks you to sign in)</span></label>
            </fieldset>
          </div>
        </div>
        <div class="body" style="padding-top:0">
          <div class="crow">
            <button class="primary" id="cGo" type="button">Start collecting</button>
            <button id="cFolder" type="button">Open folder</button>
            <button id="cCsv" type="button">Download metadata.csv</button>
            <button id="cCcsv" type="button">Download comments.csv</button>
          </div>
          <div class="cmsg" id="cMsg" role="alert"></div>
        </div>
      </section>
      <section class="card">
        <div class="hd">Progress <span class="sp" style="flex:1"></span><button id="cToCode" type="button" hidden>Code the new videos &rarr;</button></div>
        <div class="body" id="cJobs"><p class="empty" style="padding:0">Nothing running yet. Paste links above and press Start collecting.</p></div>
        <div class="body" style="padding-top:0"><small class="chint" id="cCounts"></small><small class="chint" id="cWhere"></small></div>
        <details class="cfail" data-form="tiktok"><summary>If downloads keep failing</summary>
          <p>TikTok often blocks automated requests. Try these in order:</p>
          <ol><li>Tick <b>Use my Chrome login</b>.</li><li>Raise the pause to 6&ndash;10 seconds.</li><li>Quit and restart Coding Desk, answering <b>y</b> to update the downloader.</li><li>Collect fewer videos at once.</li></ol>
          <p><b>Comments:</b> if the Chrome window shows a puzzle or login prompt, solve it there and start again. Finished videos are skipped.</p></details>
        <details class="cfail" data-form="youtube" hidden><summary>If downloads keep failing</summary>
          <p>YouTube sometimes asks automated tools to prove they're not a bot. Try these in order:</p>
          <ol><li>Quit and restart Coding Desk, answering <b>y</b> to update the downloader.</li><li>Make sure Node.js is installed (nodejs.org).</li><li>Raise the pause to 6&ndash;10 seconds and collect fewer videos at once.</li><li>Tick <b>Use my Chrome login</b>.</li><li>Wait a while or switch networks. VPNs are blocked far more often.</li></ol></details>
      </section>
    </div>
  </div>

  <div class="analyze" id="analyze" hidden></div>

  <div class="grid" id="grid">
    <section class="card" id="lib">
      <div class="libhd"><span>Videos</span><button type="button" id="btnLib" class="ghost libtog" title="Hide the video list" aria-label="Hide the video list">&laquo;</button></div>
      <button type="button" id="btnLibOpen" class="librail" title="Show the video list" aria-label="Show the video list"><span>&raquo;</span><span class="vlab">Videos</span></button>
      <div class="tools">
        <input type="text" id="search" placeholder="Search creator, date, caption">
        <details class="filters" id="filt">
          <summary>Filters and sort <span id="filtActive"></span></summary>
          <div class="fgrid">
            <label>Platform<select id="fPlat"></select></label>
            <label>Status<select id="fStatus"><option value="">Any</option><option value="new">Not started</option><option value="progress">In progress</option><option value="done">Finished</option></select></label>
            <label class="wide">Creator<select id="fCreator"></select></label>
            <label>Posted from<input type="date" id="fFrom"></label>
            <label>Posted to<input type="date" id="fTo"></label>
            <label class="wide">Video property<select id="fProp"></select></label>
            <label class="wide" id="fPropValWrap" hidden>Value<span id="fPropVal"></span></label>
            <label class="wide">Sort by<select id="fSort"><option value="creator">Creator, then date</option><option value="newest">Newest posted first</option><option value="oldest">Oldest posted first</option><option value="collected">Recently collected first</option></select></label>
            <button id="fReset" class="ghost wide" type="button">Reset filters</button>
          </div>
        </details>
        <div class="libcount" id="libCount"></div>
      </div>
      <div class="scroll" id="list"></div>
    </section>

    <section class="card stage" id="stage">
      <div class="screen">
        <video id="v" controls preload="metadata" playsinline></video>
        <div class="bar" id="bar" title="Orange ticks are your notes. Click to jump."><div class="head" id="head"></div></div>
      </div>
      <div id="playerr" hidden>Chrome could not play this file. It may use a codec Chrome doesn't support. Converting it to H.264 MP4 usually fixes that.</div>
      <div class="ctrl">
        <button id="bBack" title="Back (left arrow)">&minus;5s</button>
        <button id="bPlay" title="Play or pause (space)">Play</button>
        <button id="bFwd" title="Forward (right arrow)">+5s</button>
        <button id="bShot" title="Save this frame as a screenshot (S, or Alt+S while typing). While you're writing a note, it attaches to that note.">Screenshot <kbd>S</kbd></button>
        <span class="mono" id="clock" title="Current time">0:00.0</span>
        <span class="sp"></span>
        <button id="btnPrev" title="Previous video in the list">&lsaquo; Prev</button>
        <button id="btnNext" title="Next video in the list">Next video &rsaquo;</button>
        <label title="Playback speed"><select id="speed"><option value="0.5">0.5x</option><option value="0.75">0.75x</option><option value="1" selected>1x</option><option value="1.25">1.25x</option><option value="1.5">1.5x</option><option value="2">2x</option></select></label>
      </div>
      <div class="composer">
        <div class="tsrow">
          <input type="text" id="ts" value="" placeholder="--:--" aria-label="Timestamp for this note">
          <button id="tsNow" title="Use the current video time">Now</button>
          <button id="tsBack" title="Move the timestamp 2 seconds earlier">&minus;2s</button>
          <span class="hint" id="tsHint">Press <kbd>N</kbd> or start typing to note this moment.</span>
        </div>
        <textarea id="note" rows="2" placeholder="What's happening here? (Enter saves, Shift+Enter for a new line, Esc cancels)"></textarea>
        <div class="codebox">
          <div class="picker"><input type="text" id="codeSearch" autocomplete="off" placeholder="Add a code: browse, search or create (Alt+C)"><div class="dd" id="codeDD" hidden></div></div>
          <div class="applied" id="applied"></div>
          <div class="shotsp" id="shotsPending" hidden></div>
          <div class="codes" id="fields"></div>
        </div>
        <div class="actions">
          <span id="editBadge" class="editing" hidden></span>
          <span class="sp"></span>
          <button id="bDelete" hidden>Delete note</button>
          <button id="bCancel">Cancel</button>
          <button id="bSave" class="primary">Save note</button>
        </div>
      </div>
    </section>

    <section class="card" id="right">
      <div class="tabs">
        <button class="tab on" data-p="pNotes">Notes <span id="nCount"></span></button>
        <button class="tab" data-p="pTrans">Transcript</button>
        <button class="tab" data-p="pVnotes">Video notes</button>
        <button class="tab" data-p="pVideo">This video</button>
      </div>
      <div class="pane on" id="pNotes"><div class="scroll" id="notesWrap"></div></div>
      <div class="pane" id="pTrans"><div class="followbar" id="followBar" hidden><span>Auto-scroll paused while you look around.</span><button type="button" id="bFollow">Follow the video</button></div><div class="scroll" id="transWrap"></div></div>
      <div class="pane" id="pVnotes"><div class="vtab" id="vnotesTab"></div></div>
      <div class="pane" id="pVideo"><div class="vtab" id="videoTab"></div></div>
    </section>
  </div>

  <footer>
    <span id="exportWarn" class="exportwarn" role="alert" hidden></span>
    <span id="foot"></span><span class="sp"></span>
    <span class="codeonly"><kbd>N</kbd> new note &middot; <kbd>S</kbd> screenshot (<kbd>Alt</kbd>+<kbd>S</kbd> while typing) &middot; <kbd>Space</kbd> play/pause &middot; <kbd>&larr;</kbd><kbd>&rarr;</kbd> seek &middot; <kbd>Alt</kbd>+<kbd>1</kbd>&ndash;<kbd>9</kbd> hotkey codes &middot; <kbd>Alt</kbd>+<kbd>C</kbd> find a code</span>
  </footer>
</div>
<div id="toast"></div>

<dialog id="popTtComments" class="cpop"><div class="dh">Collecting TikTok comments<button type="button" class="x" aria-label="Close">&times;</button></div>
  <div class="db"><p>Coding Desk opens a separate Chrome window to read comments.</p><p>The first time, log in to TikTok in that window. Use a research account, not your personal one. Your login is saved for next time.</p></div>
  <div class="df"><button type="button" class="primary ok">I've logged into TikTok</button></div></dialog>
<dialog id="popTtCookies" class="cpop"><div class="dh">Using your Chrome login<button type="button" class="x" aria-label="Close">&times;</button></div>
  <div class="db"><p>Coding Desk reads TikTok's cookies from Chrome on this computer, which makes blocking less likely. Nothing leaves your computer.</p><p>Your Mac may ask for your computer password.</p></div>
  <div class="df"><button type="button" class="primary ok">Got it</button></div></dialog>
<dialog id="popYtCookies" class="cpop"><div class="dh">Using your Chrome login<button type="button" class="x" aria-label="Close">&times;</button></div>
  <div class="db"><p>Only needed if YouTube asks you to sign in. Coding Desk reads YouTube's cookies from Chrome on this computer.</p><p>Use a research account, not your personal one.</p></div>
  <div class="df"><button type="button" class="primary ok">Got it</button></div></dialog>

<dialog id="dlgSettings">
  <div class="dh">Settings</div>
  <div class="db">
    <div class="shub">
      <button type="button" id="btnCodebook"><b>Annotations</b><small>Codes, note fields, video properties, history</small></button>
      <button type="button" id="btnMeta"><b>Metadata</b><small>Which video details go in your spreadsheets</small></button>
    </div>
    <div class="fld2"><span>General</span></div>
    <div class="row2">
      <label class="fld2"><span>Your name</span><input type="text" id="sCoder" list="coderList" autocomplete="off" placeholder="Pick a coder or type a new name"><datalist id="coderList"></datalist></label>
      <label class="fld2"><span>Arrow-key jump (seconds)</span><input type="number" id="sSeek" min="0.5" max="60" step="0.5"></label>
    </div>
    <small id="sMetaNow" hidden></small>
    <div class="fld2"><label for="sLib">Videos folder <small style="font-weight:400">(new downloads are saved here, and the Code tab reads from here)</small></label><div class="trow"><input type="text" id="sLib" placeholder="Leave blank to use the library the Collect tab saves to"><button type="button" id="sLibPick">Choose&hellip;</button><button type="button" id="sLibReset" class="ghost" title="Use the library the Collect tab saves to">Use default</button></div><small id="sLibNow"></small></div>
    <div class="fld2"><span>When a box is left empty, save it as:</span></div>
    <div class="row2">
      <label class="fld2"><span>Yes/no columns</span><select id="sBool"><option value="0">0 (ticked = 1)</option><option value="FALSE">FALSE (ticked = TRUE)</option><option value="no">no (ticked = yes)</option><option value="blank">blank (ticked = 1)</option></select></label>
      <label class="fld2"><span>Number columns</span><select id="sNum"><option value="blank">blank</option><option value="0">0</option></select></label>
      <label class="fld2"><span>Text and pick-one columns</span><select id="sText"><option value="blank">blank</option><option value="NA">NA</option></select></label>
    </div>
    <label><input type="checkbox" id="sPause"> Pause the video and capture the time when I start typing</label>
    <label><input type="checkbox" id="sResume"> Keep playing after I save a note</label>
    <label><input type="checkbox" id="sRollup"> Count a sub-code toward its parent code in the spreadsheets<small style="display:block;color:var(--muted)">On: coding "Dark humor" also marks "Humor" in the Humor column. Off: only the exact code you picked is marked.</small></label>
    <label class="fld2"><span>Spreadsheet column names</span><select id="sCols"><option value="full">Full code paths: Polarizing rhetoric &gt; Us vs. them (easy to read; fine in Excel, pandas)</option><option value="short">Short names for R / Stata: polarizing_us_vs_them</option></select><small>Short names use only lowercase letters, numbers and _, and fit Stata's 32-character limit. codebook.csv always lists both.</small></label>
    <label><input type="checkbox" id="sRepeat"> Also copy each video's metadata and properties onto every row of coded_notes.csv<small style="display:block;color:var(--muted)">Off by default: those live in videos.csv, and you join the two files on video_file. Turn this on if you want one flat sheet.</small></label>
  </div>
  <div class="df"><button id="sCancel">Cancel</button><button id="sSave" class="primary">Save settings</button></div>
</dialog>

<dialog id="dlgCols">
  <div class="dh">Annotations</div>
  <div class="tabs" style="padding:0 14px"><button class="ktab on" id="kTabCols" type="button">Codes</button><button class="ktab" id="kTabFields" type="button">Note fields</button><button class="ktab" id="kTabProps" type="button">Video properties</button><button class="ktab" id="kTabHist" type="button">History</button></div>
  <div class="dsub" id="kHelp"></div>
  <div class="db">
    <div><button id="colAdd" type="button" class="primary">Add a column</button></div>
    <div id="colList"></div>
  </div>
  <div class="df"><button id="colCancel" type="button">Cancel</button><button id="colSave" type="button" class="primary">Save codebook</button></div>
</dialog>

<dialog id="dlgTeam">
  <div class="dh">Team coding <button type="button" class="helpq" id="tHowBtn" aria-expanded="false" title="How team coding works">?</button></div>
  <div class="thowpop" id="tHow" hidden><b>How team coding works</b><ol>
      <li>The lead collects the videos and builds the codebook, then gives each coder a copy of the project folder (in <code>projects/</code>).</li>
      <li>Each coder sets their own name here, turns on blind coding, and codes.</li>
      <li>Each coder clicks <b>Export my coding</b> and sends the file to the lead.</li>
      <li>The lead clicks <b>Import a coder's file</b> for each one, then compares coders in Analyze &gt; Intercoder reliability.</li></ol></div>
  <div class="db">
    <div class="fld2"><span>You're coding as</span>
      <div class="trow"><input type="text" id="tName" list="coderList" autocomplete="off" placeholder="Your name"><button type="button" id="tNameSave">Save name</button></div>
      <small>Every note you add is signed with this name. Each person on the team uses their own.</small></div>
    <label class="tblind"><input type="checkbox" id="tBlind"><span><b>Blind coding</b>: show me only my own notes, video properties and progress
      <small>Turn on while the team codes independently (for reliability), so no one is influenced by another coder. Turn off to see everyone's notes, each tagged with its coder.</small></span></label>
    <div class="fld2"><span>Coders in this project</span><div id="tCoders"></div></div>
    <div class="trow2">
      <div class="fld2"><span>Share your coding</span><small>Makes a small file with only your notes, video properties and progress, to send to whoever merges the team's work.</small>
        <div><button type="button" id="tExport">Export my coding</button></div></div>
      <div class="fld2"><span>Merge a coder's file</span><small>Their notes are added under their name. A newer file from the same coder replaces their older notes.</small>
        <div><input type="file" id="tFile" accept=".json,application/json" hidden><button type="button" id="tImport">Import a coder's file&hellip;</button></div></div>
    </div>
    <div id="tResult" class="tresult" hidden></div>
  </div>
  <div class="df"><button type="button" id="tClose" class="primary">Done</button></div>
</dialog>

<dialog id="dlgMeta">
  <div class="dh" id="metaTitle">Metadata</div>
  <div class="db">
    <div id="metaWelcome" hidden>
      <p style="margin:0 0 10px">Coding Desk keeps your notes and codes in a spreadsheet. First, a couple of quick choices.</p>
      <label class="fld2"><span>Your name</span><input type="text" id="mName" placeholder="Written on every note you code"></label>
    </div>
    <div class="fld2"><span>Which information should come with each video?</span>
      <small>Your picks appear in the "This video" tab and become columns in videos.csv, your one-row-per-video spreadsheet. You can change them any time in Settings &gt; Metadata.</small></div>
    <div class="presets"><button type="button" id="pRec">Recommended</button><button type="button" id="pMin">Minimal</button><button type="button" id="pAll">Everything</button><button type="button" id="pNone">Clear all</button><small id="metaCount" style="color:var(--muted)"></small></div>
    <div id="metaList"></div>
  </div>
  <div class="df"><button id="metaCancel" type="button">Cancel</button><button id="metaSave" type="button" class="primary">Save</button></div>
</dialog>

<script>
const TOKEN = "__TOKEN__";
const H = { "X-Token": TOKEN, "Content-Type": "application/json" };
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const v = $("v");
const S = { settings:{}, columns:[], properties:[], library:[], info:{}, cur:null, pending:{t:null, vals:{}, editing:null} };

async function api(path, body) {
  const r = await fetch(path, body === undefined ? { headers:H } : { method:"POST", headers:H, body:JSON.stringify(body) });
  const xp = r.headers.get("X-Export-Problem");
  if (xp !== null) showExportProblem(decodeURIComponent(xp));
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ("Request failed (" + r.status + ")"));
  return j;
}
function showExportProblem(msg) {          // the spreadsheets in coding_data couldn't be updated (the coding itself is saved)
  const el = $("exportWarn"); if (!el) return;
  el.hidden = !msg; el.textContent = msg ? "\u26a0 " + msg : "";
}
let toastTimer;
function toast(msg) { const t = $("toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("on"), 2200); }
function fmt(t) { const tt = Math.round(t * 10), m = Math.floor(tt / 600), s = (tt % 600) / 10; return m + ":" + (s < 10 ? "0" : "") + s.toFixed(1); }
function parseTime(x) {
  x = String(x).trim(); if (!x) return null;
  if (/^\d+(\.\d+)?$/.test(x)) return +x;
  const p = x.split(":"); if (p.length < 2 || p.length > 3 || p.some(q => !/^\d+(\.\d+)?$/.test(q))) return NaN;
  return p.reduce((a, q) => a * 60 + +q, 0);
}

/* ---------------- library ---------------- */
const F = { plat:"", creator:"", from:"", to:"", status:"", sort:"creator", prop:"", propVal:"" };
function visibleVideos() {
  const q = $("search").value.toLowerCase();
  const items = S.library.filter(x => {
    if (q && !((x.creator || "") + " " + (x.platform || "") + " " + x.posted + " " + x.description).toLowerCase().includes(q)) return false;
    if (F.plat && x.platform !== F.plat) return false;
    if (F.creator && x.creator !== F.creator) return false;
    const d = (x.posted || "").slice(0, 10);
    if (F.from && (!d || d < F.from)) return false;
    if (F.to && (!d || d > F.to)) return false;
    if (F.status === "new" && (x.notes > 0 || x.done)) return false;
    if (F.status === "progress" && (x.notes === 0 || x.done)) return false;
    if (F.status === "done" && !x.done) return false;
    if (F.prop) {
      const pr = S.properties.find(q => q.id === F.prop), val = (x.props || {})[F.prop];
      if (pr) {
        if (pr.type === "bool") { if (F.propVal === "no" ? val === true : val !== true) return false; }
        else if (pr.type === "choice") { if (F.propVal === "__none__") { if (val != null) return false; } else if (F.propVal && val !== F.propVal) return false; }
        else if (pr.type === "text") { if (F.propVal && !String(val == null ? "" : val).toLowerCase().includes(F.propVal.toLowerCase())) return false; }
        else if (pr.type === "number") { if (F.propVal !== "" && !(val != null && Number(val) >= Number(F.propVal))) return false; }
      }
    }
    return true;
  });
  if (F.sort === "newest") items.sort((a, b) => (b.posted || "").localeCompare(a.posted || ""));
  else if (F.sort === "oldest") items.sort((a, b) => (a.posted || "9999").localeCompare(b.posted || "9999"));
  else if (F.sort === "collected") items.sort((a, b) => (b.scraped || "").localeCompare(a.scraped || ""));
  return items;
}
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function postedLine(x) {                 // HTML: "Nov 4, 2026 [YouTube]" (the exact post time is in the "This video" tab)
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(x.posted || "");
  const date = m ? `${MONTHS[+m[2] - 1]} ${+m[3]}, ${m[1]}` : "No post date";
  const cls = x.platform === "YouTube" ? "yt" : x.platform === "TikTok" ? "tt" : "";
  return `<span>${esc(date)}</span>` + (x.platform ? `<span class="plat ${cls}">${esc(x.platform)}</span>` : "");
}
function renderLibrary() {
  if (!S.library.length) {
    $("libCount").textContent = "";
    $("list").innerHTML = `<p class="empty">No videos found in <code>${esc(S.info.library_path)}</code>.<br><br>Collect some in the Collect tab, or choose another folder in Settings.</p>`; return;
  }
  const items = visibleVideos();
  const active = [F.plat, F.creator, F.from, F.to, F.status, F.prop].filter(Boolean).length;
  $("filtActive").textContent = active ? "(" + active + " active)" : "";
  $("libCount").textContent = items.length + " of " + S.library.length + " videos";
  let html = "";
  for (const x of items) {
    const on = S.cur && S.cur.key === x.key ? " on" : "";
    const nn = `${x.notes} note${x.notes === 1 ? "" : "s"}`;
    const [scls, status] = x.done ? ["done", "&#10003; Finished &middot; " + nn] : x.notes ? ["prog", "In progress &middot; " + nn] : ["", "Not started"];
    html += `<button class="vid${on}" data-k="${esc(x.key)}" title="${esc(x.description)}">`
      + `<span class="vtitle">${esc(x.description || "(no title)")}</span>`
      + `<span class="vch">@${esc(x.creator || "unknown")}</span>`
      + `<span class="vwhen">${postedLine(x)}</span>`
      + `<span class="vn ${scls}">${status}</span></button>`;
  }
  $("list").innerHTML = html || `<p class="empty">No videos match these filters.</p>`;
}
function fillFilterOptions() {
  const plats = [...new Set(S.library.map(x => x.platform).filter(Boolean))].sort();
  const creators = [...new Set(S.library.map(x => x.creator).filter(Boolean))].sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
  $("fPlat").innerHTML = `<option value="">All</option>` + plats.map(p => `<option value="${esc(p)}">${esc(p)}</option>`).join("");
  $("fCreator").innerHTML = `<option value="">All</option>` + creators.map(c => `<option value="${esc(c)}">@${esc(c)}</option>`).join("");
  if (!plats.includes(F.plat)) F.plat = "";
  if (!creators.includes(F.creator)) F.creator = "";
  $("fPlat").value = F.plat; $("fCreator").value = F.creator;
  fillPropFilter();
}
function fillPropFilter() {
  $("fProp").innerHTML = `<option value="">Any</option>` + S.properties.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("");
  if (!S.properties.some(p => p.id === F.prop)) { F.prop = ""; F.propVal = ""; }
  $("fProp").value = F.prop; renderPropValue();
}
function renderPropValue() {
  const pr = S.properties.find(p => p.id === F.prop), wrap = $("fPropValWrap");
  wrap.hidden = !pr; if (!pr) { $("fPropVal").innerHTML = ""; return; }
  let html;
  if (pr.type === "bool") html = `<select id="fPV"><option value="yes">Yes (ticked)</option><option value="no">No (not ticked)</option></select>`;
  else if (pr.type === "choice") html = `<select id="fPV"><option value="">Any answer</option>${pr.choices.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("")}<option value="__none__">(not answered)</option></select>`;
  else if (pr.type === "number") html = `<input type="number" step="any" id="fPV" placeholder="at least...">`;
  else html = `<input type="text" id="fPV" placeholder="contains...">`;
  $("fPropVal").innerHTML = html;
  if (pr.type === "bool" && !F.propVal) F.propVal = "yes";
  $("fPV").value = F.propVal;
  $("fPV").addEventListener("input", () => { F.propVal = $("fPV").value; renderLibrary(); });
}
$("fProp").addEventListener("change", () => { F.prop = $("fProp").value; F.propVal = ""; renderPropValue(); renderLibrary(); });
[["fPlat","plat"],["fCreator","creator"],["fFrom","from"],["fTo","to"],["fStatus","status"],["fSort","sort"]].forEach(([id, k]) =>
  $(id).addEventListener("change", () => { F[k] = $(id).value; renderLibrary(); }));
$("fReset").onclick = () => { Object.assign(F, { plat:"", creator:"", from:"", to:"", status:"", sort:"creator", prop:"", propVal:"" }); $("fProp").value = ""; renderPropValue();
  ["fPlat","fCreator","fFrom","fTo","fStatus"].forEach(id => $(id).value = ""); $("fSort").value = "creator"; $("search").value = ""; renderLibrary(); };
$("list").addEventListener("click", e => { const b = e.target.closest(".vid"); if (b) openVideo(b.dataset.k); });
$("search").addEventListener("input", renderLibrary);
async function refreshLibrary() { S.library = (await api("/api/library")).videos; fillFilterOptions(); renderLibrary(); }
function stepVideo(d) {
  const list = visibleVideos();
  if (!list.length) return;
  const i = list.findIndex(x => S.cur && x.key === S.cur.key);
  const n = list[Math.min(Math.max(i + d, 0), list.length - 1)];
  if (n) openVideo(n.key);
}
$("btnPrev").onclick = () => stepVideo(-1); $("btnNext").onclick = () => stepVideo(1);
$("btnLib").onclick = () => $("grid").classList.add("nolib");
$("btnLibOpen").onclick = () => $("grid").classList.remove("nolib");

/* ---------------- open a video ---------------- */
async function openVideo(key) {
  const d = await api("/api/video?v=" + encodeURIComponent(key));
  S.cur = d; resetPending();
  $("playerr").hidden = true;
  v.src = "/media?v=" + encodeURIComponent(key) + "&t=" + encodeURIComponent(TOKEN);
  v.playbackRate = +$("speed").value;
  renderNotes(); renderTranscript(); renderVideoTab(); renderMarks(); renderLibrary();
  try { localStorage.setItem("cd_last", key); } catch (e) {}
}
v.addEventListener("error", () => { if (S.cur) $("playerr").hidden = false; });
v.addEventListener("loadedmetadata", () => { syncBar(); renderMarks(); });
window.addEventListener("resize", syncBar);
function syncBar() { $("bar").style.width = Math.max(v.clientWidth, 200) + "px"; }

/* ---------------- player controls ---------------- */
function togglePlay() { v.paused ? v.play() : v.pause(); }
function seekBy(d) { v.currentTime = Math.max(0, Math.min((v.duration || 1e9), v.currentTime + d)); }
$("bPlay").onclick = togglePlay;
$("bBack").onclick = () => seekBy(-S.settings.seek_step); $("bFwd").onclick = () => seekBy(S.settings.seek_step);
$("speed").onchange = () => { v.playbackRate = +$("speed").value; };
v.addEventListener("play", () => $("bPlay").textContent = "Pause");
v.addEventListener("pause", () => $("bPlay").textContent = "Play");
v.addEventListener("timeupdate", () => {
  $("clock").textContent = fmt(v.currentTime);
  if (v.duration) $("head").style.left = (v.currentTime / v.duration * 100) + "%";
  highlightNow();
});
$("bar").addEventListener("click", e => {
  const r = $("bar").getBoundingClientRect(); if (v.duration) v.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * v.duration;
});
function renderMarks() {
  const bar = $("bar"); bar.querySelectorAll(".tick").forEach(x => x.remove());
  if (!S.cur || !v.duration) return;
  for (const n of S.cur.notes) {
    const t = document.createElement("div"); t.className = "tick"; t.style.left = (n.t / v.duration * 100) + "%";
    const first = codes().find(c => n.vals[c.id] === true); if (first) t.style.background = colorOf(first, codeMap());
    t.title = fmt(n.t) + "  " + n.text.slice(0, 80); bar.insertBefore(t, $("head"));
  }
}
function highlightNow() {
  const t = v.currentTime; let best = null;
  for (const n of (S.cur ? S.cur.notes : [])) if (n.t <= t + 0.05) best = n.id;
  document.querySelectorAll("#notesWrap tr[data-id]").forEach(tr => tr.classList.toggle("now", tr.dataset.id === best));
  document.querySelectorAll("#transWrap .cue").forEach(c => c.classList.toggle("now", +c.dataset.s <= t && t < +c.dataset.e));
  followTranscript();
}
/* transcript follows the video: keeps the line being spoken in view while it plays (timeupdate stops when paused, so
   the scrolling does too). Scrolling the transcript yourself pauses following until you press Follow, seek, or play. */
let follow = true, lastCue = null;
function followTranscript(force) {
  const wrap = $("transWrap");
  if (!$("pTrans").classList.contains("on")) { lastCue = null; return; }
  const t = v.currentTime; let cue = null;
  for (const c of wrap.querySelectorAll(".cue")) { if (+c.dataset.s <= t + 0.05) cue = c; else break; }
  if (!cue || (!force && (!follow || cue === lastCue))) return;
  lastCue = cue;
  const top = cue.getBoundingClientRect().top - wrap.getBoundingClientRect().top + wrap.scrollTop;
  wrap.scrollTo({ top: Math.max(0, top - wrap.clientHeight / 3), behavior: force ? "auto" : "smooth" });
}
function setFollow(on) { follow = on; $("followBar").hidden = on; if (on) { lastCue = null; followTranscript(true); } }
for (const ev of ["wheel", "touchmove"]) $("transWrap").addEventListener(ev, () => { if (!v.paused && follow) setFollow(false); }, { passive:true });
$("transWrap").addEventListener("mousedown", e => { if (e.target === $("transWrap") && !v.paused && follow) setFollow(false); });  // dragging the scrollbar
$("bFollow").onclick = () => setFollow(true);
v.addEventListener("seeked", () => { if (!follow) setFollow(true); else { lastCue = null; followTranscript(); } });
v.addEventListener("play", () => { if (!follow) setFollow(true); });

/* ---------------- composer ---------------- */
/* ---------------- codes: a tree of yes/no columns ---------------- */
const PAL = ["#d9480f", "#1971c2", "#2f9e44", "#9c36b5", "#e8a900", "#0c8599", "#c2255c", "#5f3dc4", "#495057", "#a61e4d"];
const MAX_DEPTH = 4;
const codes = () => S.columns.filter(c => c.type === "bool");
const fieldCols = () => S.columns.filter(c => c.type !== "bool");
const codeMap = (list) => Object.fromEntries((list || codes()).map(c => [c.id, c]));
function codeTree(list) {                       // [{col, depth, path}] in tree order; orphans become top-level
  const ids = new Set(list.map(c => c.id)), kids = {};
  list.forEach(c => { const p = c.parent && ids.has(c.parent) && c.parent !== c.id ? c.parent : ""; (kids[p] = kids[p] || []).push(c); });
  const out = [], seen = new Set();
  (function walk(pid, depth, path) {
    for (const c of kids[pid] || []) {
      if (seen.has(c.id)) continue; seen.add(c.id);
      const pth = path ? path + " > " + c.name : c.name; out.push({ col:c, depth, path:pth }); walk(c.id, depth + 1, pth);
    }
  })("", 0, "");
  return out;
}
function colorOf(c, byId) { let cur = c, n = 0; while (cur && n++ < 8) { if (cur.color) return cur.color; cur = byId[cur.parent]; } return "#7a8794"; }
function pathLabel(c, byId) { const names = []; let cur = c, n = 0; while (cur && n++ < 8) { names.unshift(cur.name); cur = byId[cur.parent]; } return names.join(" \u203a "); }
function newId() { const a = new Uint8Array(4); crypto.getRandomValues(a); return "c_" + [...a].map(x => x.toString(16).padStart(2, "0")).join(""); }
function nextColor(list) { return PAL[list.filter(c => !c.parent).length % PAL.length]; }

/* ---------------- composer ---------------- */
function resetPending() { S.pending = { t:null, vals:{}, editing:null, shots:[] }; $("note").value = ""; $("codeSearch").value = ""; ddHide(); fillComposer(); }
/* number fields can have a range (Codebook > Note fields / Video properties), like Intensity 1 to 5 */
const fmtN = x => String(+x);
function rangeText(c) {
  if (c.type !== "number") return "";
  const lo = c.min ?? null, hi = c.max ?? null;
  return lo != null && hi != null ? fmtN(lo) + "\u2013" + fmtN(hi) : lo != null ? "\u2265 " + fmtN(lo) : hi != null ? "\u2264 " + fmtN(hi) : "";
}
const rangeHint = c => rangeText(c) ? ` <span class="rng">(${esc(rangeText(c))})</span>` : "";
const rangeAttrs = c => (c.min != null ? `min="${c.min}" ` : "") + (c.max != null ? `max="${c.max}" ` : "") + (rangeText(c) ? `placeholder="${esc(rangeText(c))}"` : "");
function inRange(el) {                  // a typed number outside the range is flagged, not saved
  if (el.type !== "number" || el.value === "") { el.classList && el.classList.remove("bad"); return true; }
  const n = Number(el.value), lo = el.min === "" ? -Infinity : Number(el.min), hi = el.max === "" ? Infinity : Number(el.max);
  const ok = n >= lo && n <= hi; el.classList.toggle("bad", !ok);
  if (!ok) toast("Use a number " + (isFinite(lo) && isFinite(hi) ? "from " + lo + " to " + hi : isFinite(lo) ? "of at least " + lo : "of at most " + hi));
  return ok;
}
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const HK = IS_MAC ? "\u2325" : "Alt+", HK_NAME = IS_MAC ? "Option+" : "Alt+";   // what the code hotkeys are pressed with
function renderComposer() {
  const byId = codeMap();
  $("fields").innerHTML = fieldCols().map(c => {
    const tip = esc(c.definition || "");
    if (c.type === "number") return `<label class="fld" title="${tip}">${esc(c.name)}${rangeHint(c)}<input type="number" step="any" ${rangeAttrs(c)} data-c="${c.id}"></label>`;
    if (c.type === "choice") return `<label class="fld" title="${tip}">${esc(c.name)}<select data-c="${c.id}"><option value=""></option>${c.choices.map(x => `<option>${esc(x)}</option>`).join("")}</select></label>`;
    return `<label class="fld" title="${tip}">${esc(c.name)}<input type="text" data-c="${c.id}"></label>`;
  }).join("");
  fillComposer();
}
/* ---------------- screenshots ---------------- */
const shotUrl = f => "/shot?f=" + encodeURIComponent(f) + "&t=" + encodeURIComponent(TOKEN);
async function takeScreenshot() {
  if (!S.cur || !v.videoWidth) { toast("Open a video first"); return; }
  const c = document.createElement("canvas"); c.width = v.videoWidth; c.height = v.videoHeight;
  c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
  const t = v.currentTime, composing = S.pending.t != null || S.pending.editing != null || $("note").value.trim() !== "";
  try {
    const r = await api("/api/screenshot", { v:S.cur.key, t, data:c.toDataURL("image/jpeg", 0.9) });
    (S.cur.shots = S.cur.shots || []).push(r.shot);
    const scr = document.querySelector(".screen"); scr.classList.remove("flash"); void scr.offsetWidth; scr.classList.add("flash");
    if (composing) { S.pending.shots = [...(S.pending.shots || []), r.shot.file]; if (S.pending.t == null) S.pending.t = t; fillComposer(); toast("Screenshot at " + fmt(t) + " attached to your note"); }
    else toast("Screenshot saved at " + fmt(t) + " (in Video notes)");
    renderVideoTab();
  } catch (err) { toast(err.message); }
}
$("bShot").onclick = takeScreenshot;
$("shotsPending").addEventListener("click", e => { const b = e.target.closest("[data-unshot]"); if (!b) return; S.pending.shots = (S.pending.shots || []).filter(f => f !== b.dataset.unshot); fillComposer(); });
function renderApplied() {
  const byId = codeMap();
  $("applied").innerHTML = codes().filter(c => S.pending.vals[c.id] === true).map(c =>
    `<span class="chip" style="--cc:${colorOf(c, byId)}"><span class="cdot"></span>${esc(pathLabel(c, byId))}<button class="x" type="button" data-rm="${c.id}" title="Remove this code">&times;</button></span>`).join("");
}
function fillComposer() {
  const p = S.pending;
  $("ts").value = p.t == null ? "" : fmt(p.t);
  $("tsHint").hidden = p.t != null;
  document.querySelectorAll("#fields [data-c]").forEach(el => {
    const val = p.vals[el.dataset.c];
    if (el.type === "checkbox") el.checked = val === true; else el.value = val == null ? "" : val;
  });
  renderApplied();
  const sp = p.shots || [];
  $("shotsPending").hidden = !sp.length;
  $("shotsPending").innerHTML = sp.map(f => `<span class="shotchip"><img src="${shotUrl(f)}" alt="Screenshot attached to this note"><button type="button" class="x" data-unshot="${esc(f)}" title="Detach from this note (the screenshot stays saved)">&times;</button></span>`).join("")
    + (sp.length ? `<small>${sp.length} screenshot${sp.length === 1 ? "" : "s"} attached to this note</small>` : "");
  const ed = p.editing != null;
  $("editBadge").hidden = !ed; $("bDelete").hidden = !ed;
  if (ed) $("editBadge").textContent = "Editing the note at " + fmt(p.t);
  $("bSave").textContent = ed ? "Save changes" : "Save note";
  document.querySelectorAll("#notesWrap tr[data-id]").forEach(tr => tr.classList.toggle("on", tr.dataset.id === p.editing));
}
function startNote() {
  const p = S.pending;
  if (!S.cur) return;
  if (p.editing == null && ($("note").value.trim() === "" || p.t == null)) p.t = v.currentTime;
  v.pause(); fillComposer(); $("note").focus();
}
$("note").addEventListener("input", () => {
  if (S.pending.t == null && S.cur) { S.pending.t = v.currentTime; if (S.settings.pause_on_typing) v.pause(); fillComposer(); }
});
$("ts").addEventListener("change", () => {
  const t = parseTime($("ts").value);
  if (t == null) S.pending.t = null; else if (Number.isNaN(t)) toast("Type a time like 1:23.4 or 83.4"); else S.pending.t = t;
  fillComposer();
});
$("tsNow").onclick = () => { S.pending.t = v.currentTime; fillComposer(); };
$("tsBack").onclick = () => { S.pending.t = Math.max(0, (S.pending.t ?? v.currentTime) - 2); fillComposer(); };
function onCodeInput(e) {
  const id = e.target.dataset.c; if (!id) return;
  const el = e.target; if (!inRange(el)) return; const val = el.type === "checkbox" ? (el.checked ? true : null) : el.value === "" ? null : (el.type === "number" ? Number(el.value) : el.value);
  if (val == null) delete S.pending.vals[id]; else S.pending.vals[id] = val;
  renderApplied();
}
$("fields").addEventListener("input", onCodeInput);
$("applied").addEventListener("click", e => { const b = e.target.closest("[data-rm]"); if (!b) return; delete S.pending.vals[b.dataset.rm]; fillComposer(); $("note").focus(); });

/* ---- the code picker: type to search, or type a new name (Humor > Dark humor) to create it ---- */
let ddIdx = 0, ddItems = [];
const ddOpen = new Set();                 // codes whose sub-codes are expanded in the picker
const normQ = s => s.replace(/\s*>\s*/g, " > ").replace(/\s+/g, " ").trim();
function ddBuild() {
  const raw = $("codeSearch").value, q = normQ(raw), byId = codeMap(), tree = codeTree(codes());
  const words = q.toLowerCase().replace(/>/g, " ").split(/\s+/).filter(Boolean);
  const hasKids = new Set(tree.filter(t => t.col.parent).map(t => t.col.parent));
  const ancestors = c => { const a = []; let cur = byId[c.parent], n = 0; while (cur && n++ < 8) { a.push(cur.id); cur = byId[cur.parent]; } return a; };
  let rows;
  if (!words.length) {                    // browsing: a tree, expanded only where you opened it
    rows = tree.filter(t => ancestors(t.col).every(id => ddOpen.has(id))).map(t => ({ t, match:true }));
  } else {                                // searching: matches, plus their parents for context
    const hit = new Set(tree.filter(t => words.every(w => t.path.toLowerCase().includes(w))).map(t => t.col.id)), show = new Set(hit);
    hit.forEach(id => ancestors(byId[id]).forEach(a => show.add(a)));
    rows = tree.filter(t => show.has(t.col.id)).map(t => ({ t, match:hit.has(t.col.id) }));
  }
  ddItems = rows.map(({ t, match }) => ({ id:t.col.id, depth:t.depth, name:t.col.name, color:colorOf(t.col, byId), kids:hasKids.has(t.col.id),
    open: words.length ? true : ddOpen.has(t.col.id), applied:S.pending.vals[t.col.id] === true, match, def:t.col.definition || "", path:t.path, hotkey:t.col.hotkey }));
  if (q && !tree.some(t => t.path.toLowerCase() === q.toLowerCase())) ddItems.push({ create:true, text:q });
  ddIdx = Math.min(ddIdx, Math.max(ddItems.length - 1, 0));
  $("codeDD").innerHTML = ddItems.length ? ddItems.map((it, i) => it.create
    ? `<div class="opt${i === ddIdx ? " on" : ""}" data-i="${i}"><span class="tog"></span><span class="cdot" style="--cc:var(--mark)"></span><span>Create new code <b>${esc(it.text)}</b></span></div>`
    : `<div class="opt${i === ddIdx ? " on" : ""}${it.match ? "" : " ctx"}${it.applied ? " applied" : ""}" data-i="${i}" style="padding-left:${8 + it.depth * 18}px" title="${esc(it.path + (it.def ? " \u2014 " + it.def : ""))}">`
      + (it.kids ? `<button type="button" class="tog" data-tog="${i}" tabindex="-1" aria-label="${it.open ? "Collapse" : "Expand"} ${esc(it.name)}">${it.open ? "\u25be" : "\u25b8"}</button>` : `<span class="tog"></span>`)
      + `<span class="cdot" style="--cc:${it.color}"></span><span class="nm">${esc(it.name)}</span>${it.applied ? `<span class="ok">\u2713 applied</span>` : ""}`
      + (it.hotkey ? `<kbd class="hk" title="Keyboard shortcut: ${HK_NAME}${it.hotkey} adds or removes this code">${HK}${it.hotkey}</kbd>` : "") + `</div>`).join("")
    : `<div class="none">No codes yet. Type a name to create one.</div>`;
  $("codeDD").hidden = false;
  // open upward when the box sits low in its card, and never taller than the room available
  const r = $("codeSearch").getBoundingClientRect(), box = $("stage").getBoundingClientRect();
  const below = Math.min(box.bottom, innerHeight) - r.bottom - 8, above = r.top - Math.max(box.top, 0) - 8, up = below < 240 && above > below;
  $("codeDD").classList.toggle("up", up); $("codeDD").style.maxHeight = Math.max(140, Math.min(320, up ? above : below)) + "px";
  const on = $("codeDD").querySelector(".opt.on"); if (on) on.scrollIntoView({ block:"nearest" });
}
function ddToggle(i, open) {              // expand / collapse a code's sub-codes (browsing only)
  const it = ddItems[i]; if (!it || !it.kids || $("codeSearch").value.trim()) return;
  if (open === undefined ? !ddOpen.has(it.id) : open) ddOpen.add(it.id); else ddOpen.delete(it.id);
  ddBuild();
}
function ddHide() { $("codeDD").hidden = true; }
async function ddChoose(i) {
  const it = ddItems[i]; if (!it) return;
  let id = it.id;
  if (it.create) { try { id = await createCode(it.text); } catch (err) { toast(err.message); return; } }
  if (!S.cur) return;
  if (S.pending.t == null) S.pending.t = v.currentTime;
  if (it.applied) delete S.pending.vals[id]; else S.pending.vals[id] = true;          // clicking an applied code removes it
  const browsing = !$("codeSearch").value.trim();
  $("codeSearch").value = ""; if (!browsing) ddIdx = 0; fillComposer(); ddBuild();
}
async function createCode(text) {                 // "Humor > Dark humor" creates both levels as needed
  const parts = text.split(">").map(x => x.trim()).filter(Boolean); if (!parts.length) throw new Error("Type a name for the code");
  const cols = JSON.parse(JSON.stringify(S.columns)); let parent = "", leaf = "";
  for (const name of parts) {
    let f = cols.find(c => c.type === "bool" && (c.parent || "") === parent && c.name.toLowerCase() === name.toLowerCase());
    if (!f) { f = { id:newId(), name, type:"bool", choices:[], definition:"", parent, color: parent ? "" : nextColor(cols.filter(c => c.type === "bool")), hotkey:null }; cols.push(f); }
    parent = f.id; leaf = f.id;
  }
  const r = await schemaSave({ columns:cols }); S.columns = r.columns; renderComposer(); renderNotes();
  if (!S.columns.some(c => c.id === leaf)) throw new Error("Codes can be nested up to " + MAX_DEPTH + " levels");
  toast("Created " + parts.join(" \u203a ")); return leaf;
}
$("codeSearch").addEventListener("focus", () => {
  if (S.cur && S.pending.t == null) { S.pending.t = v.currentTime; if (S.settings.pause_on_typing) v.pause(); fillComposer(); }
  ddBuild();
});
$("codeSearch").addEventListener("input", () => { ddIdx = 0; ddBuild(); });
$("codeSearch").addEventListener("blur", () => setTimeout(ddHide, 120));
$("codeSearch").addEventListener("keydown", e => {
  if (e.key === "ArrowDown") { e.preventDefault(); ddIdx = Math.min(ddIdx + 1, ddItems.length - 1); ddBuild(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); ddIdx = Math.max(ddIdx - 1, 0); ddBuild(); }
  else if (e.key === "Enter") { e.preventDefault(); ddChoose(ddIdx); }
  else if (e.key === "Escape") { e.preventDefault(); ddHide(); $("codeSearch").value = ""; $("note").focus(); }
  else if ((e.key === "ArrowRight" || e.key === "ArrowLeft") && !$("codeSearch").value) {
    const it = ddItems[ddIdx]; if (!it || it.create) return; e.preventDefault();
    if (e.key === "ArrowRight") { if (it.kids && !it.open) ddToggle(ddIdx, true); else if (it.kids) { ddIdx++; ddBuild(); } }
    else if (it.kids && it.open) ddToggle(ddIdx, false);
    else { const par = codeMap()[codes().find(c => c.id === it.id).parent]; if (par) { ddIdx = Math.max(0, ddItems.findIndex(x => x.id === par.id)); ddBuild(); } }
  }
});
$("codeDD").addEventListener("mousedown", e => {
  e.preventDefault();                     // keep focus in the search box
  const t = e.target.closest("[data-tog]"); if (t) { ddIdx = +t.dataset.tog; ddToggle(ddIdx); return; }
  const o = e.target.closest(".opt"); if (o) ddChoose(+o.dataset.i);
});
async function saveNote() {
  const p = S.pending, text = $("note").value.trim();
  if (!S.cur) return toast("Choose a video first");
  if (!text && !Object.keys(p.vals).length && !(p.shots || []).length) return toast("Write a note or tick a code first");
  const t = p.t == null ? v.currentTime : p.t;
  const body = { v: S.cur.key, op: p.editing ? "update" : "add", note: { id: p.editing, t, text, vals: p.vals, shots: p.shots || [] } };
  try {
    const r = await api("/api/notes", body);
    S.cur.notes = r.notes; resetPending(); afterNotesChanged();
    toast(body.op === "add" ? "Saved at " + fmt(t) : "Changes saved");
    document.activeElement && document.activeElement.blur();
    if (body.op === "add" && S.settings.resume_after_save) v.play();
  } catch (e) { toast(e.message); }
}
function cancelNote() { resetPending(); document.activeElement && document.activeElement.blur(); }
async function deleteNote() {
  if (!S.pending.editing || !confirm("Delete this note?")) return;
  const r = await api("/api/notes", { v: S.cur.key, op: "delete", note: { id: S.pending.editing } });
  S.cur.notes = r.notes; resetPending(); afterNotesChanged(); toast("Note deleted");
}
$("bSave").onclick = saveNote; $("bCancel").onclick = cancelNote; $("bDelete").onclick = deleteNote;
function afterNotesChanged() {
  renderNotes(); renderMarks();
  const e = S.library.find(x => S.cur && x.key === S.cur.key); if (e) { e.notes = S.cur.notes.length; renderLibrary(); }
}

/* ---------------- notes table ---------------- */
function cellText(c, val) { return c.type === "bool" ? (val === true ? "&#10003;" : "") : esc(val == null ? "" : val); }
function renderNotes() {
  const notes = S.cur ? S.cur.notes : [];
  $("nCount").textContent = notes.length ? "(" + notes.length + ")" : "";
  if (!S.cur) { $("notesWrap").innerHTML = `<p class="empty">Choose a video from the list to start coding.</p>`; return; }
  if (!notes.length) { $("notesWrap").innerHTML = (S.cur.blind ? `<div class="blindnote">Blind coding: showing only your notes.</div>` : "") + `<p class="empty">No notes yet. Play the video, then press <kbd>N</kbd> when something happens.</p>`; return; }
  const byId = codeMap(), fl = fieldCols();
  const chips = n => `<div class="tags">${codes().filter(c => n.vals[c.id] === true).map(c => `<span class="tag" style="--cc:${colorOf(c, byId)}" title="${esc(pathLabel(c, byId))}">${esc(c.name)}</span>`).join("")}</div>`;
  const head = `<tr><th>Time</th><th>Note</th><th>Codes</th>${fl.map(c => `<th title="${esc(c.definition || c.name)}">${esc(c.name)}${rangeText(c) ? ` <small class="rng">${esc(rangeText(c))}</small>` : ""}</th>`).join("")}<th></th></tr>`;
  const multi = !S.cur.blind && new Set(notes.map(n => n.coder)).size > 1;          // several coders: tag each note with its coder
  const rows = notes.map(n => `<tr data-id="${n.id}"><td class="t"><button data-seek="${n.t}">${fmt(n.t)}</button></td><td class="n">${esc(n.text)}${(n.shots || []).length ? `<div class="nshots">${n.shots.map(f => `<a href="${shotUrl(f)}" target="_blank" rel="noopener" title="Open full size"><img src="${shotUrl(f)}" alt="Screenshot from this moment"></a>`).join("")}</div>` : ""}${multi ? `<br><span class="ncoder">${esc(n.coder || "?")}</span>` : ""}</td><td class="cc">${chips(n)}</td>${fl.map(c => `<td class="c${c.type === "number" ? " num" : ""}">${cellText(c, n.vals[c.id])}</td>`).join("")}<td><button data-edit="${n.id}">Edit</button></td></tr>`).join("");
  $("notesWrap").innerHTML = (S.cur.blind ? `<div class="blindnote">Blind coding: showing only your notes (${esc(S.settings.coder_name || "")}). Turn it off under Coding as &gt; Team.</div>` : "") + `<table><thead>${head}</thead><tbody>${rows}</tbody></table>`;
  fillComposer(); highlightNow();
}
$("notesWrap").addEventListener("click", e => {
  const s = e.target.closest("[data-seek]"); if (s) { v.currentTime = +s.dataset.seek; return; }
  const ed = e.target.closest("[data-edit]"); if (!ed) return;
  const n = S.cur.notes.find(x => x.id === ed.dataset.edit); if (!n) return;
  v.pause(); v.currentTime = n.t;
  S.pending = { t:n.t, vals:{ ...n.vals }, editing:n.id, shots:[...(n.shots || [])] }; $("note").value = n.text; fillComposer(); $("note").focus();
});

/* ---------------- transcript + video tab ---------------- */
function renderTranscript() {
  const cues = S.cur ? S.cur.captions : [];
  follow = true; lastCue = null; $("followBar").hidden = true; $("transWrap").scrollTop = 0;
  if (!cues.length) { $("transWrap").innerHTML = `<p class="empty">No captions were saved for this video. (TikTok only provides them for some videos.)</p>`; return; }
  $("transWrap").innerHTML = cues.map((c, i) => `<div class="cue" data-s="${c.start}" data-e="${c.end}"><button class="tm" data-seek="${c.start}">${fmt(c.start)}</button><span>${esc(c.text)}</span><button data-q="${i}" title="Put this line in your note and use its time">Quote</button></div>`).join("");
}
$("transWrap").addEventListener("click", e => {
  const s = e.target.closest("[data-seek]"); if (s) { v.currentTime = +s.dataset.seek; return; }
  const q = e.target.closest("[data-q]"); if (!q) return;
  const c = S.cur.captions[+q.dataset.q];
  if (S.pending.t == null) S.pending.t = c.start;
  const box = $("note"); box.value = (box.value ? box.value + " " : "") + "\u201C" + c.text + "\u201D";
  v.pause(); fillComposer(); box.focus();
});
function propControl(c) {
  const val = ((S.cur && S.cur.props) || {})[c.id], tip = esc(c.definition || "");
  if (c.type === "bool") return `<label class="chk" title="${tip}"><input type="checkbox" data-p="${c.id}" ${val === true ? "checked" : ""}><span>${esc(c.name)}</span></label>`;
  if (c.type === "number") return `<label class="fld" title="${tip}">${esc(c.name)}${rangeHint(c)}<input type="number" step="any" ${rangeAttrs(c)} data-p="${c.id}" value="${val == null ? "" : esc(val)}"></label>`;
  if (c.type === "choice") return `<label class="fld" title="${tip}">${esc(c.name)}<select data-p="${c.id}"><option value=""></option>${c.choices.map(x => `<option ${val === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>`;
  return `<label class="fld" title="${tip}">${esc(c.name)}<input type="text" data-p="${c.id}" value="${val == null ? "" : esc(val)}"></label>`;
}
function collectProps() {
  const vals = {};
  document.querySelectorAll("#propBox [data-p]").forEach(el => {
    if (!inRange(el)) return;
    const v = el.type === "checkbox" ? (el.checked ? true : null) : el.value === "" ? null : (el.type === "number" ? Number(el.value) : el.value);
    if (v != null) vals[el.dataset.p] = v;
  });
  return vals;
}
let propTimer;
async function savePropsFor(d, key, vals) {
  try {
    const r = await api("/api/video-props", { v:key, vals });
    d.props = r.props;
    const e = S.library.find(x => x.key === key); if (e) e.props = r.props;
    renderLibrary(); toast("Properties saved");
  } catch (err) { toast(err.message); }
}
$("videoTab").addEventListener("click", async e => {
  const sk = e.target.closest("[data-seekshot]"); if (sk) { v.currentTime = +sk.dataset.seekshot; return; }
  const del = e.target.closest("[data-delshot]"); if (!del || !S.cur) return;
  if (!confirm("Delete this screenshot? It's removed from any note it's attached to.")) return;
  const r = await api("/api/screenshot-delete", { v:S.cur.key, file:del.dataset.delshot });
  S.cur.shots = r.shots; S.cur.notes = r.notes; S.pending.shots = (S.pending.shots || []).filter(f => f !== del.dataset.delshot);
  renderVideoTab(); renderNotes(); fillComposer(); toast("Screenshot deleted");
});
function renderVideoTab() {
  const d = S.cur; if (!d) { $("videoTab").innerHTML = ""; $("vnotesTab").innerHTML = ""; return; }
  const m = d.meta, sel = new Set(S.settings.metadata_fields || []);
  const rows = (S.info.catalog || []).filter(c => sel.has(c.key)).map(c => {
    const val = m[c.key], empty = val === "" || val == null;
    let cell;
    if (empty) cell = `<span style="color:var(--muted)">not available</span>`;
    else if (c.key === "url" && /^https?:\/\//.test(val)) cell = `<a href="${esc(val)}" target="_blank" rel="noopener noreferrer">${esc(val)}</a>`;
    else cell = esc(String(val) + (c.key === "posted_at" || c.key === "scraped_at" ? " UTC" : ""));
    return `<dt>${esc(c.label)}</dt><dd>${cell}</dd>`;
  }).join("");
  $("videoTab").innerHTML = `${rows ? `<dl>${rows}</dl>` : `<p class="empty" style="padding:0">No metadata chosen.</p>`}
  <div><button id="vtMeta" class="ghost" type="button">Choose which metadata to show and export...</button></div>
  <dl><dt>File</dt><dd><code>${esc(d.key)}</code></dd></dl>`;
  $("vnotesTab").innerHTML = `<label class="fld2"><span>Your overall memo for this video</span><small>Only yours: each coder keeps their own. It goes in videos.csv.</small><textarea id="memo" rows="6" placeholder="Anything about the video as a whole.">${esc(d.memo)}</textarea></label>
  <div class="fld2"><span>Video properties</span><small>Describe the video as a whole. These save automatically and go in videos.csv.</small></div>
  <div class="codes" id="propBox">${S.properties.map(propControl).join("") || `<span style="color:var(--muted)">No properties yet.</span>`}</div>
  <div><button id="vtProps" class="ghost" type="button">Add or edit properties...</button></div>
  <div class="fld2"><span>Screenshots${(d.shots || []).length ? " (" + d.shots.length + ")" : ""}</span><small>Frames you saved with <kbd>S</kbd>. Click one to jump to it. They're kept in coding_data/screenshots and included in the zip download.</small></div>
  <div class="gallery">${(d.shots || []).slice().sort((a, b) => a.t - b.t).map(x => `<figure><img src="${shotUrl(x.file)}" alt="Screenshot at ${fmt(x.t)}" data-seekshot="${x.t}"><figcaption><button type="button" class="ghost" data-seekshot="${x.t}">${fmt(x.t)}</button><button type="button" class="ghost" data-delshot="${esc(x.file)}" title="Delete this screenshot">&times;</button></figcaption></figure>`).join("") || `<span style="color:var(--muted)">None yet. Press S while watching to save the frame.</span>`}</div>
  <label><input type="checkbox" id="done" ${d.done ? "checked" : ""}> I'm finished coding this video</label>`;
  $("vtMeta").onclick = () => openMetaDialog(false);
  $("vtProps").onclick = () => openCodebook("properties");
  $("propBox").addEventListener("input", () => {
    const vals = collectProps(), key = d.key;                // captured now, so switching videos can't mix them up
    clearTimeout(propTimer); propTimer = setTimeout(() => savePropsFor(d, key, vals), 350);
  });
  $("memo").addEventListener("change", async () => { d.memo = $("memo").value; await api("/api/video-meta", { v:d.key, memo:d.memo }); toast("Memo saved"); });
  $("done").addEventListener("change", async () => { d.done = $("done").checked; await api("/api/video-meta", { v:d.key, done:d.done }); const e = S.library.find(x => x.key === d.key); if (e) e.done = d.done; renderLibrary(); });
}
document.querySelectorAll("#right .tab").forEach(b => b.addEventListener("click", () => {
  document.querySelectorAll("#right .tab").forEach(x => x.classList.toggle("on", x === b));
  document.querySelectorAll(".pane").forEach(p => p.classList.toggle("on", p.id === b.dataset.p));
  if (b.dataset.p === "pTrans") { lastCue = null; followTranscript(true); }
}));

/* ---------------- keyboard ---------------- */
document.addEventListener("keydown", e => {
  if (document.querySelector("dialog[open]") || document.body.classList.contains("collecting") || document.body.classList.contains("analyzing")) return;
  const tag = (e.target.tagName || "").toLowerCase(), typing = tag === "textarea" || (tag === "input" && e.target.type !== "checkbox") || tag === "select";
  if (e.altKey && /^Digit[1-9]$/.test(e.code)) {
    const c = S.columns.find(x => x.type === "bool" && x.hotkey === +e.code.slice(5));
    if (c) { e.preventDefault(); if (S.pending.t == null && S.cur) S.pending.t = v.currentTime; if (S.pending.vals[c.id]) delete S.pending.vals[c.id]; else S.pending.vals[c.id] = true; v.pause(); fillComposer(); }
    return;
  }
  if (e.altKey && e.code === "KeyC") { e.preventDefault(); $("codeSearch").focus(); return; }
  if (e.altKey && e.code === "KeyS") { e.preventDefault(); takeScreenshot(); return; }          // works while typing a note
  if (e.target === $("note")) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); saveNote(); }
    else if (e.key === "Escape") { e.preventDefault(); cancelNote(); }
    return;
  }
  if (typing || e.metaKey || e.ctrlKey) return;
  if (e.key === "n" || e.key === "N") { e.preventDefault(); startNote(); }
  else if (e.key === "s" || e.key === "S") { e.preventDefault(); takeScreenshot(); }
  else if (e.key === " ") { e.preventDefault(); togglePlay(); }
  else if (e.key === "ArrowLeft") { e.preventDefault(); seekBy(-S.settings.seek_step); }
  else if (e.key === "ArrowRight") { e.preventDefault(); seekBy(S.settings.seek_step); }
});

/* ---------------- export, settings, codebook ---------------- */
async function download(path, name) {
  const r = await fetch(path, { headers:H }); const b = await r.blob();
  const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = name; a.click(); URL.revokeObjectURL(a.href);
}
const menuItem = (id, path, name) => $(id).onclick = () => { $("dlMenu").open = false; download(path, name); };
menuItem("dlVideos", "/api/export-videos", "videos.csv");
menuItem("dlNotes", "/api/export", "coded_notes.csv");
menuItem("dlBook", "/api/export-codebook", "codebook.csv");
menuItem("dlBookLog", "/api/export-codebook-log", "codebook_changes.csv");
menuItem("dlAll", "/api/export-all", "coding_desk_export.zip");
document.addEventListener("click", e => { if (!$("dlMenu").contains(e.target)) $("dlMenu").open = false; });
function renderFoot() { $("foot").innerHTML = `Autosaved to <code>${esc(S.info.data_dir)}</code> &middot; files: <code>videos.csv</code>, <code>coded_notes.csv</code>, <code>codebook.csv</code>`; $("coder").textContent = (S.settings.coder_name || "(add your name)") + (S.settings.blind_coding ? " (blind)" : ""); }
$("btnWho").onclick = () => openTeam();
$("tHowBtn").onclick = () => { const h = $("tHow"); h.hidden = !h.hidden; $("tHowBtn").setAttribute("aria-expanded", String(!h.hidden)); };
$("btnQuit").onclick = async () => {
  if (!confirm("Quit Coding Desk? Your work is already saved. Open it again from Coding Desk.app (or coding.command).")) return;
  try { await api("/api/quit", {}); } catch (err) {}
  document.body.innerHTML = `<div style="display:grid;place-items:center;height:100vh;font:18px/1.5 var(--sans);color:var(--ink);background:var(--bg);text-align:center;padding:24px"><div><h1 style="font-size:28px;margin:0 0 8px">Coding Desk has stopped</h1><p style="margin:0;color:var(--muted)">Your work is saved. You can close this tab.</p></div></div>`;
};
/* ---------------- team coding ---------------- */
async function openTeam() {
  $("tName").value = S.settings.coder_name || ""; $("tBlind").checked = !!S.settings.blind_coding; $("tResult").hidden = true;
  await renderTeam(); if (!$("dlgTeam").open) $("dlgTeam").showModal();
  if (!S.settings.coder_name) setTimeout(() => $("tName").focus(), 50);
}
function fillCoderList(coders) { $("coderList").innerHTML = coders.map(c => `<option value="${esc(c.coder)}">`).join(""); }
async function renderTeam() {
  const t = await api("/api/team"); fillCoderList(t.coders);
  $("tCoders").innerHTML = t.coders.length ? `<table class="tcoders"><thead><tr><th>Coder</th><th>Notes</th><th>Videos</th><th>Finished</th></tr></thead><tbody>${t.coders.map(c =>
    `<tr class="${c.coder === t.me ? "me" : ""}"><td>${esc(c.coder)}${c.coder === t.me ? " (you)" : ""}</td><td class="n">${c.notes}</td><td class="n">${c.videos}</td><td class="n">${c.finished}</td></tr>`).join("")}</tbody></table>`
    : `<p class="empty" style="padding:4px 0">No one has coded in this project yet.</p>`;
}
async function refreshAfterTeamChange() {
  const st = await api("/api/state"); S.settings = st.settings; S.columns = st.columns; S.properties = st.properties; S.schemaVersion = st.schema_version;
  renderFoot(); renderComposer(); await refreshLibrary(); if (S.cur) await openVideo(S.cur.key);
}
$("tNameSave").onclick = async () => {
  const name = $("tName").value.trim(); if (!name) { toast("Type your name first"); return; }
  await api("/api/settings", { coder_name:name }); await refreshAfterTeamChange(); await renderTeam(); toast("You're coding as " + name);
};
$("tBlind").onchange = async e => {
  await api("/api/settings", { blind_coding:e.target.checked }); await refreshAfterTeamChange();
  toast(e.target.checked ? "Blind coding on: you see only your own notes" : "Blind coding off: everyone's notes are shown");
};
$("tExport").onclick = () => {
  const who = (S.settings.coder_name || "coder").replace(/[^A-Za-z0-9]+/g, "_"), day = new Date().toISOString().slice(0, 10);
  download("/api/coder-file", `coding_${who}_${day}.json`).then(() => toast("Saved your coding file. Send it to whoever merges the team's work."));
};
$("tImport").onclick = () => { $("tFile").value = ""; $("tFile").click(); };
$("tFile").onchange = async e => {
  const f = e.target.files[0]; if (!f) return;
  const show = (html, bad) => { $("tResult").hidden = false; $("tResult").className = "tresult" + (bad ? " bad" : ""); $("tResult").innerHTML = html; };
  let file; try { file = JSON.parse(await f.text()); } catch (err) { show("That file isn't readable (it should be a .json coder file from Export my coding).", true); return; }
  let r;
  try { r = await api("/api/import-coder", { file }); }
  catch (err) {
    if (/name you're coding as/.test(err.message) && confirm(err.message + "\n\nImport it anyway? This replaces your own notes with the ones in the file.")) {
      try { r = await api("/api/import-coder", { file, force:true }); } catch (err2) { show(esc(err2.message), true); return; }
    } else { show(esc(err.message), true); return; }
  }
  show(`Merged <b>${esc(r.coder)}</b>'s coding: ${r.notes} note${r.notes === 1 ? "" : "s"} in ${r.videos} video${r.videos === 1 ? "" : "s"}`
    + (r.replaced ? `, replacing ${r.replaced} older note${r.replaced === 1 ? "" : "s"} of theirs` : "") + "."
    + (r.codes_added ? `<br>${r.codes_added} code${r.codes_added === 1 ? "" : "s"} from their codebook ${r.codes_added === 1 ? "wasn't" : "weren't"} in yours and ${r.codes_added === 1 ? "was" : "were"} added (see Codebook &gt; History).` : "")
    + (r.missing ? `<br>${r.missing} video${r.missing === 1 ? " isn't" : "s aren't"} in this project's library, so ${r.missing === 1 ? "its" : "their"} coding was skipped (e.g. <code>${esc(r.missing_examples[0])}</code>).` : ""));
  await refreshAfterTeamChange(); await renderTeam();
};
$("tClose").onclick = () => $("dlgTeam").close();
$("btnSettings").onclick = () => {
  const s = S.settings;
  api("/api/team").then(t => fillCoderList(t.coders)).catch(() => {});
  $("sCoder").value = s.coder_name; $("sSeek").value = s.seek_step; $("sLib").value = s.library_path;
  $("sLibNow").textContent = "Using: " + S.info.library_path + (S.info.library_exists ? "" : "  (folder not found)");
  $("sLibPick").onclick = async () => {
    const b = $("sLibPick"); b.disabled = true; b.textContent = "Choosing\u2026";
    try { const r = await api("/api/pick-folder", { prompt:"Choose the folder of videos to code", start:$("sLib").value || S.info.library_path });
          if (r.path) $("sLib").value = r.path; }
    catch (err) { toast(err.message); }
    finally { b.disabled = false; b.innerHTML = "Choose&hellip;"; }
  };
  $("sLibReset").onclick = () => { $("sLib").value = ""; };
  $("sBool").value = s.empty_bool; $("sNum").value = s.empty_number; $("sText").value = s.empty_text;
  $("sPause").checked = s.pause_on_typing; $("sResume").checked = s.resume_after_save; $("sRepeat").checked = !!s.repeat_video_info; $("sRollup").checked = s.rollup_codes !== false; $("sCols").value = s.column_names || "full";
  $("sMetaNow").textContent = (s.metadata_fields || []).length + " fields chosen";
  $("dlgSettings").showModal();
};
$("sCancel").onclick = () => $("dlgSettings").close();
$("sSave").onclick = async () => {
  const before = S.info.library_path;
  const r = await api("/api/settings", { coder_name:$("sCoder").value, seek_step:$("sSeek").value, library_path:$("sLib").value,
    empty_bool:$("sBool").value, empty_number:$("sNum").value, empty_text:$("sText").value,
    pause_on_typing:$("sPause").checked, resume_after_save:$("sResume").checked, repeat_video_info:$("sRepeat").checked, rollup_codes:$("sRollup").checked, column_names:$("sCols").value });
  S.settings = r.settings; S.info.library_path = r.library_path; S.info.library_exists = r.library_exists; if (r.collect) { S.info.collect = r.collect; renderCollectNotes(); }
  $("dlgSettings").close(); renderFoot(); toast("Settings saved");
  if (r.library_path !== before) { S.cur = null; v.removeAttribute("src"); v.load(); renderNotes(); await refreshLibrary(); }
};
let draft = { codes:[], fields:[], properties:[] }, kTab = "codes";
/* saving the codebook carries the version this tab last saw, so an old tab can't overwrite newer changes */
async function schemaSave(body, path = "/api/schema") {
  try {
    const r = await api(path, { ...body, version:S.schemaVersion }); S.schemaVersion = r.version; return r;
  } catch (err) {
    if (/changed in another tab/.test(err.message)) {
      if (confirm(err.message + "\n\nReload to get the latest codebook? (Edits you haven't saved in this window will be lost.)")) location.reload();
      throw new Error("Not saved: the codebook changed elsewhere.");
    }
    throw err;
  }
}
const CB = { usage:{}, archive:[], log:[], total:0 };          // from /api/codebook-info when the Codebook opens
const usedIn = id => CB.usage[id] || { notes:0, videos:0 };
const plural = (n, w) => n + " " + w + (n === 1 ? "" : "s");
const FIELD_TYPES = [["text","Text"],["number","Number"],["choice","Pick one"]];
const PROP_TYPES = [["bool","Yes / no"],["text","Text"],["number","Number"],["choice","Pick one"]];
const KHELP = {
  codes: "Codes tag a moment with a theme, like Humor. Nest them to build levels (Humor > Dark humor). Give your most-used codes a hotkey. Coding a sub-code also counts toward its parent in your spreadsheets (you can turn that off in Settings).",
  fields: "Note fields hold a typed answer for a moment: some text, a number, or a pick-one choice (like Speaker).",
  properties: "Video properties describe the video as a whole, like whether it uses music or what its overall tone is. You fill them in once per video, in the \"Video notes\" tab.",
  history: "Every change to the codebook, with who and when (also saved as codebook_changes.csv). Removed items keep their coding: restore one and everything coded with it comes back."
};
const normDraft = () => { draft.codes = codeTree(draft.codes).map(t => t.col); draft.codes.forEach(c => { if (!draft.codes.some(p => p.id === c.parent)) c.parent = ""; }); };
const depthOf = (c, byId) => { let d = 1, cur = c, n = 0; while (cur && cur.parent && byId[cur.parent] && n++ < 10) { d++; cur = byId[cur.parent]; } return d; };
const heightOf = (c, list) => 1 + Math.max(0, ...list.filter(x => x.parent === c.id).map(x => heightOf(x, list)));
function renderCols() {
  ["Cols","Fields","Props","Hist"].forEach(k => $("kTab" + k).classList.toggle("on", ({Cols:"codes",Fields:"fields",Props:"properties",Hist:"history"})[k] === kTab));
  $("kHelp").textContent = KHELP[kTab];
  $("colAdd").hidden = kTab === "history";
  if (kTab === "history") { renderHistory(); return; }
  $("colAdd").textContent = ({codes:"Add a top-level code", fields:"Add a field", properties:"Add a property"})[kTab];
  if (kTab === "codes") { normDraft(); renderCodeRows(); return; }
  const list = draft[kTab], types = kTab === "fields" ? FIELD_TYPES : PROP_TYPES, nm = kTab === "fields" ? "Field name" : "Property name";
  $("colList").innerHTML = list.map((c, i) => `<div class="colrow" data-i="${i}">
    <input type="text" data-f="name" value="${esc(c.name)}" placeholder="${nm}">
    <select data-f="type">${types.map(t => `<option value="${t[0]}" ${c.type === t[0] ? "selected" : ""}>${t[1]}</option>`).join("")}</select>
    ${c.type === "number" ? `<div class="range" title="Leave a box empty for no limit">From <input type="number" step="any" data-f="min" value="${c.min ?? ""}" placeholder="any"> to <input type="number" step="any" data-f="max" value="${c.max ?? ""}" placeholder="any"></div>`
      : `<input type="text" data-f="choices" value="${esc((c.choices || []).join(", "))}" placeholder="Choices, separated by commas" ${c.type === "choice" ? "" : "disabled"}>`}
    <div class="btns"><button data-m="up" title="Move up">&uarr;</button><button data-m="down" title="Move down">&darr;</button><button data-m="del" title="Remove">&times;</button></div>
    <input class="def" type="text" data-f="definition" value="${esc(c.definition || "")}" placeholder="Definition: what counts as this? (shown as a tooltip while coding)">
  </div>`).join("") || `<p class="empty">Nothing here yet.</p>`;
}
const kOpen = new Set();                                   /* parent codes expanded in the Annotations list */
function renderCodeRows() {
  const byId = codeMap(draft.codes), tree = codeTree(draft.codes);
  const shown = c => { let p = byId[c.parent], n = 0; while (p && n++ < 10) { if (!kOpen.has(p.id)) return false; p = byId[p.parent]; } return true; };
  const kidsOf = c => draft.codes.filter(x => x.parent === c.id).length;
  const vis = tree.filter(t => shown(t.col)), lastKid = {};      // the last visible row under each open parent gets an "add a sub-code" link after it
  vis.forEach((t, i) => { let p = byId[t.col.parent], n = 0; while (p && n++ < 10) { lastKid[p.id] = i; p = byId[p.parent]; } });
  const addRow = (i, t) => Object.entries(lastKid).filter(([, j]) => j === i).map(([pid]) => byId[pid]).sort((a, b) => depthOf(b, byId) - depthOf(a, byId))
    .map(p => depthOf(p, byId) < MAX_DEPTH ? `<button type="button" class="addsub" data-addsub="${p.id}" style="margin-left:${depthOf(p, byId) * 22}px">+ Add a sub-code to ${esc(p.name)}</button>` : "").join("");
  $("colList").innerHTML = vis.map((t, i) => { const c = t.col, k = kidsOf(c), open = kOpen.has(c.id); return `<div class="colrow code${t.depth ? " child" : ""}" data-id="${c.id}" style="margin-left:${t.depth * 22}px">
    <button type="button" class="tog${k ? "" : " none"}" data-tog="${c.id}" aria-expanded="${open}" title="${open ? "Hide" : "Show"} its ${plural(k, "sub-code")}">${open ? "&#9662;" : "&#9656;"}</button>
    <input type="color" data-f="color" value="${colorOf(c, byId)}" title="${t.depth ? "Color (inherits from its parent until you change it)" : "Color"}">
    <input type="text" data-f="name" value="${esc(c.name)}" placeholder="Code name">
    <span>${k && !open ? `<span class="kids">${plural(k, "sub-code")}</span> ` : ""}<select class="hk${c.hotkey ? " set" : ""}" data-f="hotkey" title="Keyboard shortcut (${HK_NAME}1–9) that adds this code"><option value="">no key</option>${[1,2,3,4,5,6,7,8,9].map(n => `<option value="${n}" ${c.hotkey === n ? "selected" : ""}>${HK}${n}</option>`).join("")}</select></span>
    <div class="btns">${(() => { const sib = draft.codes.filter(x => (x.parent || "") === (c.parent || "")), k = sib.indexOf(c), above = sib[k - 1], par = byId[c.parent];
      return `<button data-m="up" title="Move this code up" ${k > 0 ? "" : "disabled"}>&uarr; Up</button><button data-m="down" title="Move this code down" ${k < sib.length - 1 ? "" : "disabled"}>&darr; Down</button>`
        + `<button data-m="out" title="${par ? "Take it out of " + esc(par.name) + " (one level up)" : "Already a top-level code"}" ${par ? "" : "disabled"}>&larr; Un-nest</button>`
        + `<button data-m="in" title="${above ? "Put it inside " + esc(above.name) + " (the code above)" : "No code above to nest it in"}" ${above ? "" : "disabled"}>Nest &rarr;</button>`; })()}<button data-m="sub" class="subbtn" title="Add a sub-code under this code">+ Sub-code</button><button data-m="del" title="Remove this code">&times;</button></div>
    <input class="def" type="text" data-f="definition" value="${esc(c.definition || "")}" placeholder="Definition: what counts as this code? (shown as a tooltip while coding)">
  </div>` + addRow(i, t); }).join("") || `<p class="empty">No codes yet. Add one, then nest others under it to make levels.</p>`;
}
async function openCodebook(tab) {
  draft = { codes: JSON.parse(JSON.stringify(codes())), fields: JSON.parse(JSON.stringify(fieldCols())), properties: JSON.parse(JSON.stringify(S.properties)) };
  try { const i = await api("/api/codebook-info"); Object.assign(CB, { usage:i.usage, archive:i.archive, log:i.log, total:i.log_total }); S.schemaVersion = i.version; } catch (err) {}
  kTab = tab || "codes"; renderCols(); if (!$("dlgCols").open) $("dlgCols").showModal();
}
function renderHistory() {
  const kindName = { code:"Code", "note field":"Note field", property:"Video property" };
  const arch = CB.archive.slice().reverse();
  $("colList").innerHTML = `<h3 class="hh">Removed (${arch.length})</h3>` + (arch.length ? arch.map(a => `<div class="histrow">
      <div><b>${esc(a.path || a.item.name)}</b><small>${esc(kindName[a.kind] || a.kind)} &middot; removed ${esc((a.removed_at || "").slice(0, 16))}${a.removed_by ? " by " + esc(a.removed_by) : ""} &middot; ${plural(a.used_in || 0, a.kind === "property" ? "video" : "note")} at the time</small>${a.item.definition ? `<small class="def">${esc(a.item.definition)}</small>` : ""}</div>
      <button type="button" data-restore="${esc(a.item.id)}">Restore</button></div>`).join("") : `<p class="empty">Nothing removed. Removed codes, fields and properties land here, with their definitions, and can be restored.</p>`)
    + `<h3 class="hh">Changes${CB.total > CB.log.length ? ` (latest ${CB.log.length} of ${CB.total})` : ` (${CB.log.length})`}</h3>`
    + (CB.log.length ? `<table class="histlog"><thead><tr><th>When</th><th>Who</th><th>Change</th><th>Item</th><th>Details</th></tr></thead><tbody>${CB.log.slice().reverse().map(e => `<tr><td>${esc((e.at || "").slice(0, 16))}</td><td>${esc(e.by || "")}</td><td>${esc(e.action)}</td><td>${esc(e.item)}<small>${esc(kindName[e.kind] || e.kind)}</small></td><td>${e.from || e.to ? `${esc(e.from || "(blank)")} &rarr; ${esc(e.to || "(blank)")}` : e.action === "removed" ? plural(e.used_in || 0, e.kind === "property" ? "video" : "note") + " used it" : ""}</td></tr>`).join("")}</tbody></table>`
      : `<p class="empty">No changes recorded yet. From now on, every change to the codebook is listed here and saved to codebook_changes.csv.</p>`);
}
$("btnCodebook").onclick = () => { $("dlgSettings").close(); openCodebook("codes"); };
$("kTabCols").onclick = () => { kTab = "codes"; renderCols(); };
$("kTabFields").onclick = () => { kTab = "fields"; renderCols(); };
$("kTabProps").onclick = () => { kTab = "properties"; renderCols(); };
$("kTabHist").onclick = () => { kTab = "history"; renderCols(); };
$("colAdd").onclick = () => {
  if (kTab === "codes") { draft.codes.push({ id:newId(), name:"New code", type:"bool", choices:[], definition:"", parent:"", color:nextColor(draft.codes), hotkey:null }); }
  else draft[kTab].push({ id:"", name:"New " + (kTab === "fields" ? "field" : "property"), type: kTab === "fields" ? "text" : "bool", choices:[], definition:"" });
  renderCols(); $("colList").lastElementChild && $("colList").lastElementChild.scrollIntoView({ block:"nearest" });
};
$("colList").addEventListener("input", e => {
  const f = e.target.dataset.f; if (!f) return;
  if (kTab === "codes") {
    const c = draft.codes.find(x => x.id === e.target.closest(".colrow").dataset.id); if (!c) return;
    if (f === "name") c.name = e.target.value; else if (f === "definition") c.definition = e.target.value;
    return;
  }
  const row = e.target.closest(".colrow"), c = draft[kTab][+row.dataset.i];
  if (f === "choices") c.choices = e.target.value.split(",").map(x => x.trim()).filter(Boolean);
  else if (f === "min" || f === "max") c[f] = e.target.value === "" ? null : Number(e.target.value);
  else if (f === "type") {
    const u = usedIn(c.id), n = kTab === "fields" ? u.notes : u.videos;
    if (n && !confirm("\u201c" + c.name + "\u201d already has answers for " + plural(n, kTab === "fields" ? "note" : "video") + ". Answers that don't fit the new type (e.g. text in a number field) will stop showing.\n\nChange the type anyway? (It's recorded in the History tab.)")) { e.target.value = c.type; return; }
    c.type = e.target.value;
  }
  else c[f] = e.target.value;
  if (f === "type") renderCols();
});
$("colList").addEventListener("change", e => {          // color and hotkey: applied when you finish choosing
  if (kTab !== "codes") return;
  const f = e.target.dataset.f, c = draft.codes.find(x => x.id === (e.target.closest(".colrow") || {dataset:{}}).dataset.id); if (!c) return;
  if (f === "color") { c.color = e.target.value; renderCols(); }
  else if (f === "hotkey") { const n = e.target.value ? +e.target.value : null; if (n) draft.codes.forEach(x => { if (x.hotkey === n) x.hotkey = null; }); c.hotkey = n; renderCols(); }
});
$("colList").addEventListener("click", async e => {
  const rb = e.target.closest("[data-restore]");
  if (rb) {
    const dirty = JSON.stringify([...draft.codes, ...draft.fields]) !== JSON.stringify([...codes(), ...fieldCols()]) || JSON.stringify(draft.properties) !== JSON.stringify(S.properties);
    if (dirty && !confirm("Restoring saves right away and reloads the codebook, so unsaved edits in this window will be lost. Continue?")) return;
    try { const r = await schemaSave({ id:rb.dataset.restore }, "/api/codebook-restore"); S.columns = r.columns; S.properties = r.properties;
      renderComposer(); renderNotes(); renderMarks(); renderVideoTab(); fillPropFilter(); await openCodebook("history"); toast("Restored. Everything coded with it is back."); }
    catch (err) { toast(err.message); }
    return;
  }
  const as = e.target.closest("[data-addsub]");
  if (as) { const row = [...$("colList").querySelectorAll(".colrow")].find(r => r.dataset.id === as.dataset.addsub); if (row) row.querySelector('[data-m="sub"]').click(); return; }
  const tg = e.target.closest("[data-tog]");
  if (tg) { const id = tg.dataset.tog; kOpen.has(id) ? kOpen.delete(id) : kOpen.add(id); renderCols(); return; }
  const b = e.target.closest("[data-m]"); if (!b) return;
  if (kTab !== "codes") {
    const i = +b.closest(".colrow").dataset.i, list = draft[kTab];
    if (b.dataset.m === "del") {
      const c = list[i], u = usedIn(c.id), n = kTab === "fields" ? u.notes : u.videos, what = kTab === "fields" ? "note" : "video";
      if (confirm("Remove \u201c" + c.name + "\u201d?\n\n" + (n ? "It has answers for " + plural(n, what) + ". They're kept, but stop appearing in your charts and spreadsheets.\n\n" : "Nothing has been recorded for it yet.\n\n") + "You can restore it later from the History tab.")) list.splice(i, 1);
    }
    else { const j = b.dataset.m === "up" ? i - 1 : i + 1; if (j >= 0 && j < list.length) [list[i], list[j]] = [list[j], list[i]]; }
    renderCols(); return;
  }
  const L = draft.codes, id = b.closest(".colrow").dataset.id, me = L.find(c => c.id === id), byId = codeMap(L), m = b.dataset.m;
  const sibs = L.filter(c => (c.parent || "") === (me.parent || ""));
  const k = sibs.indexOf(me);
  if (m === "up" && k > 0) { const o = sibs[k - 1], a = L.indexOf(me), z = L.indexOf(o); [L[a], L[z]] = [L[z], L[a]]; }
  else if (m === "down" && k < sibs.length - 1) { const o = sibs[k + 1], a = L.indexOf(me), z = L.indexOf(o); [L[a], L[z]] = [L[z], L[a]]; }
  else if (m === "in" && k > 0) {
    const np = sibs[k - 1];
    if (depthOf(np, byId) + heightOf(me, L) > MAX_DEPTH) { toast("Codes can be nested up to " + MAX_DEPTH + " levels"); return; }
    me.parent = np.id; me.color = ""; kOpen.add(np.id); L.splice(L.indexOf(me), 1); L.push(me);
  }
  else if (m === "out" && me.parent) { const p = byId[me.parent]; L.splice(L.indexOf(me), 1); me.parent = p.parent || ""; if (!me.parent && !me.color) me.color = nextColor(L.filter(c => !c.parent)); L.splice(L.indexOf(p) + 1, 0, me); }
  else if (m === "sub") {
    if (depthOf(me, byId) + 1 > MAX_DEPTH) { toast("Codes can be nested up to " + MAX_DEPTH + " levels"); return; }
    kOpen.add(me.id); L.push({ id:newId(), name:"New sub-code", type:"bool", choices:[], definition:"", parent:me.id, color:"", hotkey:null });
  }
  else if (m === "del") {
    const kids = L.filter(c => c.parent === me.id), u = usedIn(me.id);
    const msg = "Remove \u201c" + me.name + "\u201d?\n\n" + (u.notes ? "It's used in " + plural(u.notes, "note") + " across " + plural(u.videos, "video") + ". Those notes keep it, but it stops appearing in your charts and spreadsheets.\n\n" : "It hasn't been used yet.\n\n")
      + (kids.length ? "Its " + plural(kids.length, "sub-code") + " move up a level.\n\n" : "") + "You can restore it later from the History tab.";
    if (confirm(msg)) { kids.forEach(c => c.parent = me.parent || ""); L.splice(L.indexOf(me), 1); }
  }
  renderCols();
  if (m === "sub") { const rows = $("colList").querySelectorAll(".colrow"); const last = [...rows].find(r => r.dataset.id === L[L.length - 1].id); if (last) { last.scrollIntoView({ block:"nearest" }); last.querySelector('[data-f="name"]').select(); } }
});
$("colCancel").onclick = () => $("dlgCols").close();
$("colSave").onclick = async () => {
  normDraft();
  let r; try { r = await schemaSave({ columns:[...draft.codes, ...draft.fields], properties:draft.properties }); } catch (err) { toast(err.message); return; }
  S.columns = r.columns; S.properties = r.properties; $("dlgCols").close();
  renderComposer(); renderNotes(); renderMarks(); renderVideoTab(); fillPropFilter(); renderLibrary(); toast("Codebook saved");
};

/* ---------------- metadata chooser (first run + any time later) ---------------- */
const META = { first:false };
function renderMetaChooser(selected) {
  const groups = {};
  for (const c of S.info.catalog) (groups[c.group] = groups[c.group] || []).push(c);
  $("metaList").innerHTML = Object.entries(groups).map(([g, items]) => `<fieldset class="metagroup"><legend>${esc(g)}</legend><div class="metagrid">${items.map(c =>
    `<label><input type="checkbox" data-m="${c.key}" ${selected.has(c.key) ? "checked" : ""}><span>${esc(c.label)}${c.hint ? `<small>${esc(c.hint)}</small>` : ""}</span></label>`).join("")}</div></fieldset>`).join("");
  updateMetaCount();
}
function metaSelected() { return [...document.querySelectorAll("#metaList [data-m]")].filter(x => x.checked).map(x => x.dataset.m); }
function updateMetaCount() { const n = metaSelected().length; $("metaCount").textContent = n + " selected"; }
function applyPreset(keys) { const set = new Set(keys); document.querySelectorAll("#metaList [data-m]").forEach(x => x.checked = set.has(x.dataset.m)); updateMetaCount(); }
$("metaList").addEventListener("change", updateMetaCount);
$("pRec").onclick = () => applyPreset(S.info.presets.recommended);
$("pMin").onclick = () => applyPreset(S.info.presets.minimal);
$("pAll").onclick = () => applyPreset(S.info.presets.everything);
$("pNone").onclick = () => applyPreset([]);
function openMetaDialog(first) {
  META.first = first;
  $("metaWelcome").hidden = !first;
  $("metaTitle").textContent = first ? "Welcome to Coding Desk" : "Metadata to show and export";
  $("mName").value = S.settings.coder_name || "";
  $("metaCancel").textContent = first ? "Use the recommended set" : "Cancel";
  $("metaSave").textContent = first ? "Start coding" : "Save";
  renderMetaChooser(new Set(S.settings.metadata_fields));
  if (!$("dlgMeta").open) $("dlgMeta").showModal();
}
async function saveMeta(fields) {
  const body = { metadata_fields: fields, setup_done: true };
  if (META.first) body.coder_name = $("mName").value;
  const r = await api("/api/settings", body);
  S.settings = r.settings; $("dlgMeta").close(); renderFoot(); renderVideoTab();
  toast(META.first ? "All set. Press N while a video plays to start coding." : "Saved. Your next spreadsheet download will include these columns.");
}
$("metaSave").onclick = () => saveMeta(metaSelected());
$("metaCancel").onclick = () => { if (META.first) saveMeta(S.info.presets.recommended); else $("dlgMeta").close(); };
$("btnMeta").onclick = () => { $("dlgSettings").close(); openMetaDialog(false); };



/* ---------------- Collect: TikTok and YouTube downloads into the library ---------------- */
const C = { plat:"tiktok", seen:{}, active:{}, newVideos:false };
const PLAT_NAME = { tiktok:"TikTok", youtube:"YouTube" };
function setMode(m) {
  if (!["collect", "code", "analyze"].includes(m)) m = "code";
  const collecting = m === "collect", analyzing = m === "analyze";
  document.body.classList.toggle("collecting", collecting); document.body.classList.toggle("analyzing", analyzing);
  $("collect").hidden = !collecting; $("analyze").hidden = !analyzing; $("grid").hidden = collecting || analyzing;
  $("modeCollect").classList.toggle("on", collecting); $("modeAnalyze").classList.toggle("on", analyzing); $("modeCode").classList.toggle("on", m === "code");
  try { localStorage.setItem("cd_mode", m); } catch (e) {}
  if (collecting || analyzing) { if (!v.paused) v.pause(); }
  if (collecting) { renderCollectNotes(); collectPoll(); }
  else if (C.newVideos) { C.newVideos = false; $("cToCode").hidden = true; refreshLibrary(); }
  if (analyzing && window.Analyze) Analyze.open();
}
$("modeAnalyze").onclick = () => setMode("analyze");
/* open a video in the Code tab at a moment (used by the Analyze tab's drill-down) */
async function openVideoAt(key, t) {
  setMode("code"); await openVideo(key);
  const go = () => { v.currentTime = Math.max(0, t - 0.5); highlightNow && highlightNow(); };
  if (v.readyState >= 1) go(); else v.addEventListener("loadedmetadata", go, { once:true });
}
$("modeCollect").onclick = () => setMode("collect");
$("modeCode").onclick = () => setMode("code");
$("cToCode").onclick = () => setMode("code");
function setPlat(p) {
  C.plat = p;
  document.querySelectorAll("#collect [data-plat]").forEach(b => b.classList.toggle("on", b.dataset.plat === p));
  document.querySelectorAll("#collect [data-form]").forEach(f => f.hidden = f.dataset.form !== p);
  try { localStorage.setItem("cd_plat", p); } catch (e) {}
  $("cMsg").textContent = ""; renderCollectNotes(); collectPoll();
}
document.querySelectorAll("#collect [data-plat]").forEach(b => b.onclick = () => setPlat(b.dataset.plat));
/* ticking an option that needs extra steps shows them in a popup (the box stays ticked either way) */
document.querySelectorAll("#collect [data-pop]").forEach(cb => cb.addEventListener("change", () => { if (cb.checked) $(cb.dataset.pop).showModal(); }));
document.querySelectorAll("dialog.cpop").forEach(d => d.querySelectorAll(".x, .ok").forEach(b => b.onclick = () => d.close()));
async function renderCollectNotes() {
  const c = (S.info && S.info.collect) || { platforms:{} };
  const ok = c.platforms[C.plat];
  const warn = [];
  if (!Object.keys(c.platforms).length) warn.push("The Collect tab couldn't load" + (c.error ? " (" + c.error + ")" : "") + ". Coding still works.");
  else if (!ok) warn.push("The video downloader isn't installed yet. Quit Coding Desk and start it with Coding Desk.app (Mac) or Start on Windows.bat (Windows): the first start installs it, which takes about a minute.");
  else {
    try { const i = await api("/api/collect/" + C.plat + "/info"); (i.warnings || []).forEach(w => warn.push(w));
          $("cFolder").title = i.folder; $("cWhere").textContent = "Downloader version " + i.yt_dlp; } catch (e) {}
  }
  $("cBanner").hidden = !warn.length; $("cBanner").innerHTML = warn.map(w => `<div>${esc(w)}</div>`).join("");
  $("cGo").disabled = !ok;
  $("cLibNote").hidden = !!c.reads_library || !Object.keys(c.platforms).length;
  $("cLibNote").innerHTML = `The Code tab is reading videos from a different folder (<code>${esc(S.info.library_path)}</code>), so videos collected here won't show up there. <button type="button" id="cUseLib">Code the collected videos instead</button>`;
  const b = $("cUseLib"); if (b) b.onclick = async () => {
    const r = await api("/api/settings", { library_path:"" });
    S.settings = r.settings; S.info.library_path = r.library_path; S.info.library_exists = r.library_exists; S.info.collect = r.collect;
    renderCollectNotes(); refreshLibrary(); toast("The Code tab now shows your collected videos");
  };
}
function collectBody() {
  const val = id => $(id).value, chk = id => $(id).checked, num = id => +$(id).value;
  if (C.plat === "tiktok") return { urls:val("ttUrls"), opts:{ captions:chk("ttCaptions"), skip_existing:chk("ttSkip"), cookies:chk("ttCookies"),
    limit:num("ttLimit"), delay:num("ttDelay"), comments:chk("ttComments"), max_comments:num("ttMaxc") } };
  return { urls:val("ytUrls"), opts:{ captions:chk("ytCaptions"), caption_langs:val("ytLangs"), skip_existing:chk("ytSkip"), cookies:chk("ytCookies"),
    limit:num("ytLimit"), delay:num("ytDelay"), comments:chk("ytComments"), max_comments:num("ytMaxc"), comment_sort:val("ytSort"),
    replies:chk("ytReplies"), quality:num("ytQuality"), max_minutes:num("ytMaxMin") },
    search:{ q:val("ytQ"), n:num("ytN"), by_date:chk("ytByDate") } };
}
$("cGo").onclick = async () => {
  $("cMsg").textContent = "";
  try {
    const res = await api("/api/collect/" + C.plat + "/start", collectBody());
    if (res.rejected && res.rejected.length) $("cMsg").textContent = res.rejected.length + " link(s) ignored because they aren't " + PLAT_NAME[C.plat] + " links.";
    if (C.plat === "tiktok") $("ttUrls").value = ""; else { $("ytUrls").value = ""; $("ytQ").value = ""; }
    C.active[C.plat] = true; collectPoll();
  } catch (e) { $("cMsg").textContent = e.message; }
};
$("cFolder").onclick = () => api("/api/collect/" + C.plat + "/open-folder", {}).catch(e => $("cMsg").textContent = e.message);
$("cCsv").onclick = () => download("/api/collect/" + C.plat + "/csv", C.plat + "_metadata.csv").catch(e => $("cMsg").textContent = e.message);
$("cCcsv").onclick = () => download("/api/collect/" + C.plat + "/comments-csv", C.plat + "_comments.csv").catch(e => $("cMsg").textContent = e.message);
window.cancelJob = (plat, id) => api("/api/collect/" + plat + "/cancel", { id }).then(collectPoll);
function itemLabel(i) {
  const failed = i.status.startsWith("failed");
  const cls = failed ? "fail" : ["ok", "comments-only", "captions-only", "updated"].includes(i.status) ? "ok" : "skip";
  const label = failed ? "Failed" : i.status === "ok" ? "Saved" : i.status === "comments-only" ? "Comments added" : i.status === "captions-only" ? "Captions added" : i.status === "updated" ? "Updated" : "Skipped";
  const reason = i.status.startsWith("skipped (") ? i.status.slice(9, -1) : "";
  const text = failed ? i.status.slice(8) : reason ? reason + (i.desc ? " · " + i.desc : "") : i.desc;
  return `<tr><td class="st ${cls}">${label}</td><td class="id">${esc(i.id)}</td><td>${esc(text)}</td></tr>`;
}
function renderJobs(plat, d) {
  if (plat !== C.plat) return;
  $("cCounts").textContent = d.csv_rows + " video row" + (d.csv_rows === 1 ? "" : "s") + " in metadata.csv · " + d.comment_rows + " comment row" + (d.comment_rows === 1 ? "" : "s") + " in comments.csv";
  if (!d.jobs.length) { $("cJobs").innerHTML = `<p class="empty" style="padding:0">Nothing collected from ${PLAT_NAME[plat]} since Coding Desk started. Paste links above and press Start collecting.</p>`; return; }
  $("cJobs").innerHTML = d.jobs.slice().reverse().map(j => {
    const active = j.status === "running" || j.status === "queued";
    const rows = j.items.slice(-12).reverse().map(itemLabel).join("");
    return `<div class="job"><div class="jobhead">
      <span><strong>${esc(j.urls.length)} link${j.urls.length > 1 ? "s" : ""}</strong> started ${esc(j.created)} &middot; ${esc(j.done)} processed, ${esc(j.failed)} failed</span>
      <span>${active ? `<button onclick="cancelJob('${plat}','${esc(j.id)}')">Stop</button> ` : ""}<span class="pill ${esc(j.status)}">${esc(j.status)}</span></span></div>
      ${j.current ? `<div class="jcur">${esc(j.current)}</div>` : ""}${j.note ? `<small class="chint">${esc(j.note)}</small>` : ""}
      ${rows ? `<table>${rows}</table>` : ""}</div>`;
  }).join("");
}
async function collectPoll() {
  const plats = Object.entries((S.info.collect || {}).platforms || {}).filter(([, ok]) => ok).map(([p]) => p);
  const collecting = document.body.classList.contains("collecting");
  for (const p of plats) {
    if (!collecting && !C.active[p]) continue;              // in the Code tab, only check while something is running
    try {
      const d = await api("/api/collect/" + p + "/jobs");
      const saved = d.jobs.reduce((n, j) => n + j.items.filter(i => i.status === "ok").length, 0);
      if (saved > (C.seen[p] || 0)) {                        // new videos: refresh the Code tab's list
        if (C.seen[p] !== undefined) { C.newVideos = true; $("cToCode").hidden = false; if (!collecting) { C.newVideos = false; refreshLibrary(); } }
        C.seen[p] = saved;
      } else if (C.seen[p] === undefined) C.seen[p] = saved;
      C.active[p] = d.jobs.some(j => j.status === "running" || j.status === "queued");
      renderJobs(p, d);
    } catch (e) { if (p === C.plat) $("cCounts").textContent = "Lost connection to Coding Desk. Is its terminal window still open?"; }
  }
}
setInterval(collectPoll, 2000);

/* ---------------- projects ---------------- */
async function loadProjects() {
  const r = await api("/api/projects");
  $("projSel").innerHTML = r.projects.map(p => `<option value="${esc(p.id)}" ${p.id === r.current ? "selected" : ""}>${esc(p.name)}</option>`).join("")
    + `<option value="__new">+ New project\u2026</option>`;
  $("projSel").dataset.cur = r.current;
}
$("projSel").onchange = async e => {
  const val = e.target.value, cur = e.target.dataset.cur;
  try {
    if (val === "__new") {
      const name = prompt("Name the new project (it gets its own videos and coding):");
      if (!name || !name.trim()) { e.target.value = cur; return; }
      let location = "";
      if (confirm("Store \u201c" + name.trim() + "\u201d somewhere you choose?\n\nOK: pick a folder.\nCancel: keep it in Coding Desk's projects folder.")) {
        const r = await api("/api/pick-folder", { prompt:"Choose where to store the project \u201c" + name.trim() + "\u201d" });
        if (!r.path) { e.target.value = cur; return; }
        location = r.path;
      }
      await api("/api/project", { create:name, location });
    } else await api("/api/project", { open:val });
    try { localStorage.removeItem("cd_last"); } catch (err) {}
    location.reload();
  } catch (err) { toast(err.message); e.target.value = cur; }
};

/* ---------------- start ---------------- */
(async function boot() {
  loadProjects().catch(() => {});
  const st = await api("/api/state"); S.settings = st.settings; S.columns = st.columns; S.properties = st.properties; S.info = st; S.schemaVersion = st.schema_version;
  renderComposer(); renderFoot(); renderNotes();
  await refreshLibrary();
  let last = null; try { last = localStorage.getItem("cd_last"); } catch (e) {}
  const pick = S.library.find(x => x.key === last) || S.library[0];
  if (pick) openVideo(pick.key);
  let mode = null, plat = null; try { mode = localStorage.getItem("cd_mode"); plat = localStorage.getItem("cd_plat"); } catch (e) {}
  if (plat === "tiktok" || plat === "youtube") setPlat(plat);
  setMode(mode || (S.library.length ? "code" : "collect"));
  if (!S.settings.setup_done) setTimeout(() => openMetaDialog(true), 300);
  else if (!S.settings.coder_name) setTimeout(() => $("btnSettings").click(), 400);
})();
</script>
<script src="/web/analysis_core.js"></script>
<script src="/web/analyze.js"></script>
<script src="/web/tour.js"></script>
</body>
</html>
'''


class Handler(BaseHTTPRequestHandler):
    server_version = "CodingDesk/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _host_ok(self):
        return (self.headers.get("Host") or "").split(":")[0].lower() in ("127.0.0.1", "localhost")

    def _authed(self, query=None):
        tok = self.headers.get("X-Token", "") or (query or {}).get("t", [""])[0]
        return self._host_ok() and secrets.compare_digest(tok, TOKEN)

    def _send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Export-Problem", quote(EXPORT_PROBLEM))           # the page shows it (blank = all good)
        self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'; media-src 'self'; connect-src 'self'; img-src 'self' data:")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _serve_file(self, path: Path):
        size = path.stat().st_size
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng.strip())
            if m:
                a, b = m.groups()
                if a == "" and b:
                    start = max(size - int(b), 0)
                elif a:
                    start = int(a)
                    if b:
                        end = min(int(b), size - 1)
                if start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if not self._host_ok():
            return self._json({"error": "bad host"}, 403)
        if u.path == "/":
            return self._send(200, INDEX_HTML.replace("__TOKEN__", TOKEN), "text/html; charset=utf-8")
        if u.path.startswith("/web/") and u.path[5:] in WEB_FILES:       # the page's own script and styles (no data)
            return self._send(200, (WEB_DIR / u.path[5:]).read_bytes(), WEB_FILES[u.path[5:]])
        if not self._authed(q):
            return self._json({"error": "unauthorized"}, 403)
        if u.path == "/shot":
            f = screenshot_path((q.get("f") or [""])[0])
            return self._serve_file(f) if f else self._json({"error": "not found"}, 404)
        if u.path == "/media":
            p = resolve_video((q.get("v") or [""])[0])
            return self._serve_file(p) if p else self._json({"error": "not found"}, 404)
        m = re.fullmatch(r"/api/collect/(\w+)/(jobs|info|csv|comments-csv)", u.path)
        if m:
            col = COLLECTORS.get(m[1])
            if not col:
                return self._json({"error": "collector not available"}, 404)
            if m[2] == "jobs":
                return self._json(col.jobs_view())
            if m[2] == "info":
                return self._json(col.info())
            raw = col.csv_bytes() if m[2] == "csv" else col.comments_bytes()
            return self._send(200, sheet_safe_csv(raw), "text/csv; charset=utf-8")
        with lock:
            if u.path == "/api/state":
                root = library_root()
                return self._json({"settings": state["settings"], "columns": state["columns"],
                                   "library_path": str(root), "library_exists": root.is_dir(),
                                   "data_dir": str(DATA_DIR), "properties": state["properties"],
                                   "catalog": [{"key": k, "label": l, "group": g, "hint": h} for k, l, g, h in META_CATALOG],
                                   "presets": META_PRESETS, "collect": collect_status(), "schema_version": state["schema_version"]})
            if u.path == "/api/library":
                return self._json({"videos": scan_library()})
            if u.path == "/api/analysis":
                return self._json(analysis_data())
            if u.path == "/api/projects":
                return self._json({"projects": list_projects(), "current": PROJECT})
            if u.path == "/api/text":
                return self._json(text_data())
            if u.path == "/api/video":
                key = (q.get("v") or [""])[0]
                p = resolve_video(key)
                if not p:
                    return self._json({"error": "video not found"}, 404)
                v = state["videos"].get(key, {})
                return self._json({"key": key, "meta": full_meta(p, library_root().resolve()),
                                   "captions": captions_for(p), "notes": visible_notes(v),
                                   "memo": memo_for(v, me()), "done": done_for(v, me()), "props": props_for(v, me()),
                                   "blind": bool(state["settings"].get("blind_coding")),
                                   "shots": [x for x in v.get("shots", []) if not state["settings"].get("blind_coding") or x.get("by") == me()]})
            if u.path == "/api/export":
                return self._send(200, build_export(), "text/csv; charset=utf-8")
            if u.path == "/api/export-videos":
                return self._send(200, build_videos_export(), "text/csv; charset=utf-8")
            if u.path == "/api/export-codebook":
                return self._send(200, build_codebook(), "text/csv; charset=utf-8")
            if u.path == "/api/team":
                return self._json(team_summary())
            if u.path == "/api/coder-file":
                return self._send(200, json.dumps(build_coder_file(), ensure_ascii=False, indent=1), "application/json; charset=utf-8")
            if u.path == "/api/export-codebook-log":
                return self._send(200, build_codebook_log(), "text/csv; charset=utf-8")
            if u.path == "/api/codebook-info":
                return self._json({"usage": codebook_usage(), "archive": state["archive"], "log": state["codebook_log"][-500:],
                                   "log_total": len(state["codebook_log"]), "version": state["schema_version"]})
            if u.path == "/api/export-all":
                return self._send(200, build_zip(), "application/zip")
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._authed():
            return self._json({"error": "unauthorized"}, 403)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            cap = 80_000_000 if urlparse(self.path).path in ("/api/import-coder", "/api/screenshot") else 2_000_000   # coder files, images
            body = json.loads(self.rfile.read(min(n, cap)) or b"{}")
        except Exception:
            return self._json({"error": "bad json"}, 400)
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/collect/(\w+)/(start|cancel|open-folder)", path)
        if m:                                       # outside the coding lock: collecting runs alongside coding
            col = COLLECTORS.get(m[1])
            if not col:
                return self._json({"error": "collector not available"}, 404)
            if not col.available():
                return self._json({"error": "The downloader (yt-dlp) isn't installed. Quit and start Coding Desk with Coding Desk.app / Start on Windows.bat, which installs it."}, 400)
            if m[2] == "start":
                try:
                    code, out = col.start(body)
                except (TypeError, ValueError):
                    return self._json({"error": "One of the numbers in the options isn't valid."}, 400)
                return self._json(out, code)
            if m[2] == "cancel":
                col.cancel(str(body.get("id", "")))
            else:
                col.open_folder()
            return self._json({})
        if path == "/api/project":                  # open or create a project
            if any(c.busy() for c in COLLECTORS.values()):
                return self._json({"error": "A collection is still running. Wait for it to finish (or stop it) before switching projects."}, 409)
            try:
                pid = create_project(str(body.get("create", "")), str(body.get("location") or "")) if body.get("create") is not None else str(body.get("open", "main"))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            set_project(pid)
            return self._json({"current": PROJECT, "projects": list_projects()})
        with lock:
            if path == "/api/notes":
                key, op = str(body.get("v", "")), body.get("op")
                if not resolve_video(key):
                    return self._json({"error": "video not found"}, 404)
                v = state["videos"].setdefault(key, {"notes": [], "memo": "", "done": False})
                allowed = {x.get("file") for x in v.get("shots", [])}
                shots = [f for f in ((body.get("note") or {}).get("shots") or []) if f in allowed][:20]
                if op == "add":
                    note = clean_note(body.get("note") or {})
                    note["shots"] = shots
                    v["notes"].append(note)
                elif op in ("update", "delete"):
                    nid = str((body.get("note") or {}).get("id", ""))
                    existing = next((x for x in v["notes"] if x["id"] == nid), None)
                    if not existing:
                        return self._json({"error": "note not found"}, 404)
                    if op == "delete":
                        v["notes"].remove(existing)
                        note = existing
                    else:
                        note = clean_note(body["note"], existing)
                        note["shots"] = shots
                else:
                    return self._json({"error": "bad op"}, 400)
                save_state()
                return self._json({"note": note, "notes": visible_notes(v)})
            if path == "/api/video-meta":
                key = str(body.get("v", ""))
                if not resolve_video(key):
                    return self._json({"error": "video not found"}, 404)
                v = state["videos"].setdefault(key, {"notes": [], "memo": "", "done": False})
                if "memo" in body:
                    set_memo(v, me(), str(body["memo"])[:20000])     # each coder has their own memo
                if "done" in body:
                    set_done(v, me(), bool(body["done"]))         # each coder has their own "finished"
                save_state()
                return self._json({"ok": True})
            if path in ("/api/schema", "/api/codebook-restore"):
                if "version" in body and body["version"] != state["schema_version"]:   # saved from a stale tab
                    return self._json({"error": "The codebook was changed in another tab or window since you opened it.", "stale": True,
                                       "version": state["schema_version"]}, 409)
                if path == "/api/codebook-restore":
                    try:
                        out = restore_archived(str(body.get("id", "")))
                    except ValueError as e:
                        return self._json({"error": str(e)}, 400)
                else:
                    out = apply_schema(body)                # only changes what was sent; logs and archives
                save_state()
                return self._json(out)
            if path in ("/api/screenshot", "/api/screenshot-delete"):
                key = str(body.get("v", ""))
                if not resolve_video(key):
                    return self._json({"error": "video not found"}, 404)
                if path == "/api/screenshot-delete":
                    ok = delete_screenshot(key, str(body.get("file", "")))
                    save_state()
                    return self._json({"ok": ok, "shots": state["videos"].get(key, {}).get("shots", []), "notes": visible_notes(state["videos"].get(key, {}))})
                try:
                    shot = save_screenshot(key, body.get("t", 0), body.get("data", ""))
                except (ValueError, TypeError) as e:
                    return self._json({"error": str(e)}, 400)
                save_state()
                return self._json({"shot": shot})
            if path == "/api/pick-folder":                   # Settings > Videos folder > Choose...
                try:
                    chosen = pick_folder(str(body.get("prompt") or "Choose a folder")[:200], str(body.get("start") or ""))
                except RuntimeError as e:
                    return self._json({"error": str(e)}, 501)
                return self._json({"path": chosen, "cancelled": chosen is None})
            if path == "/api/quit":                      # the app has no Terminal window to close: stop cleanly from the page
                def _quit():
                    flush_exports()
                    os._exit(0)
                threading.Timer(0.4, _quit).start()
                return self._json({"ok": True})
            if path == "/api/import-coder":
                try:
                    out = import_coder_file(body.get("file"), force=bool(body.get("force")))
                except ValueError as e:
                    return self._json({"error": str(e)}, 400)
                save_state()
                return self._json(out)
            if path == "/api/video-props":
                key = str(body.get("v", ""))
                if not resolve_video(key):
                    return self._json({"error": "video not found"}, 404)
                v = state["videos"].setdefault(key, {"notes": [], "memo": "", "done": False})
                known = {pr["id"]: pr for pr in state["properties"]}
                vals = {}
                for pid, val in (body.get("vals") or {}).items():
                    if pid in known:
                        cv = clean_val(known[pid], val)
                        if cv is not None:
                            vals[pid] = cv
                set_props(v, me(), vals)                           # kept per coder: never overwrites another coder's answers
                save_state()
                return self._json({"props": vals})
            if path == "/api/settings":
                s = state["settings"]
                if "library_path" in body and str(body["library_path"]).strip() != (s.get("library_path") or "") \
                        and any(c.busy() for c in COLLECTORS.values()):
                    return self._json({"error": "A collection is still running. Wait for it to finish (or stop it) before changing the videos folder."}, 409)
                for k, v in body.items():
                    if k in SETTING_RULES:
                        if v in SETTING_RULES[k]:
                            s[k] = v
                    elif k in ("pause_on_typing", "resume_after_save", "setup_done", "repeat_video_info", "rollup_codes", "blind_coding"):
                        s[k] = bool(v)
                    elif k == "metadata_fields":
                        if isinstance(v, list):
                            chosen = set(map(str, v))
                            s[k] = [m for m in META_KEYS if m in chosen]      # canonical order, unknown names dropped
                    elif k == "seek_step":
                        try:
                            s[k] = min(max(float(v), 0.5), 60)
                        except (TypeError, ValueError):
                            pass
                    elif k in ("coder_name", "library_path"):
                        s[k] = str(v).strip()[:300]
                        if k == "coder_name":           # "coder a" is the same person as "Coder A": keep the existing spelling
                            s[k] = next((c["coder"] for c in team_summary()["coders"] if c["coder"].lower() == s[k].lower()), s[k])
                point_collectors()
                save_state()
                root = library_root()
                return self._json({"settings": s, "library_path": str(root), "library_exists": root.is_dir(),
                                   "collect": collect_status()})
        return self._json({"error": "not found"}, 404)


def analysis_data() -> dict:
    """The Analyze tab's dataset: codebook, every video in the library (with its properties and length), and
    every note (with the codes ticked on it). The browser does the counting, so filters are instant."""
    root = library_root()
    by_id, paths, anc = code_tables(state["columns"])
    codes = []
    for c in state["columns"]:
        if c["type"] == "bool":
            depth = len(anc.get(c["id"], []))
            codes.append({"id": c["id"], "name": c["name"], "path": paths[c["id"]], "parent": c.get("parent") or "",
                          "color": c.get("color") or "", "depth": depth, "ancestors": anc.get(c["id"], []),
                          "definition": c.get("definition", "")})
    fields = [{k: c.get(k) for k in ("id", "name", "type", "choices", "min", "max")} for c in state["columns"] if c["type"] != "bool"]
    props = [{k: c.get(k) for k in ("id", "name", "type", "choices", "min", "max")} for c in state["properties"]]
    videos, notes = [], []
    for item in scan_library():
        key = item["key"]
        v = state["videos"].get(key, {})
        try:
            fm = full_meta(root / key, root)
        except Exception:
            fm = {}
        rel = {name: r.get("props", {}) for name, r in (v.get("reliability") or {}).items()}
        videos.append({"key": key, "platform": item["platform"], "creator": item["creator"], "title": item["description"],
                       "posted": item["posted"], "duration": fm.get("duration_sec") or None, "done": bool(v.get("done")),
                       "props": v.get("props", {}), "props_by": v.get("props_by", ""), "other_props": rel})
        for n in v.get("notes", []):
            vals = n.get("vals", {})
            notes.append({"video": key, "id": n["id"], "coder": n.get("coder", ""), "t": n.get("t", 0), "text": n.get("text", ""),
                          "codes": [cid for cid, val in vals.items() if val is True and cid in by_id],
                          "fields": {k: val for k, val in vals.items() if k not in by_id}})
    return {"codes": codes, "fields": fields, "properties": props, "videos": videos, "notes": notes,
            "rollup": bool(state["settings"].get("rollup_codes", True))}


def text_data() -> dict:
    """The Analyze tab's text views: each video's timed transcript, and its collected comments (text and likes only;
    commenters' names and handles are left out, since text analysis doesn't need them)."""
    root = library_root()
    comments = {}
    for f in [root / d / "comments.csv" for d in PLATFORM_DIRS] + [root.parent / "comments.csv"]:
        try:
            with open(f, newline="", encoding="utf-8-sig") as fh:
                for r in csv.DictReader(fh):
                    if r.get("text"):
                        likes = r.get("likes") or ""
                        comments.setdefault(r.get("video_id", ""), []).append([r["text"][:3000], int(likes) if str(likes).isdigit() else None])
        except OSError:
            pass
    out = {}
    for item in scan_library():
        p = resolve_video(item["key"])
        if not p:
            continue
        info = _details(p)
        vid = str(info.get("id", ""))
        out[item["key"]] = {"cues": [[c["start"], c["text"]] for c in captions_for(p)], "comments": comments.get(vid, [])}
    return {"videos": out}


WEB_DIR = ROOT / "web"
WEB_FILES = {"analysis_core.js": "text/javascript; charset=utf-8", "analyze.js": "text/javascript; charset=utf-8", "analyze.css": "text/css; charset=utf-8",
             "tour.js": "text/javascript; charset=utf-8", "tour.css": "text/css; charset=utf-8"}


# ------------------------------------------------------------------ projects
def _app_settings() -> dict:
    try:
        return json.loads(APP_SETTINGS.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _project_paths() -> dict:
    """Projects stored outside Coding Desk's projects/ folder: {id: folder}, kept in the app settings."""
    return {k: v for k, v in (_app_settings().get("project_paths") or {}).items() if isinstance(v, str)}


def _project_folder(pid: str) -> Path:
    if pid == "main":
        return MAIN_DIR
    return Path(_project_paths()[pid]) if pid in _project_paths() else PROJECTS_DIR / pid


def list_projects() -> list:
    out = [{"id": "main", "name": _app_settings().get("main_name") or "Main project"}]
    if PROJECTS_DIR.is_dir():
        for d in sorted(PROJECTS_DIR.iterdir(), key=lambda x: x.name.lower()):
            if d.is_dir() and d.name != "main" and not d.name.startswith(".") and re.fullmatch(r"[a-z0-9_]{1,40}", d.name):
                try:
                    name = json.loads((d / "project.json").read_text(encoding="utf-8")).get("name") or d.name
                except Exception:
                    name = d.name
                out.append({"id": d.name, "name": str(name)[:80]})
    for pid, folder in sorted(_project_paths().items()):
        d = Path(folder)
        if pid not in {p["id"] for p in out} and (d / "project.json").is_file():
            try:
                name = json.loads((d / "project.json").read_text(encoding="utf-8")).get("name") or pid
            except Exception:
                name = pid
            out.append({"id": pid, "name": str(name)[:80], "folder": str(d)})
    return out


def set_project(pid: str, remember: bool = True):
    flush_exports()                                        # finish the old project's spreadsheets first
    """Open a project: point the data files and the video library at its folders, and load its coding.
    remember=False (CD_PROJECT=... at startup) opens it without making it the one that opens next time."""
    global PROJECT, DATA_DIR, DATA_FILE, NOTES_FILE, CODEBOOK_FILE, VIDEOS_FILE, OLD_EXPORTS, LIBRARY_DIR, EXPORT_PROBLEM, CODEBOOK_LOG_FILE
    if pid != "main" and not _project_folder(pid).is_dir():
        pid = "main"
    base = _project_folder(pid)
    PROJECT = pid
    DATA_DIR = base / "coding_data"
    DATA_FILE, NOTES_FILE = DATA_DIR / "coding_data.json", DATA_DIR / "coded_notes.csv"
    CODEBOOK_FILE, VIDEOS_FILE = DATA_DIR / "codebook.csv", DATA_DIR / "videos.csv"
    CODEBOOK_LOG_FILE = DATA_DIR / "codebook_changes.csv"
    OLD_EXPORTS = (DATA_DIR / "coding_export.csv", DATA_DIR / "videos_export.csv")
    LIBRARY_DIR = base / "library"
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_PROBLEM = ""
    with lock:
        load_state()
    point_collectors()
    if remember:
        try:
            a = _app_settings(); a["project"] = pid
            APP_SETTINGS.write_text(json.dumps(a, indent=1), encoding="utf-8")
        except OSError:
            pass


def create_project(name: str, location: str = "") -> str:
    """A new, empty project. It starts with the current project's settings (your name, metadata, empty-value choices)
    and the starter codebook."""
    name = re.sub(r"\s+", " ", name).strip()[:80]
    if not name:
        raise ValueError("Give the project a name.")
    base = safe_name(name, 32)
    taken = {p["id"] for p in list_projects()}
    pid, n = base, 2
    while pid in taken or pid == "main":
        pid, n = f"{base}_{n}", n + 1
    d = PROJECTS_DIR / pid
    if location:                                      # stored somewhere the researcher chose
        parent = Path(location).expanduser()
        if not parent.is_dir():
            raise ValueError("That folder doesn't exist: " + str(parent))
        d, n = parent / pid, 2
        while d.exists():
            d, n = parent / f"{pid}_{n}", n + 1
        a = _app_settings(); a.setdefault("project_paths", {})[pid] = str(d)
        APP_SETTINGS.write_text(json.dumps(a, indent=1), encoding="utf-8")
    (d / "coding_data").mkdir(parents=True, exist_ok=True)
    (d / "library").mkdir(exist_ok=True)
    (d / "project.json").write_text(json.dumps({"name": name}, indent=1), encoding="utf-8")
    settings = dict(state["settings"]); settings["library_path"] = ""
    (d / "coding_data" / "coding_data.json").write_text(json.dumps({"settings": settings, "columns": json.loads(json.dumps(DEFAULT_COLUMNS)),
        "properties": json.loads(json.dumps(DEFAULT_PROPERTIES)), "videos": {}}, ensure_ascii=False, indent=1), encoding="utf-8")
    return pid


def point_collectors():
    """New downloads go where the Code tab reads videos from: Settings > Videos folder, or the project's library."""
    root = library_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError:
        return                                       # an unreachable folder: keep the last one that worked
    for col in COLLECTORS.values():
        col.set_home(root)


def collect_status() -> dict:
    root = library_root()
    return {"platforms": {k: c.available() for k, c in COLLECTORS.items()}, "error": COLLECT_ERROR,
            "library": str(root), "reads_library": True}      # downloads always go where the Code tab reads from


def main():
    forced = os.environ.get("CD_PROJECT")
    first = "mock_study" if (PROJECTS_DIR / "mock_study").is_dir() else "main"     # a fresh download opens the mock study
    set_project(forced or _app_settings().get("project") or first, remember=not forced)
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    url = f"http://{HOST}:{PORT}/"
    print(f"\nCoding Desk running at {url}")
    print(f"Videos from: {library_root()}")
    print(f"Your coding is saved in: {DATA_DIR}")
    print(f"Project: {next((p['name'] for p in list_projects() if p['id'] == PROJECT), PROJECT)}")
    if not COLLECTORS:
        print("Collect tab unavailable:", COLLECT_ERROR)
    elif not all(c.available() for c in COLLECTORS.values()):
        print("Collect tab: the downloader (yt-dlp) isn't installed. Start with Coding Desk.app / Start on Windows.bat to install it.")
    else:
        for w in COLLECTORS["youtube"].ENV_WARNINGS:
            print("YouTube WARNING:", w)
    print("Press Ctrl+C in this window to stop.\n")
    if not os.environ.get("CD_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    def _stop(*_):                    # closing the terminal window (SIGHUP) or a kill (SIGTERM): finish the spreadsheets first
        raise KeyboardInterrupt
    import signal
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _stop)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        flush_exports()
        print("Stopped.")


if __name__ == "__main__":
    main()
