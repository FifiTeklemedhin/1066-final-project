#!/usr/bin/env python3
"""
YouTube Collector - a small local web app (sister of TikTok Collector).

Paste YouTube links (videos, Shorts, channels, playlists) or search by keyword. It saves
each video, its details, captions, a plain-text transcript and (optionally) the comments.

  downloads/<channel handle>/<posted date-time, UTC>/video.mp4
                                                     details.json   everything YouTube told us
                                                     captions.en.vtt, transcript.txt
                                                     comments.csv   (when you collect comments)
  metadata.csv   one row per video          comments.csv   every comment together

Safety design:
  * Runs ONLY on your own computer (127.0.0.1). Nothing is exposed to the network.
  * Only accepts youtube.com / youtu.be links (searches are built by the app itself).
  * Every request needs a random per-launch token and a localhost Host header,
    so other websites open in your browser can't talk to it.
  * Uses the open-source library yt-dlp. No logins; your Chrome cookies are used only
    if you tick the box. No shell commands are built from anything you type.
"""
import csv
import json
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
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

try:
    import yt_dlp
except ImportError:
    print("yt-dlp is not installed. Run the start script (start.command / start.bat) instead.")
    sys.exit(1)

HOST = "127.0.0.1"
PORT = int(os.environ.get("YTC_PORT", "8767"))
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "downloads"
INCOMING = OUT / ".incoming"   # temporary download area; videos are moved out of here
CSV_PATH = ROOT / "metadata.csv"
COMMENTS_CSV = ROOT / "comments.csv"
COMMENTS_LOG = ROOT / "comments_done.txt"
CAPTIONS_LOG = ROOT / "captions_done.txt"
TOOLS = ROOT / ".tools"
TOKEN = secrets.token_urlsafe(24)

YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}

CSV_FIELDS = [
    "collected_at", "id", "url", "folder", "creator_handle", "creator_id", "creator_name",
    "creator_subscribers", "title", "posted_at_utc", "description", "hashtags", "tags", "category",
    "language", "duration_sec", "views", "likes", "comments", "is_short", "live_status",
    "video_file", "json_file", "caption_file", "transcript_file", "status",
]
COMMENT_FIELDS = [
    "collected_at", "video_id", "video_url", "comment_id", "parent_id", "is_reply", "author_name",
    "author_id", "author_url", "text", "likes", "posted_approx_utc", "posted_text",
    "by_video_creator", "hearted_by_creator", "verified_author", "pinned",
]

lock = threading.Lock()
jobs = {}
job_order = []
queue_event = threading.Event()


class SkipVideo(Exception):
    """Raised for videos we deliberately don't download (too long, livestream...)."""


# ---------------------------------------------------------------- environment checks
def _which(name):
    extra = os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".deno" / "bin"),
                             "/usr/bin", r"C:\Program Files\nodejs", r"C:\Program Files\deno"])
    return shutil.which(name, path=os.environ.get("PATH", "") + os.pathsep + extra)


def detect_js_runtimes():
    """YouTube needs a JavaScript runtime. yt-dlp only auto-enables Deno, so enable whichever exists."""
    found, warn = {}, ""
    for name, exe in (("deno", "deno"), ("node", "node"), ("quickjs", "qjs"), ("bun", "bun")):
        p = _which(exe)
        if not p and name == "node":          # Node installed with nvm / volta / fnm lives outside the usual folders
            home = Path.home()
            for pat in (".nvm/versions/node/*/bin/node", ".volta/bin/node", ".local/share/fnm/node-versions/*/installation/bin/node",
                        "Library/Application Support/fnm/node-versions/*/installation/bin/node"):
                hits = sorted(home.glob(pat))
                if hits:
                    p = str(hits[-1])
                    break
        if p:
            found[name] = {"path": p}
    if "node" in found and "deno" not in found:
        try:
            v = subprocess.run([found["node"]["path"], "--version"], capture_output=True, text=True, timeout=5).stdout.strip()
            major = int(re.match(r"v?(\d+)", v).group(1))
            if major < 20:
                warn = f"Your Node.js is {v}, which may be too old for YouTube. Install the current LTS from nodejs.org."
        except Exception:
            pass
    if not found:
        warn = ("YouTube downloads need a JavaScript runtime and none was found. Install Node.js (nodejs.org, the LTS "
                "installer is fine) or Deno, then quit and restart this app. Without it, many videos will fail or be missing formats.")
    return found, warn


FFMPEG_PROBLEM = ""


def _ffmpeg_works(path) -> bool:
    try:
        r = subprocess.run([str(path), "-version"], capture_output=True, text=True, timeout=15)
        return r.returncode == 0 and "ffmpeg" in (r.stdout or "").lower()
    except Exception:
        return False


def detect_ffmpeg():
    """YouTube serves video and audio as separate files, and ffmpeg joins them. Use a working system ffmpeg, else the
    one that comes with the imageio-ffmpeg package. Returns the folder holding it, or "" (and sets FFMPEG_PROBLEM)."""
    global FFMPEG_PROBLEM
    FFMPEG_PROBLEM = ""
    p = _which("ffmpeg")
    if p and _ffmpeg_works(p):
        return str(Path(p).parent)
    try:
        import imageio_ffmpeg
    except ImportError:
        FFMPEG_PROBLEM = "missing"
        return ""
    try:
        exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
        try:
            exe.chmod(exe.stat().st_mode | 0o111)       # make sure the bundled program is allowed to run
        except Exception:
            pass
        TOOLS.mkdir(exist_ok=True)
        link = TOOLS / ("ffmpeg.exe" if sys.platform.startswith("win") else "ffmpeg")
        if not link.exists():
            try:
                link.symlink_to(exe)
            except Exception:
                shutil.copy2(exe, link)
        if _ffmpeg_works(link):
            return str(TOOLS)
    except Exception:
        pass
    FFMPEG_PROBLEM = "cannot run"
    return ""


FFMPEG_HELP = ("ffmpeg is " + "{why}" + ". YouTube now serves video and audio as separate files, and ffmpeg joins them, so without it almost "
               "every download fails. Fix: in Terminal run  brew install ffmpeg  (or, inside this folder:  source .venv/bin/activate  and then  "
               "pip install -U imageio-ffmpeg ), then quit and restart this app.")


def ffmpeg_help() -> str:
    return FFMPEG_HELP.format(why="installed but can't run on this computer" if FFMPEG_PROBLEM == "cannot run" else "not installed")


JS_RUNTIMES, JS_WARNING = detect_js_runtimes()
FFMPEG_DIR = detect_ffmpeg()


def py_version():
    return sys.version_info[:2]


def ytdlp_age_days():
    m = re.match(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", str(yt_dlp.version.__version__))
    if not m:
        return None
    import calendar
    return (time.time() - calendar.timegm((int(m[1]), int(m[2]), int(m[3]), 0, 0, 0))) / 86400


def env_warnings():
    """Problems with this computer's setup that make YouTube downloads fail, in plain words."""
    out = []
    if JS_WARNING:
        out.append(JS_WARNING)
    if not FFMPEG_DIR:
        out.append(ffmpeg_help())
    if py_version() < (3, 10):
        out.append(f"Your Python is {py_version()[0]}.{py_version()[1]}, which can only run an outdated downloader (yt-dlp "
                   f"{yt_dlp.version.__version__}), and YouTube downloads will probably keep failing. Install Python 3.12 or newer from "
                   "python.org, delete the hidden .venv folder in this folder, then start the app again.")
    else:
        age = ytdlp_age_days()
        if age is not None and age > 150:
            out.append(f"Your downloader (yt-dlp {yt_dlp.version.__version__}) is about {int(age // 30)} months old, and YouTube changes often. "
                       "Quit, start the app again, and answer y at the update prompt.")
    return out


ENV_WARNINGS = env_warnings()


# ---------------------------------------------------------------- helpers
def normalize_url(u: str):
    """Return a clean YouTube URL, or None if it isn't one."""
    try:
        p = urlparse(u.strip())
    except ValueError:
        return None
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https") or host not in YT_HOSTS:
        return None
    path = p.path or "/"
    if host == "youtu.be":
        vid = path.strip("/").split("/")[0]
        return f"https://www.youtube.com/watch?v={vid}" if vid else None
    q = parse_qs(p.query)
    if path == "/watch" and q.get("v"):                      # a video, even if copied from inside a playlist
        return f"https://www.youtube.com/watch?v={q['v'][0]}"
    if re.fullmatch(r"/(@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)/?", path):   # channel home -> its Videos tab
        return urlunparse(("https", "www.youtube.com", path.rstrip("/") + "/videos", "", "", ""))
    return urlunparse(("https", "www.youtube.com", path, "", p.query, ""))


def safe_name(h: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", h or "").strip("._") or "unknown"


def slug(text: str, n=40) -> str:
    return re.sub(r"[^\w]+", "-", (text or "").strip())[:n].strip("-") or "untitled"


def extract_tags(text: str):
    text = text or ""
    return (re.findall(r"#([^\s#@.,!?;:()\"']+)", text), re.findall(r"@([A-Za-z0-9._]+)", text))


def utc(ts):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts)) if ts else ""


def post_time(info):
    """(timestamp, is_exact). Falls back to the upload date at 00:00 UTC if YouTube gave no time."""
    ts = info.get("timestamp") or info.get("release_timestamp")
    if ts:
        return int(ts), True
    ud = info.get("upload_date")
    if ud and re.fullmatch(r"\d{8}", str(ud)):
        import calendar
        return calendar.timegm((int(ud[:4]), int(ud[4:6]), int(ud[6:8]), 0, 0, 0)), False
    return None, False


def creator_folder(info) -> str:
    h = (info.get("uploader_id") or "").lstrip("@")
    return safe_name(h or info.get("channel") or info.get("uploader") or info.get("channel_id") or "unknown")


def diagnose_formats(job) -> str:
    """'Requested format is not available' means YouTube gave yt-dlp no real video formats. Say why, using what we know."""
    w = " ".join((job or {}).get("warnings", [])).lower()
    hints = []
    if not FFMPEG_DIR:       # without ffmpeg only ready-made video+audio files can be used, and YouTube rarely offers them now
        hints.append(ffmpeg_help())
    if not JS_RUNTIMES or any(k in w for k in ("javascript runtime", "js runtime", "n challenge", "challenge solving", "signature solving")):
        hints.append("YouTube's anti-bot puzzle couldn't be solved: install Node.js (nodejs.org, the LTS installer) and restart this app.")
    if py_version() < (3, 10):
        hints.append(f"Your Python ({py_version()[0]}.{py_version()[1]}) can only run an old downloader ({yt_dlp.version.__version__}): install Python 3.12 or newer "
                     "from python.org, delete the .venv folder here, and start again.")
    else:
        age = ytdlp_age_days()
        if age is not None and age > 150:
            hints.append("Your downloader is out of date: restart the app and answer y at the update prompt.")
    if "sign in" in w or "age-restricted" in w or "confirm your age" in w:
        hints.append("This video may need a sign-in: try the Chrome login box.")
    seen = (job or {}).get("format_summary", "")
    if not hints:
        hints.append("YouTube offered no downloadable formats for this video. It may be region-locked or members-only, or YouTube may be limiting "
                     "this connection. Try again later, update the downloader, or tick the Chrome login box.")
    return "No downloadable video formats. " + (seen + " " if seen else "") + " ".join(hints)


def friendly(msg: str, job=None) -> str:
    m = clean_msg(msg or "")
    low = m.lower()
    if "ffmpeg is not installed" in low or "merging of multiple formats" in low or "ffmpeg not found" in low:
        return ffmpeg_help()
    if "requested format is not available" in low:
        return diagnose_formats(job)
    if "not a bot" in low or "sign in to confirm" in low:
        return "YouTube wants a sign-in check. Try the Chrome login box, wait a while, or use a different network. " + m[:120]
    if "javascript runtime" in low or "n challenge" in low:
        return "YouTube needs Node.js or Deno installed (nodejs.org). " + m[:120]
    if "private video" in low:
        return "This video is private."
    if "members-only" in low or "members only" in low:
        return "Members-only video; not available."
    if "age" in low and "confirm" in low:
        return "Age-restricted; needs a Chrome login that has confirmed age. " + m[:100]
    if "video unavailable" in low or "this video is not available" in low:
        return "Video unavailable (deleted, blocked, or YouTube is limiting this connection). " + m[:100]
    return m[:200]


def ensure_csv(path=CSV_PATH, fields=CSV_FIELDS):
    if not path.exists():
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            csv.DictWriter(f, fieldnames=fields).writeheader()


def append_rows(path, fields, rows):
    ensure_csv(path, fields)
    with lock, open(path, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        for r in rows:
            w.writerow(r)


def append_csv(row):
    append_rows(CSV_PATH, CSV_FIELDS, [row])


def already_collected() -> set:
    if not CSV_PATH.exists():
        return set()
    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        return {r["id"] for r in csv.DictReader(f) if r.get("status") == "ok"}


def folder_for_saved(vid: str) -> str:
    if not CSV_PATH.exists():
        return ""
    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("id") == vid and r.get("status") == "ok":
                return r.get("folder", "")
    return ""


def comments_done() -> set:
    return set(COMMENTS_LOG.read_text(encoding="utf-8").split()) if COMMENTS_LOG.exists() else set()


def mark_comments_done(vid: str):
    with lock, open(COMMENTS_LOG, "a", encoding="utf-8") as f:
        f.write(vid + "\n")


def captions_done() -> set:
    return set(CAPTIONS_LOG.read_text(encoding="utf-8").split()) if CAPTIONS_LOG.exists() else set()


def mark_captions_done(vid: str):
    with lock, open(CAPTIONS_LOG, "a", encoding="utf-8") as f:
        f.write(vid + "\n")


def update_metadata_row(vid: str, **fields):
    with lock:
        with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
            rd = csv.DictReader(f)
            rows = list(rd)
        hit = False
        for r in rows:
            if r.get("id") == vid and r.get("status") == "ok":
                r.update(fields)
                hit = True
        if hit:
            with open(CSV_PATH, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)


def count_rows(path) -> int:
    if not path.exists():
        return 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        return max(sum(1 for _ in csv.reader(f)) - 1, 0)


def rel(path) -> str:
    return str(Path(path).relative_to(ROOT))


def vtt_to_text(vtt: str) -> str:
    """Plain transcript from a caption file. YouTube auto-captions repeat each line as they 'roll', so drop repeats."""
    out, recent = [], []
    for block in re.split(r"\n\s*\n", vtt.replace("\r\n", "\n")):
        lines = block.split("\n")
        if not any("-->" in l for l in lines):
            continue
        after = False
        for l in lines:
            if "-->" in l:
                after = True
                continue
            if not after:
                continue
            t = re.sub(r"<[^>]+>", "", l).strip()
            if t and t not in recent:
                out.append(t)
            if t:
                recent = (recent + [t])[-3:]
    return "\n".join(out)


def row_from_info(info, status="ok", video_file="", json_file="", caption_file="", transcript_file="", folder=""):
    desc = info.get("description") or ""
    tags_in_text, _ = extract_tags((info.get("title") or "") + " " + desc)
    ts, _exact = post_time(info)
    url = info.get("webpage_url") or info.get("original_url") or ""
    return {
        "collected_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "id": info.get("id", ""),
        "url": url,
        "folder": folder,
        "creator_handle": info.get("uploader_id") or "",
        "creator_id": info.get("channel_id") or "",
        "creator_name": info.get("uploader") or info.get("channel") or "",
        "creator_subscribers": info.get("channel_follower_count", ""),
        "title": info.get("title") or "",
        "posted_at_utc": utc(ts),
        "description": desc,
        "hashtags": " ".join("#" + t for t in dict.fromkeys(tags_in_text)),
        "tags": "; ".join(info.get("tags") or []),
        "category": "; ".join(info.get("categories") or []),
        "language": info.get("language") or "",
        "duration_sec": info.get("duration", ""),
        "views": info.get("view_count", ""),
        "likes": info.get("like_count", ""),
        "comments": info.get("comment_count", ""),
        "is_short": "/shorts/" in url or info.get("media_type") == "short",
        "live_status": info.get("live_status") or "",
        "video_file": video_file,
        "json_file": json_file,
        "caption_file": caption_file,
        "transcript_file": transcript_file,
        "status": status,
    }


def comment_rows(comments, vid, url):
    rows = []
    for c in comments or []:
        parent = c.get("parent") or "root"
        rows.append({
            "collected_at": time.strftime("%Y-%m-%d %H:%M:%S"), "video_id": vid, "video_url": url,
            "comment_id": c.get("id", ""), "parent_id": "" if parent == "root" else parent,
            "is_reply": parent != "root", "author_name": c.get("author", ""), "author_id": c.get("author_id", ""),
            "author_url": c.get("author_url", ""), "text": c.get("text", ""), "likes": c.get("like_count", ""),
            "posted_approx_utc": utc(c.get("timestamp")), "posted_text": c.get("_time_text", ""),
            "by_video_creator": bool(c.get("author_is_uploader")), "hearted_by_creator": bool(c.get("is_favorited")),
            "verified_author": bool(c.get("author_is_verified")), "pinned": bool(c.get("is_pinned")),
        })
    return rows


# ---------------------------------------------------------------- one folder per video
def unique_video_dir(handle: str, stamp: str, vid: str) -> Path:
    """downloads/<channel>/<post date-time>/ ; adds _2, _3 only if a different video shares the same second."""
    base = OUT / safe_name(handle) / (stamp or "undated")
    cand, n = base, 1
    while cand.exists():
        owner = ""
        try:
            owner = str(json.loads((cand / "details.json").read_text(encoding="utf-8")).get("id", ""))
        except Exception:
            pass
        if owner == str(vid) or not any(cand.iterdir()):
            return cand
        n += 1
        cand = base.with_name(f"{base.name}_{n}")
    return cand


def _move_over(src, dst):
    dst = Path(dst)
    if dst.exists():
        dst.unlink()
    shutil.move(str(src), str(dst))


def place_files(vid, handle, stamp, video_src, caption_srcs, json_data):
    dst = unique_video_dir(handle, stamp, vid)
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "details.json").write_text(json.dumps(json_data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    vfile, caps, transcript = "", [], ""
    if video_src and Path(video_src).exists():
        t = dst / ("video" + Path(video_src).suffix.lower())
        _move_over(video_src, t)
        vfile = rel(t)
    for c in caption_srcs:
        c = Path(c)
        rest = c.name[len(str(vid)):] if c.name.startswith(str(vid)) else c.suffix
        t = dst / ("captions" + rest)
        _move_over(c, t)
        caps.append(rel(t))
    if caps:
        try:
            text = vtt_to_text(Path(ROOT / caps[0]).read_text(encoding="utf-8", errors="replace"))
            if text:
                (dst / "transcript.txt").write_text(text, encoding="utf-8")
                transcript = rel(dst / "transcript.txt")
        except Exception:
            pass
    return dst, vfile, rel(dst / "details.json"), caps, transcript


def write_video_comments(folder: Path, rows: list):
    with open(folder / "comments.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COMMENT_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ---------------------------------------------------------------- downloading
ANSI = re.compile(r"\x1b\[[0-9;]*m|\[\d+(?:;\d+)*m")


def clean_msg(m) -> str:
    return re.sub(r"^ERROR:\s*", "", ANSI.sub("", str(m))).strip()


class Logger:
    def __init__(self, job): self.job = job
    def debug(self, m): pass
    def info(self, m): pass
    def warning(self, m):
        w = self.job.setdefault("warnings", [])
        w.append(clean_msg(m)[:300])
        del w[:-12]
    def error(self, m): self.job["last_error"] = clean_msg(m)[:400]


def make_filter(job, opts):
    max_sec = int(opts.get("max_minutes") or 0) * 60

    def f(info, *, incomplete=False):
        if info.get("live_status") in ("is_live", "is_upcoming"):
            job["skip_reason"] = "livestream (live or upcoming)"
            return job["skip_reason"]
        d = info.get("duration")
        if max_sec and d and d > max_sec:
            job["skip_reason"] = f"longer than {max_sec // 60} minutes ({int(d // 60)} min)"
            return job["skip_reason"]
        return None
    return f


def make_opts(job, opts, comments=False, download=True):
    h = int(opts.get("quality", 720))
    if FFMPEG_DIR:
        fmt = (f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/b[height<={h}][ext=mp4]/"
               f"bv*[height<={h}]+ba/b[height<={h}]/bv*+ba/b")
    else:
        fmt = f"b[height<={h}][ext=mp4]/b[ext=mp4]/b"
    langs = [l.strip() for l in re.split(r"[,\s]+", opts.get("caption_langs", "en")) if re.fullmatch(r"[A-Za-z\-]{1,12}", l.strip())] or ["en"]
    o = {
        "quiet": True, "no_warnings": True, "noplaylist": False, "logger": Logger(job),
        "outtmpl": str(INCOMING / "%(id)s" / "%(id)s.%(ext)s"),
        "format": fmt, "merge_output_format": "mp4",
        "writesubtitles": False, "writeautomaticsub": False,      # captions are fetched separately (see fetch_captions)
        "subtitleslangs": list(dict.fromkeys(x for l in langs for x in ([l] if "-" in l else [l, l + "-orig"]))),
        "subtitlesformat": "vtt",
        "sleep_interval": opts.get("delay", 3), "max_sleep_interval": opts.get("delay", 3) + 3,
        "sleep_interval_requests": 1, "sleep_interval_subtitles": 4,
        "retries": 3, "socket_timeout": 30, "ignoreerrors": False, "overwrites": False,
        "match_filter": make_filter(job, opts),
    }
    if JS_RUNTIMES:
        o["js_runtimes"] = JS_RUNTIMES
    if FFMPEG_DIR:
        o["ffmpeg_location"] = FFMPEG_DIR
    if opts.get("limit"):
        o["playlistend"] = int(opts["limit"])
    if opts.get("cookies"):
        o["cookiesfrombrowser"] = ("chrome",)
    if comments:
        n = str(int(opts.get("max_comments") or 200))
        replies = bool(opts.get("replies"))
        o["getcomments"] = True
        o["extractor_args"] = {"youtube": {
            "max_comments": [n, "all", "all" if replies else "0", "20" if replies else "0", "all" if replies else "1"],
            "comment_sort": ["new" if opts.get("comment_sort") == "new" else "top"],
        }}
    if not download:
        o["skip_download"] = True
    return o


def probe_opts(job, opts, **extra):
    """Options for looking a video up WITHOUT downloading it. yt-dlp still runs format selection during a lookup, so a
    picky selector can fail the lookup before any download starts. Lookups therefore select nothing and ignore a
    missing-formats error; the download step deals with formats itself."""
    o = make_opts(job, opts, download=False)
    o.pop("format", None)
    o.pop("match_filter", None)
    o["ignore_no_formats_error"] = True
    o.update(extra)
    return o


def describe_formats(job, url, opts) -> str:
    """What YouTube actually offered for a video (used to explain a 'no formats' failure)."""
    try:
        with yt_dlp.YoutubeDL(probe_opts(job, opts)) as ydl:
            info = ydl.extract_info(url, download=False) or {}
    except Exception:
        return ""
    fm = info.get("formats") or []
    if not fm:
        return "YouTube offered no formats at all for this video."
    video = sum(1 for f in fm if f.get("vcodec") not in (None, "none"))
    audio = sum(1 for f in fm if f.get("acodec") not in (None, "none") and f.get("vcodec") in (None, "none"))
    pics = sum(1 for f in fm if str(f.get("format_id", "")).startswith("sb") or f.get("ext") == "mhtml")
    best = max((f.get("height") or 0 for f in fm), default=0)
    return (f"YouTube offered {len(fm)} formats: {video} with video" + (f" (up to {best}p)" if best else "")
            + f", {audio} audio-only, {pics} thumbnail-only.")


SLIM_SKIP = ("formats", "requested_formats", "requested_downloads", "http_headers", "thumbnails",
             "automatic_captions", "subtitles", "requested_subtitles", "comments", "heatmap",
             "_format_sort_fields", "storyboards")


def _wait(job, seconds):
    """Sleep, but stay responsive to the Stop button."""
    for _ in range(int(seconds)):
        if job["cancel"]:
            return
        time.sleep(1)


def fetch_captions(job, url, vid, opts):
    """Captions come in their own step so a YouTube rate limit (HTTP 429) can never cost you the video.
    Returns "" on success, otherwise a short reason."""
    po = probe_opts(job, opts, writesubtitles=True, writeautomaticsub=True, skip_download=True)
    msg = ""
    for wait in (0, 20, 60):
        if wait:
            job["note"] = f"YouTube is limiting caption requests. Waiting {wait} seconds, then trying again..."
            _wait(job, wait)
            if job["cancel"]:
                break
        job["last_error"] = ""
        try:
            with yt_dlp.YoutubeDL(po) as ydl:
                ydl.extract_info(url, download=True)
            job["note"] = ""
            return ""
        except Exception as e:
            msg = friendly(str(job.get("last_error") or e))
            if "429" not in msg and "Too Many Requests" not in msg:
                break
    job["note"] = ""
    if "429" in msg or "Too Many Requests" in msg:
        return "YouTube rate-limited the caption download (HTTP 429). The video was saved; wait a while and re-run for captions"
    return msg[:140]


def extract_and_download(job, url, opts, comments):
    """Download with our quality choice; if YouTube offers nothing that matches it, fall back to yt-dlp's own default
    choice, then to 'best'. Only a 'format not available' error triggers a fallback; anything else is raised at once."""
    last = None
    steps = ("ours", "default", "best") if FFMPEG_DIR else ("ours", "best")      # "default" needs ffmpeg to join streams
    for step in steps:
        o = make_opts(job, opts, comments=comments)
        if step == "default":
            o.pop("format", None)
        elif step == "best":
            o["format"] = "best/bv*+ba" if FFMPEG_DIR else "best"
        job["last_error"] = ""
        try:
            with yt_dlp.YoutubeDL(o) as ydl:
                return ydl.extract_info(url, download=True)
        except Exception as e:
            last = e
            msg = (str(job.get("last_error") or e)).lower()
            if "requested format is not available" not in msg:
                raise
    raise last


def download_video(job, url, vid, opts, with_comments):
    """Download one video into its own folder. Returns (info, video_file, comment_count or None, note)."""
    note = ""
    job["skip_reason"] = ""
    full = None
    try:
        full = extract_and_download(job, url, opts, with_comments)
    except Exception as e:
        shown = str(job.get("last_error") or e).lower()
        gone = ("video unavailable", "private video", "members-only", "members only", "sign in", "not a bot", "requested format is not available",
                "this video is not available", "has been removed", "terminated", "age-restricted", "confirm your age")
        if not with_comments or any(k in shown for k in gone):      # the whole video is the problem, not the comments
            raise
        # The comment part is the likeliest thing to break; retry the video alone so it isn't lost.
        note = "comments failed: " + friendly(str(job.get("last_error") or e))[:120]
        with_comments = False
        job["last_error"] = ""
        full = extract_and_download(job, url, opts, False)
    if full is None:
        raise SkipVideo(job.get("skip_reason") or "skipped by filter")
    if full.get("entries"):
        full = next(iter(full["entries"]))
    vid = full.get("id", vid)
    rd = (full.get("requested_downloads") or [{}])[0]
    reported = rd.get("filepath") or rd.get("_filename")
    inc = Path(reported).parent if reported and Path(reported).exists() else INCOMING / str(vid)
    video_src = Path(reported) if reported and Path(reported).exists() else next(
        (f for f in inc.glob(f"{vid}.*") if f.suffix.lower() in (".mp4", ".webm", ".mkv", ".mov", ".m4v")), None)
    if opts.get("captions"):
        cap_problem = fetch_captions(job, url, vid, opts)
        if cap_problem:
            note = (note + "; " if note else "") + "captions failed: " + cap_problem
        else:
            mark_captions_done(vid)
    caps = sorted(f for f in inc.glob(f"{vid}.*") if f.suffix.lower() in (".vtt", ".srt"))

    slim = {k: v for k, v in full.items() if k not in SLIM_SKIP}
    slim["scraped_at"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())   # when we collected it (UTC)
    ts, exact = post_time(full)
    if ts and not slim.get("timestamp"):
        slim["timestamp"] = ts            # lets Coding Desk show a post date even when YouTube gave only a date
    stamp = (time.strftime("%Y-%m-%d_%H-%M-%S", time.gmtime(ts)) if exact else
             (utc(ts)[:10] + "_" + slug(full.get("title")) if ts else "undated_" + slug(full.get("title"))))
    folder, vfile, jfile, capnew, transcript = place_files(vid, creator_folder(full), stamp, video_src, caps, slim)
    shutil.rmtree(inc, ignore_errors=True)
    append_csv(row_from_info(full, "ok", vfile, jfile, ";".join(capnew), transcript, rel(folder)))

    n = None
    if with_comments:
        rows = comment_rows(full.get("comments"), vid, full.get("webpage_url") or url)
        n = len(rows)
        if rows:
            append_rows(COMMENTS_CSV, COMMENT_FIELDS, rows)
            write_video_comments(folder, rows)
        mark_comments_done(vid)
    return full, vfile, n, note


def comments_only(job, url, vid, opts):
    """Video already saved earlier; fetch just its comments."""
    o = probe_opts(job, opts)
    n = str(int(opts.get("max_comments") or 200))
    o["getcomments"] = True
    o["extractor_args"] = make_opts(job, opts, comments=True)["extractor_args"]
    with yt_dlp.YoutubeDL(o) as ydl:
        info = ydl.extract_info(url, download=False)
    rows = comment_rows((info or {}).get("comments"), vid, url)
    folder = folder_for_saved(vid)
    if rows:
        append_rows(COMMENTS_CSV, COMMENT_FIELDS, rows)
        if folder and (ROOT / folder).is_dir():
            write_video_comments(ROOT / folder, rows)
    mark_comments_done(vid)
    return len(rows)


def captions_only(job, url, vid, opts):
    """Video already saved earlier; fetch just its captions. Returns (files_added, problem)."""
    rel_folder = folder_for_saved(vid)
    folder = ROOT / rel_folder if rel_folder else None
    if not folder or not folder.is_dir():
        return 0, ""
    if any(folder.glob("captions*")):             # already has them (e.g. saved by an earlier run)
        mark_captions_done(vid)
        return 0, ""
    problem = fetch_captions(job, url, vid, opts)
    if problem:
        return 0, problem
    inc = INCOMING / str(vid)
    caps = sorted(f for f in inc.glob(f"{vid}.*") if f.suffix.lower() in (".vtt", ".srt"))
    moved = []
    for c in caps:
        t = folder / ("captions" + c.name[len(str(vid)):])
        _move_over(c, t)
        moved.append(rel(t))
    transcript = ""
    if moved:
        try:
            text = vtt_to_text((ROOT / moved[0]).read_text(encoding="utf-8", errors="replace"))
            if text:
                (folder / "transcript.txt").write_text(text, encoding="utf-8")
                transcript = rel(folder / "transcript.txt")
        except Exception:
            pass
        update_metadata_row(vid, caption_file=";".join(moved), transcript_file=transcript)
    shutil.rmtree(inc, ignore_errors=True)
    mark_captions_done(vid)
    return len(moved), ""


def collect_one(job, stub, opts):
    """One video: file + metadata (+ comments). A failure never stops the batch."""
    vid = stub.get("id", "")
    url = stub.get("webpage_url") or stub.get("url") or ""
    if not url.startswith("http") and vid:
        url = f"https://www.youtube.com/watch?v={vid}"
    want_comments = bool(opts.get("comments"))
    skipped = opts.get("skip_existing", True) and vid in already_collected()
    job["warnings"], job["format_summary"] = [], ""      # yt-dlp's warnings for THIS video (they explain failures)
    status, desc, vfile, notes = "ok", (stub.get("title") or "")[:80], "", []

    try:
        if not skipped:
            full, vfile, n, note = download_video(job, url, vid, opts, want_comments)
            vid = full.get("id", vid)
            desc = (full.get("title") or "")[:80]
            if n is not None:
                notes.append(f"{n} comments" + (f" (YouTube reports about {full['comment_count']})" if full.get("comment_count") else ""))
            if note:
                notes.append(note)
        else:                                    # saved earlier: only add what's missing
            added, problems, did_c, did_k = [], [], False, False
            vfile = folder_for_saved(vid)
            if want_comments and vid not in comments_done():
                added.append(f"{comments_only(job, url, vid, opts)} comments")
                did_c = True
            if opts.get("captions") and vid not in captions_done():
                n_caps, problem = captions_only(job, url, vid, opts)
                if problem:
                    problems.append("captions failed: " + problem)
                elif n_caps:
                    added.append(f"{n_caps} caption file{'s' if n_caps != 1 else ''}")
                    did_k = True
            if did_c or did_k:
                status = "updated" if (did_c and did_k) else "comments-only" if did_c else "captions-only"
                desc = "video was already saved earlier, not downloaded again"
                notes.extend(added + problems)
            else:
                status = "skipped (already collected)"
                notes.extend(problems)
    except SkipVideo as e:
        status = "skipped (" + str(e) + ")"
    except Exception as e:
        if "requested format is not available" in str(job.get("last_error") or e).lower() and url:
            job["format_summary"] = describe_formats(job, url, opts)
        msg = friendly(str(job.get("last_error") or e), job)
        status = "failed: " + msg
        job["failed"] += 1
        append_csv({"collected_at": time.strftime("%Y-%m-%d %H:%M:%S"), "id": vid, "url": url, "status": status})
    if notes:
        desc = (desc + "  | " if desc else "") + "; ".join(notes)
    job["items"].append({"id": vid or "?", "status": status, "desc": desc, "file": vfile})


def list_videos(job, url, opts, depth=0):
    """Expand a link into video stubs: a single video, or the videos of a channel / playlist / search."""
    po = probe_opts(job, opts, extract_flat="in_playlist")
    limit = int(job.get("limits", {}).get(url) or opts.get("limit") or 0) or 10_000
    po["playlistend"] = limit
    is_search = url.startswith("ytsearch") or "youtube.com/results?" in url
    with yt_dlp.YoutubeDL(po) as ydl:
        info = ydl.extract_info(url, download=False)
    entries = info.get("entries")
    if entries is None:
        return [info], False
    out = []
    for e in entries:
        if not e:
            continue
        nested = e.get("_type") == "playlist" or e.get("ie_key") == "YoutubeTab" or "/playlist?list=" in (e.get("url") or "")
        if nested:
            if depth < 2 and not is_search and e.get("url"):
                out += list_videos(job, e["url"], opts, depth + 1)[0]
        else:
            out.append(e)
        if len(out) >= limit:
            break
    return out[:limit], True


def run_job(job):
    job["status"] = "running"
    opts = job["opts"]
    for url in job["urls"]:
        if job["cancel"]:
            break
        job["current"] = url
        try:
            targets, many = list_videos(job, url, opts)
            if many:
                job["note"] = f"Found {len(targets)} videos."
            for t in targets:
                if job["cancel"]:
                    break
                job["current"] = t.get("url") or t.get("webpage_url") or url
                collect_one(job, t, opts)
                job["done"] += 1
                time.sleep(max(0, opts.get("delay", 3) * 0.5))
        except Exception as e:
            job["items"].append({"id": "-", "status": "failed: " + friendly(str(job.get("last_error") or e), job), "desc": url})
            job["failed"] += 1
    job["status"] = "cancelled" if job["cancel"] else "finished"
    job["current"] = ""


def worker_loop():
    while True:
        queue_event.wait()
        queue_event.clear()
        while True:
            with lock:
                pending = [jobs[j] for j in job_order if jobs[j]["status"] == "queued"]
            if not pending:
                break
            run_job(pending[0])


# ---------------------------------------------------------------- web
INDEX_HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>YouTube Collector</title>
<style>
  :root {
    --bg: #eef1f4; --panel: #ffffff; --ink: #14202b; --muted: #5a6876; --line: #cbd3db;
    --accent: #0e7c86; --accent-ink: #ffffff; --ok: #1d7a46; --bad: #b4412f; --warn: #8a6100;
    --mono: ui-monospace, "SF Mono", "Cascadia Mono", Menlo, Consolas, monospace;
    --sans: "Avenir Next", "Segoe UI", system-ui, -apple-system, Roboto, sans-serif;
  }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#10171d; --panel:#18222b; --ink:#e6edf3; --muted:#9aa8b5; --line:#2b3948; --accent:#37b4bf; --accent-ink:#06191b; --ok:#4cc486; --bad:#ef8a78; --warn:#e0b04a; }
  }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--ink); font-family:var(--sans); line-height:1.5; }
  main { max-width: 900px; margin: 0 auto; padding: 40px 20px 80px; }
  h1 { font-size: 30px; font-weight: 700; letter-spacing: -0.02em; margin: 0 0 6px; }
  .sub { color: var(--muted); margin: 0 0 28px; max-width: 62ch; }
  .panel { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 20px; margin-bottom: 22px; }
  label.big { display:block; font-weight:600; margin-bottom:8px; }
  textarea {
    width:100%; min-height: 130px; resize: vertical; padding: 12px 14px; font: 14px/1.5 var(--mono);
    color: var(--ink); background: var(--bg); border:1px solid var(--line); border-radius: 8px;
  }
  textarea:focus, input:focus, select:focus, button:focus-visible { outline: 3px solid color-mix(in srgb, var(--accent) 45%, transparent); outline-offset: 1px; }
  .opts { display:grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px 24px; margin: 16px 0 6px; font-size: 14px; }
  .opts label { display:flex; gap:8px; align-items:flex-start; }
  .opts input[type=checkbox] { margin-top: 4px; }
  .opts .num { display:flex; gap:8px; align-items:center; }
  input[type=number] { width: 72px; padding:6px 8px; border:1px solid var(--line); border-radius:6px; background:var(--bg); color:var(--ink); font: inherit; }
  small.hint { display:block; color: var(--muted); font-size: 12.5px; }
  .row { display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin-top: 16px; }
  button { font: inherit; font-weight:600; padding: 10px 18px; border-radius: 8px; border:1px solid var(--line); background: var(--panel); color: var(--ink); cursor:pointer; }
  button.primary { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); }
  button:disabled { opacity: .5; cursor: not-allowed; }
  .banner { border:1px solid var(--warn); color:var(--warn); background:color-mix(in srgb, var(--warn) 10%, transparent); border-radius:10px; padding:12px 16px; margin-bottom:18px; font-size:14px; }
  input[type=text] { padding:8px 10px; border:1px solid var(--line); border-radius:6px; background:var(--bg); color:var(--ink); font:inherit; }
  .search { display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin-top:14px; font-size:14px; }
  .search input[type=text] { flex:1; min-width:220px; }
  .search label { display:flex; gap:6px; align-items:center; }
  select { padding:6px 8px; border:1px solid var(--line); border-radius:6px; background:var(--bg); color:var(--ink); font:inherit; }
  .msg { font-size: 14px; color: var(--bad); margin-top: 10px; min-height: 1.2em; }
  h2 { font-size: 17px; margin: 0 0 12px; }
  .job { border-top: 1px solid var(--line); padding: 14px 0; }
  .job:first-of-type { border-top: 0; padding-top: 0; }
  .jobhead { display:flex; justify-content:space-between; gap:12px; flex-wrap:wrap; font-size:14px; }
  .pill { font-size: 12.5px; padding: 2px 10px; border-radius: 99px; border:1px solid var(--line); color: var(--muted); }
  .pill.running { color: var(--accent); border-color: var(--accent); }
  .pill.finished { color: var(--ok); border-color: var(--ok); }
  .pill.cancelled { color: var(--warn); border-color: var(--warn); }
  .current { font: 12.5px var(--mono); color: var(--muted); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; margin-top:4px; }
  table { width:100%; border-collapse: collapse; margin-top: 10px; font-size: 13.5px; }
  td { padding: 6px 8px 6px 0; border-top: 1px solid var(--line); vertical-align: top; }
  td.st { white-space: nowrap; font-weight: 600; width: 1%; }
  td.st.ok { color: var(--ok); } td.st.fail { color: var(--bad); } td.st.skip { color: var(--muted); }
  td.id { font-family: var(--mono); color: var(--muted); white-space:nowrap; width:1%; }
  .empty { color: var(--muted); font-size: 14px; }
  .foot { color: var(--muted); font-size: 13px; }
  .foot code { font-family: var(--mono); font-size: 12.5px; }
  details { margin-top: 10px; font-size: 14px; }
  summary { cursor: pointer; color: var(--accent); }
</style>
</head>
<body>
<main>
  <div id="jsbanner" class="banner" hidden role="alert"></div>
  <h1>YouTube Collector</h1>
  <p class="sub">Paste YouTube links, or search by keyword. This saves each video, its details, captions and transcript, and a row in one spreadsheet. Everything stays on this computer.</p>

  <section class="panel">
    <label class="big" for="urls">YouTube links, one per line</label>
    <textarea id="urls" placeholder="https://www.youtube.com/watch?v=...&#10;https://www.youtube.com/shorts/...&#10;https://www.youtube.com/@channelname&#10;https://www.youtube.com/playlist?list=...&#10;https://youtu.be/..."></textarea>
    <div class="search">
      <label for="sq" style="font-weight:600">Or search YouTube for</label>
      <input type="text" id="sq" placeholder="e.g. SAVE Act married women">
      <span>up to</span><input type="number" id="sn" value="20" min="1" max="200">
      <label><input type="checkbox" id="sdate"> newest first</label>
    </div>
    <div class="opts">
      <label><input type="checkbox" id="captions" checked><span>Also save captions and a plain-text transcript<small class="hint">Uses YouTube's own captions, including auto-generated ones.</small></span></label>
      <div class="num"><span>Caption languages</span><input type="text" id="langs" value="en" style="width:90px"></div>
      <label><input type="checkbox" id="comments"><span>Also collect comments<small class="hint">Saved to comments.csv and to each video's folder. No login needed.</small></span></label>
      <div class="num"><span>Max comments per video</span><input type="number" id="maxc" value="200" min="1" max="10000" style="width:84px"></div>
      <div class="num"><span>Which comments</span><select id="csort"><option value="top">Top (most popular first)</option><option value="new">Newest first</option></select></div>
      <label><input type="checkbox" id="replies"><span>Include replies<small class="hint">Up to 20 per comment. Counts toward the max above.</small></span></label>
      <div class="num"><span>Video quality</span><select id="quality"><option value="720">Up to 720p</option><option value="480">Up to 480p</option><option value="360">360p (smallest)</option></select></div>
      <div class="num"><span>Skip videos longer than (minutes, 0 = no limit)</span><input type="number" id="maxmin" value="60" min="0" max="1000"></div>
      <div class="num"><span>Max videos per channel, playlist or search</span><input type="number" id="limit" value="30" min="1" max="500"></div>
      <div class="num"><span>Pause between videos (seconds)</span><input type="number" id="delay" value="3" min="1" max="30"></div>
      <label><input type="checkbox" id="skip" checked><span>Skip videos I've already collected<small class="hint">Safe to re-run the same list.</small></span></label>
      <label><input type="checkbox" id="cookies"><span>Use my Chrome login (only if YouTube asks you to sign in)<small class="hint">Off by default. Reads cookies from Chrome on this computer only. Use a research account, not your personal one.</small></span></label>
    </div>
    <div class="row">
      <button class="primary" id="go">Start collecting</button>
      <button id="folder">Open downloads folder</button>
      <button id="csv">Download metadata.csv</button>
      <button id="ccsv">Download comments.csv</button>
    </div>
    <div class="msg" id="msg" role="alert"></div>
  </section>

  <section class="panel">
    <h2>Progress</h2>
    <div id="jobs"><p class="empty">Nothing running yet. Paste links or type keywords above and press Start collecting.</p></div>
  </section>

  <p class="foot" id="foot"></p>
  <p class="foot" id="where"></p>
  <details>
    <summary>If downloads keep failing</summary>
    <p class="foot">YouTube changes often and sometimes asks automated tools to prove they're not a bot. Try, in order: (1) quit and re-run the start script and answer y to update the downloader; (2) make sure Node.js is installed (nodejs.org); (3) raise the pause to 6&ndash;10 seconds and collect fewer videos at once; (4) tick the Chrome login box; (5) wait a while, or switch networks. Cloud servers and VPNs are blocked far more often than home internet.</p>
  </details>
</main>

<script>
const TOKEN = "__TOKEN__";
const H = { "X-Token": TOKEN, "Content-Type": "application/json" };
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

async function api(path, body) {
  const r = await fetch(path, body === undefined ? { headers: H } : { method: "POST", headers: H, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || ("Request failed (" + r.status + ")"));
  return j;
}

$("go").onclick = async () => {
  $("msg").textContent = "";
  try {
    const res = await api("/api/start", {
      urls: $("urls").value,
      opts: { captions: $("captions").checked, caption_langs: $("langs").value, skip_existing: $("skip").checked, cookies: $("cookies").checked,
              limit: +$("limit").value, delay: +$("delay").value, comments: $("comments").checked, max_comments: +$("maxc").value,
              comment_sort: $("csort").value, replies: $("replies").checked, quality: +$("quality").value, max_minutes: +$("maxmin").value },
      search: { q: $("sq").value, n: +$("sn").value, by_date: $("sdate").checked }
    });
    if (res.rejected && res.rejected.length) $("msg").textContent = res.rejected.length + " link(s) ignored because they aren't youtube.com links.";
    $("urls").value = ""; $("sq").value = "";
    poll();
  } catch (e) { $("msg").textContent = e.message; }
};
$("folder").onclick = () => api("/api/open-folder", {}).catch(e => $("msg").textContent = e.message);
async function grab(path, name) {
  try {
    const r = await fetch(path, { headers: H });
    const blob = await r.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name; a.click();
    URL.revokeObjectURL(a.href);
  } catch (e) { $("msg").textContent = e.message; }
}
$("csv").onclick = () => grab("/api/csv", "metadata.csv");
$("ccsv").onclick = () => grab("/api/comments-csv", "comments.csv");

function renderJobs(list) {
  if (!list.length) return;
  $("jobs").innerHTML = list.slice().reverse().map(j => {
    const rows = j.items.slice(-12).reverse().map(i => {
      const failed = i.status.startsWith("failed");
      const cls = failed ? "fail" : ["ok","comments-only","captions-only","updated"].includes(i.status) ? "ok" : "skip";
      const label = failed ? "Failed" : i.status === "ok" ? "Saved" : i.status === "comments-only" ? "Comments added" : i.status === "captions-only" ? "Captions added" : i.status === "updated" ? "Updated" : "Skipped";
      const where = i.file ? `<br><small class="hint">${esc(i.file)}</small>` : "";
      const reason = i.status.startsWith("skipped (") ? i.status.slice(9, -1) : "";
      const text = failed ? i.status.slice(8) : reason ? reason + (i.desc ? " \u00b7 " + i.desc : "") : i.desc;
      return `<tr><td class="st ${cls}">${label}</td><td class="id">${esc(i.id)}</td><td>${esc(text)}${where}</td></tr>`;
    }).join("");
    const active = j.status === "running" || j.status === "queued";
    return `<div class="job">
      <div class="jobhead">
        <span><strong>${esc(j.urls.length)} link${j.urls.length > 1 ? "s" : ""}</strong> started ${esc(j.created)} · ${esc(j.done)} processed, ${esc(j.failed)} failed</span>
        <span>${active ? `<button onclick="cancelJob('${j.id}')">Stop</button> ` : ""}<span class="pill ${esc(j.status)}">${esc(j.status)}</span></span>
      </div>
      ${j.current ? `<div class="current">${esc(j.current)}</div>` : ""}
      ${j.note ? `<small class="hint">${esc(j.note)}</small>` : ""}
      ${rows ? `<table>${rows}</table>` : ""}
    </div>`;
  }).join("");
}
window.cancelJob = id => api("/api/cancel", { id }).then(poll);

async function poll() {
  try {
    const j = await api("/api/jobs");
    renderJobs(j.jobs);
    $("foot").textContent = j.csv_rows + " video row" + (j.csv_rows === 1 ? "" : "s") + " in metadata.csv · " + j.comment_rows + " comment row" + (j.comment_rows === 1 ? "" : "s") + " in comments.csv";
  } catch (e) { $("foot").textContent = "Lost connection to the local app. Is the terminal window still open?"; }
}
api("/api/info").then(i => { if (i.warnings && i.warnings.length) { $("jsbanner").hidden = false; $("jsbanner").innerHTML = i.warnings.map(w => "<div>" + esc(w) + "</div>").join(""); } $("where").innerHTML = `Saving to <code>${esc(i.folder)}</code> · downloader version ${esc(i.yt_dlp)}`; poll(); });
setInterval(poll, 1500);
</script>
</body>
</html>
'''


class Handler(BaseHTTPRequestHandler):
    server_version = "YTC/1.0"

    def log_message(self, *a): pass

    def _host_ok(self):
        return (self.headers.get("Host") or "").split(":")[0].lower() in ("127.0.0.1", "localhost")

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        return self._host_ok() and secrets.compare_digest(self.headers.get("X-Token", ""), TOKEN)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, '{"error":"bad host"}')
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, INDEX_HTML.replace("__TOKEN__", TOKEN), "text/html; charset=utf-8")
        if not self._authed():
            return self._send(403, '{"error":"unauthorized"}')
        if path == "/api/jobs":
            with lock:
                out = [{k: v for k, v in jobs[j].items() if k not in ("opts", "skip_reason", "limits", "warnings", "format_summary")} for j in job_order[-20:]]
            return self._send(200, json.dumps({"jobs": out, "csv_rows": count_rows(CSV_PATH), "comment_rows": count_rows(COMMENTS_CSV)}))
        if path == "/api/csv":
            ensure_csv()
            return self._send(200, CSV_PATH.read_bytes(), "text/csv; charset=utf-8")
        if path == "/api/comments-csv":
            ensure_csv(COMMENTS_CSV, COMMENT_FIELDS)
            return self._send(200, COMMENTS_CSV.read_bytes(), "text/csv; charset=utf-8")
        if path == "/api/info":
            return self._send(200, json.dumps({"folder": str(OUT), "yt_dlp": yt_dlp.version.__version__,
                                               "js_warning": JS_WARNING, "warnings": ENV_WARNINGS, "python": ".".join(map(str, py_version())),
                                               "js": sorted(JS_RUNTIMES), "ffmpeg": bool(FFMPEG_DIR)}))
        return self._send(404, '{"error":"not found"}')

    def do_POST(self):
        if not self._authed():
            return self._send(403, '{"error":"unauthorized"}')
        path = urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(min(n, 200_000)) or b"{}")
        except Exception:
            return self._send(400, '{"error":"bad json"}')

        if path == "/api/start":
            raw = [u.strip() for u in re.split(r"[\s,]+", body.get("urls", "")) if u.strip()]
            good, bad = [], []
            for u in raw:
                nu = normalize_url(u)
                (good if nu else bad).append(nu or u)
            s = body.get("search") or {}
            q = re.sub(r"\s+", " ", str(s.get("q", ""))).strip()[:200]
            limits = {}
            if q:
                k = min(max(int(s.get("n", 20) or 20), 1), 200)
                if s.get("by_date"):   # newest first, videos only (a search-results URL with a sort filter)
                    su = "https://www.youtube.com/results?" + urlencode({"search_query": q, "sp": "CAISAhAB"})
                else:
                    su = f"ytsearch{k}:{q}"
                good.append(su)
                limits[su] = k
            if not good:
                return self._send(400, json.dumps({"error": "Paste at least one youtube.com link or type search keywords.", "rejected": bad}))
            if len(good) > 500:
                return self._send(400, '{"error":"Max 500 links per batch."}')
            o = body.get("opts", {})
            opts = {
                "delay": min(max(int(o.get("delay", 3)), 1), 30),
                "limit": min(max(int(o.get("limit", 0) or 0), 0), 500) or None,
                "captions": bool(o.get("captions")),
                "caption_langs": str(o.get("caption_langs", "en"))[:60],
                "cookies": bool(o.get("cookies")),
                "skip_existing": bool(o.get("skip_existing", True)),
                "comments": bool(o.get("comments")),
                "max_comments": min(max(int(o.get("max_comments", 200) or 200), 1), 10000),
                "comment_sort": "new" if o.get("comment_sort") == "new" else "top",
                "replies": bool(o.get("replies")),
                "quality": int(o.get("quality", 720)) if int(o.get("quality", 720)) in (360, 480, 720) else 720,
                "max_minutes": min(max(int(o.get("max_minutes", 0) or 0), 0), 1000),
            }
            jid = secrets.token_hex(4)
            job = {"id": jid, "urls": good, "opts": opts, "status": "queued", "items": [], "done": 0, "failed": 0,
                   "current": "", "note": "", "cancel": False, "last_error": "", "skip_reason": "",
                   "limits": limits, "created": time.strftime("%H:%M:%S")}
            with lock:
                jobs[jid] = job
                job_order.append(jid)
            queue_event.set()
            return self._send(200, json.dumps({"id": jid, "accepted": len(good), "rejected": bad}))

        if path == "/api/cancel":
            with lock:
                j = jobs.get(body.get("id"))
                if j:
                    j["cancel"] = True
            return self._send(200, "{}")

        if path == "/api/open-folder":
            OUT.mkdir(exist_ok=True)
            try:
                if sys.platform == "darwin": subprocess.Popen(["open", str(OUT)])
                elif sys.platform.startswith("win"): os.startfile(str(OUT))  # noqa
                else: subprocess.Popen(["xdg-open", str(OUT)])
            except Exception:
                pass
            return self._send(200, "{}")
        return self._send(404, '{"error":"not found"}')


def main():
    OUT.mkdir(exist_ok=True)
    shutil.rmtree(INCOMING, ignore_errors=True)
    ensure_csv()
    threading.Thread(target=worker_loop, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"\nYouTube Collector running at {url}")
    print(f"Saving to: {OUT}")
    print("JavaScript runtime:", ", ".join(JS_RUNTIMES) or "NONE FOUND", "| ffmpeg:", "yes" if FFMPEG_DIR else "NOT FOUND - most downloads will fail")
    print(f"Python {py_version()[0]}.{py_version()[1]} | yt-dlp {yt_dlp.version.__version__}")
    for w in ENV_WARNINGS:
        print("WARNING:", w)
    print("Press Ctrl+C in this window to stop.\n")
    if not os.environ.get("YTC_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
