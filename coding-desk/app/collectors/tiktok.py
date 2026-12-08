"""
TikTok collection for Coding Desk (formerly the separate TikTok Collector app).

Paste TikTok links (videos, @profiles, #hashtag pages, short links). Each video and its details
are saved into library/tiktok/<creator>/, one row per video in library/tiktok/metadata.csv, and
(optionally) the comments into library/tiktok/comments.csv.

  * Only accepts tiktok.com links.
  * Videos: the open-source library yt-dlp. No logins.
  * Comments: opens a SEPARATE Chrome window with its own private profile folder
    (./browser-profile). You log in there yourself; this program never sees your
    password and never touches your normal Chrome profile or cookies.
"""
import atexit
import csv
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

try:
    from . import naming
except ImportError:                     # run outside the package (tests import it both ways)
    import naming

try:
    import yt_dlp
except ImportError:          # Coding Desk still runs; the Collect tab explains how to install it
    yt_dlp = None

APP_DIR = Path(__file__).resolve().parent.parent
ROOT = APP_DIR.parent / "projects" / "main" / "library" / "tiktok"   # replaced by set_home(); videos sit in ROOT/<creator>/
OUT = ROOT
CSV_PATH = ROOT / "metadata.csv"
COMMENTS_CSV = ROOT / "comments.csv"
COMMENTS_LOG = ROOT / "comments_done.txt"
PROFILE_DIR = APP_DIR / "browser-profile"
HIDDEN_JOB_KEYS = ("opts",)


class SkipVideo(Exception):
    """A video we deliberately don't keep (e.g. a photo slideshow, which TikTok serves as audio only)."""

ALLOWED_HOSTS = {"tiktok.com", "www.tiktok.com", "vm.tiktok.com", "vt.tiktok.com", "m.tiktok.com"}

CSV_FIELDS = [
    "collected_at", "id", "url", "creator_handle", "creator_name", "posted_at_utc",
    "description", "hashtags", "mentions", "duration_sec", "views", "likes",
    "comments", "shares", "saves", "sound_title", "sound_artist", "video_file",
    "json_file", "caption_file", "status",
]
COMMENT_FIELDS = [
    "collected_at", "video_id", "video_url", "comment_id", "author_handle", "author_name",
    "text", "likes", "reply_count", "posted_at_utc", "language", "pinned_by_creator",
]

lock = threading.Lock()
jobs = {}          # job_id -> dict
job_order = []     # newest last
queue_event = threading.Event()


# ---------------------------------------------------------------- helpers
def is_tiktok_url(u: str) -> bool:
    try:
        p = urlparse(u.strip())
    except ValueError:
        return False
    return p.scheme in ("http", "https") and (p.hostname or "").lower() in ALLOWED_HOSTS


def extract_tags(text: str):
    text = text or ""
    return (
        re.findall(r"#([^\s#@.,!?;:()\"']+)", text),
        re.findall(r"@([A-Za-z0-9._]+)", text),
    )


def ensure_csv(path=None, fields=CSV_FIELDS):
    path = path or CSV_PATH          # looked up at call time, so it follows set_home()
    if not path.exists():
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            csv.DictWriter(f, fieldnames=fields).writeheader()


def append_rows(path, fields, rows):
    ensure_csv(path, fields)
    with lock, open(path, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        for r in rows:
            w.writerow(r)


def append_csv(row: dict):
    append_rows(CSV_PATH, CSV_FIELDS, [row])


def already_collected() -> set:
    if not CSV_PATH.exists():
        return set()
    with open(CSV_PATH, newline="", encoding="utf-8-sig") as f:
        return {r["id"] for r in csv.DictReader(f) if r.get("status") == "ok"}


def comments_done() -> set:
    if not COMMENTS_LOG.exists():
        return set()
    return set(COMMENTS_LOG.read_text(encoding="utf-8").split())


def mark_comments_done(vid: str):
    with lock, open(COMMENTS_LOG, "a", encoding="utf-8") as f:
        f.write(vid + "\n")


def count_rows(path) -> int:
    if not path.exists():
        return 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        return max(sum(1 for _ in csv.reader(f)) - 1, 0)


def utc(ts):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts)) if ts else ""


def row_from_info(info: dict, status="ok", video_file="", json_file="", caption_file=""):
    desc = info.get("description") or info.get("title") or ""
    tags, mentions = extract_tags(desc)
    uid = info.get("uploader_id") or info.get("uploader") or ""
    return {
        "collected_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "id": info.get("id", ""),
        "url": info.get("webpage_url") or info.get("original_url") or "",
        "creator_handle": uid,
        "creator_name": info.get("channel") or info.get("uploader") or "",
        "posted_at_utc": utc(info.get("timestamp")),
        "description": desc,
        "hashtags": " ".join("#" + t for t in tags),
        "mentions": " ".join("@" + m for m in mentions),
        "duration_sec": info.get("duration", ""),
        "views": info.get("view_count", ""),
        "likes": info.get("like_count", ""),
        "comments": info.get("comment_count", ""),
        "shares": info.get("repost_count", ""),
        "saves": info.get("save_count", ""),
        "sound_title": info.get("track", ""),
        "sound_artist": info.get("artist") or ", ".join(info.get("artists") or []),
        "video_file": video_file,
        "json_file": json_file,
        "caption_file": caption_file,
        "status": status,
    }


def comment_row(c: dict, vid: str, url: str) -> dict:
    u = c.get("user") or {}
    return {
        "collected_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "video_id": c.get("aweme_id") or vid,
        "video_url": url,
        "comment_id": c.get("cid", ""),
        "author_handle": u.get("unique_id", ""),
        "author_name": u.get("nickname", ""),
        "text": c.get("text", ""),
        "likes": c.get("digg_count", ""),
        "reply_count": c.get("reply_comment_total", ""),
        "posted_at_utc": utc(c.get("create_time")),
        "language": c.get("comment_language", ""),
        "pinned_by_creator": bool(c.get("author_pin", False)),
    }


# ---------------------------------------------------------------- comments (real Chrome window)
_pw = None
_ctx = None


def ensure_playwright(job):
    try:
        import playwright.sync_api  # noqa: F401
        return
    except ImportError:
        pass
    job["note"] = "Installing comment tools (one time, about a minute)..."
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "playwright"])
    import importlib
    importlib.invalidate_caches()
    import playwright.sync_api  # noqa: F401


def get_browser(job):
    """One shared Chrome window for the whole session. Always called from the worker thread."""
    global _pw, _ctx
    if _ctx is not None:
        try:
            _ctx.cookies()
            return _ctx
        except Exception:
            _ctx = None
    ensure_playwright(job)
    from playwright.sync_api import sync_playwright
    if _pw is None:
        _pw = sync_playwright().start()
    PROFILE_DIR.mkdir(exist_ok=True)
    kwargs = dict(headless=bool(os.environ.get("TTC_HEADLESS")), viewport={"width": 1280, "height": 860})
    if os.environ.get("TTC_CHROME_PATH"):
        kwargs["executable_path"] = os.environ["TTC_CHROME_PATH"]
        kwargs["args"] = ["--no-sandbox"] if os.environ.get("TTC_NO_SANDBOX") else []
    else:
        kwargs["channel"] = "chrome"
    try:
        _ctx = _pw.chromium.launch_persistent_context(str(PROFILE_DIR), **kwargs)
    except Exception as e:
        raise RuntimeError("Couldn't open Google Chrome. Is it installed? (" + str(e).splitlines()[0][:120] + ")")
    return _ctx


def _close_browser():
    global _ctx, _pw
    try:
        if _ctx: _ctx.close()
        if _pw: _pw.stop()
    except Exception:
        pass


atexit.register(_close_browser)


def has_session(ctx) -> bool:
    try:
        return any(c["name"] in ("sessionid", "sessionid_ss") for c in ctx.cookies("https://www.tiktok.com"))
    except Exception:
        return False


def import_browser_cookies(ctx, browser="firefox"):
    """Copy ONLY the tiktok.com cookies from your own browser into this app's Chrome window.
    Reads them locally via yt-dlp's cookie reader; nothing is sent anywhere."""
    from yt_dlp.cookies import extract_cookies_from_browser
    jar = extract_cookies_from_browser(browser)
    out = []
    for c in jar:
        if "tiktok" not in (c.domain or ""):
            continue
        d = {"name": c.name, "value": c.value or "", "domain": c.domain,
             "path": c.path or "/", "secure": bool(c.secure)}
        if c.expires:
            d["expires"] = float(c.expires)
        out.append(d)
    if out:
        ctx.add_cookies(out)
    return len(out)


def ensure_login(job):
    ctx = get_browser(job)
    if os.environ.get("TTC_SKIP_LOGIN") or has_session(ctx):
        return ctx
    # 1) Easiest: reuse the TikTok login you already have in Firefox.
    try:
        if import_browser_cookies(ctx, "firefox") and has_session(ctx):
            job["note"] = "Using the TikTok login from your Firefox. Saved for next time."
            return ctx
    except Exception:
        pass
    # 2) Otherwise log in by hand in the Chrome window. Google sign-in is blocked in automated windows.
    page = ctx.new_page()
    try:
        page.goto("https://www.tiktok.com/login", timeout=45000)
    except Exception:
        pass
    job["note"] = ("Log in in the Chrome window using QR code, phone, or email/username. "
                   "Do NOT use 'Continue with Google': Google blocks it here. Waiting up to 5 minutes.")
    deadline = time.time() + 300
    while time.time() < deadline and not job["cancel"] and not has_session(ctx):
        time.sleep(2)
    try:
        page.close()
    except Exception:
        pass
    if not has_session(ctx):
        raise RuntimeError("Not logged in. TikTok only shows comments to logged-in accounts.")
    job["note"] = "Logged in. Your session is saved in the browser-profile folder for next time."
    return ctx


SCROLL_JS = """
() => {
  const first = document.querySelector('[data-e2e="comment-level-1"]');
  let el = first;
  while (el && el !== document.body) {
    const s = getComputedStyle(el);
    if ((s.overflowY === 'auto' || s.overflowY === 'scroll') && el.scrollHeight > el.clientHeight) {
      el.scrollTop = el.scrollHeight; return 'container';
    }
    el = el.parentElement;
  }
  window.scrollTo(0, document.body.scrollHeight);
  return first ? 'window' : 'no-comments-visible';
}
"""


def collect_comments(job, url, vid, opts):
    """Open the video in the Chrome window, scroll the comment list, and capture what TikTok sends."""
    max_c = int(opts.get("max_comments") or 200)
    delay = opts.get("delay", 3)
    ctx = ensure_login(job)
    page = ctx.new_page()
    pending, got = [], {}
    state = {"has_more": True, "total": None, "empty": 0}

    def on_response(resp):
        u = resp.url
        if "/api/comment/list/" in u and "/reply/" not in u:
            pending.append(resp)

    def drain():
        while pending:
            r = pending.pop(0)
            try:
                data = r.json()
            except Exception:
                state["empty"] += 1
                continue
            for c in data.get("comments") or []:
                cid = c.get("cid")
                if cid and cid not in got:
                    got[cid] = comment_row(c, vid, url)
            if "has_more" in data:
                state["has_more"] = bool(data["has_more"])
            if data.get("total") is not None:
                state["total"] = data["total"]

    try:
        page.on("response", on_response)
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(3500)
        try:  # if the comment panel is collapsed, open it
            if page.locator('[data-e2e="comment-level-1"]').count() == 0:
                page.locator('[data-e2e="comment-icon"]').first.click(timeout=2500)
                page.wait_for_timeout(1500)
        except Exception:
            pass
        drain()
        stall, last, deadline = 0, -1, time.time() + 240
        while len(got) < max_c and stall < 6 and not job["cancel"] and time.time() < deadline:
            try:
                page.evaluate(SCROLL_JS)
                page.mouse.move(900, 500)
                page.mouse.wheel(0, 1800)
            except Exception:
                pass
            page.wait_for_timeout(int((delay * 0.4 + 1.0) * 1000))
            drain()
            if len(got) == last:
                stall += 1
            else:
                stall, last = 0, len(got)
            if not state["has_more"] and stall >= 2:
                break
    finally:
        try:
            page.close()
        except Exception:
            pass

    if not got and state["empty"]:
        raise RuntimeError("TikTok returned no comments. Check the Chrome window for a puzzle or login prompt, then retry.")
    rows = list(got.values())[:max_c]
    if rows:
        append_rows(COMMENTS_CSV, COMMENT_FIELDS, rows)
    mark_comments_done(vid)
    return len(rows), state["total"]


# ---------------------------------------------------------------- video worker
class Logger:
    def __init__(self, job): self.job = job
    def debug(self, m): pass
    def info(self, m): pass
    def warning(self, m): pass
    def error(self, m): self.job["last_error"] = str(m)[:300]


def make_opts(job, opts):
    base = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": False,
        "logger": Logger(job),
        "outtmpl": str(OUT / ".incoming" / "%(id)s" / "%(id)s.%(ext)s"),   # filed into a readable folder after download
        "format": "best[ext=mp4]/best",
        "writesubtitles": bool(opts.get("captions")),
        "writeautomaticsub": bool(opts.get("captions")),
        "subtitleslangs": ["all"],
        "sleep_interval_requests": 1,
        "sleep_interval": opts.get("delay", 3),
        "max_sleep_interval": opts.get("delay", 3) + 3,
        "retries": 3,
        "socket_timeout": 30,
        "ignoreerrors": False,
        "overwrites": False,
    }
    if opts.get("limit"):
        base["playlistend"] = int(opts["limit"])
    if opts.get("cookies"):
        base["cookiesfrombrowser"] = ("chrome",)
    return base


def download_video(job, target_url, vid, opts):
    """Download into a temporary folder, then file it as <handle>/<posted time>_<title words>/video.mp4 (see naming.py)."""
    with yt_dlp.YoutubeDL(make_opts(job, opts)) as ydl:
        full = ydl.extract_info(target_url, download=True)
    if full.get("entries"):
        full = next(iter(full["entries"]))
    vid = str(full.get("id", vid))
    inc = OUT / ".incoming" / vid
    if opts.get("captions") and inc.is_dir() and not any(inc.glob(f"{vid}*.vtt")) and not any(inc.glob(f"{vid}*.srt")):
        _retry_captions(job, target_url, opts)       # during long batches TikTok sometimes leaves captions out of the page
    got = sorted(inc.glob(f"{vid}.*")) if inc.is_dir() else []
    video = next((f for f in got if f.suffix.lower() in (".mp4", ".webm", ".mov", ".m4v")), None)
    if not video:
        # Photo slideshows come down as an audio track only (.m4a): there is no video to code, so don't call it saved.
        audio = any(f.suffix.lower() in (".m4a", ".mp3", ".aac") for f in got)
        _drop(inc)
        raise SkipVideo("a photo slideshow (TikTok gives only its audio)" if audio else "no video file was downloaded")
    handle = naming.handle_folder(full.get("uploader") or full.get("uploader_id") or "unknown")   # the @username, not the number
    folder = naming.unique_dir(OUT / handle / naming.video_folder_name(full.get("timestamp"), full.get("description") or full.get("title")), vid)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ("video" + video.suffix.lower())
    if target.exists():
        target.unlink()
    video.replace(target)
    caps = []
    for f in got:
        if f.suffix.lower() in (".vtt", ".srt") and f.exists():
            c = folder / ("captions" + f.name[len(vid):])            # 123.eng-US.vtt -> captions.eng-US.vtt
            f.replace(c); caps.append(str(c.relative_to(ROOT)))
    skip = ("formats", "requested_formats", "requested_downloads", "http_headers", "thumbnails", "_format_sort_fields")
    slim = {k: v for k, v in full.items() if k not in skip}
    slim["scraped_at"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())   # when we collected it (UTC)
    jfile = folder / "details.json"
    jfile.write_text(json.dumps(slim, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    _drop(inc)
    vfile = str(target.relative_to(ROOT))
    append_csv(row_from_info(full, "ok", vfile, str(jfile.relative_to(ROOT)), ";".join(caps)))
    return full, vfile


def _retry_captions(job, target_url, opts):
    """Ask once more for captions only (no video), after a short pause. Never fails the video."""
    try:
        time.sleep(2)
        o = make_opts(job, opts)
        o.update(skip_download=True, sleep_interval=0, max_sleep_interval=0)
        with yt_dlp.YoutubeDL(o) as ydl:
            ydl.extract_info(target_url, download=True)
    except Exception:
        pass


def _drop(folder: Path):
    import shutil
    shutil.rmtree(folder, ignore_errors=True)
    parent = folder.parent
    if parent.name == ".incoming" and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()


def collect_one(job, info, opts):
    """Handle one video: file + metadata, then (optionally) comments. A failure never stops the batch."""
    vid = info.get("id", "")
    page_url = info.get("webpage_url") or info.get("url") or ""
    status, notes, desc, vfile = "ok", [], (info.get("description") or "")[:80], ""
    skipped = opts.get("skip_existing", True) and vid in already_collected()

    if not skipped:
        try:
            full, vfile = download_video(job, page_url, vid, opts)
            vid = full.get("id", vid)
            page_url = full.get("webpage_url") or page_url
            desc = (full.get("description") or "")[:80]
        except SkipVideo as e:
            status = "skipped (" + str(e) + ")"
        except Exception as e:
            msg = str(job.get("last_error") or e)[:200]
            status = "failed: " + msg
            job["failed"] += 1
            append_csv({"collected_at": time.strftime("%Y-%m-%d %H:%M:%S"), "id": vid, "url": page_url, "status": status})

    if opts.get("comments") and vid and vid not in comments_done() and not job["cancel"]:
        try:
            n, total = collect_comments(job, page_url, vid, opts)
            notes.append(f"{n} comments" + (f" (TikTok reports about {total})" if total else ""))
        except Exception as e:
            notes.append("comments failed: " + str(e)[:160])

    if skipped and not notes:
        status = "skipped (already collected)"
    if notes:
        desc = (desc + "  | " if desc else "") + "; ".join(notes)
    job["items"].append({"id": vid or "?", "status": status, "desc": desc, "file": vfile})


def run_job(job):
    job["status"] = "running"
    opts = job["opts"]
    for url in job["urls"]:
        if job["cancel"]:
            break
        job["current"] = url
        try:
            probe_opts = make_opts(job, opts)
            probe_opts["skip_download"] = True
            probe_opts["extract_flat"] = "in_playlist"
            with yt_dlp.YoutubeDL(probe_opts) as ydl:
                info = ydl.extract_info(url, download=False)
            entries = info.get("entries")
            if entries is not None:
                targets = [e for e in entries if e and (e.get("url") or e.get("webpage_url"))]
                job["note"] = f"Found {len(targets)} videos on that page."
            else:
                targets = [info]
            for t in targets:
                if job["cancel"]:
                    break
                job["current"] = t.get("webpage_url") or t.get("url") or url      # the page link, not the temporary video-file address
                collect_one(job, t, opts)
                job["done"] += 1
                time.sleep(max(0, opts.get("delay", 3) * 0.5))
        except Exception as e:
            msg = str(job.get("last_error") or e)[:240]
            job["items"].append({"id": "-", "status": "failed: " + msg, "desc": url})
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


# ---------------------------------------------------------------- used by Coding Desk
_worker_started = False


def set_home(library: Path):
    """Save into another project's library (Coding Desk projects). Only called when no job is running."""
    global ROOT, OUT, CSV_PATH, COMMENTS_CSV, COMMENTS_LOG
    ROOT = Path(library) / "tiktok"
    OUT = ROOT
    CSV_PATH = ROOT / "metadata.csv"
    COMMENTS_CSV = ROOT / "comments.csv"
    COMMENTS_LOG = ROOT / "comments_done.txt"


def busy() -> bool:
    with lock:
        return any(j["status"] in ("queued", "running") for j in jobs.values())


def available() -> bool:
    return yt_dlp is not None


def ensure_worker():
    global _worker_started
    with lock:
        if _worker_started:
            return
        _worker_started = True
    ROOT.mkdir(parents=True, exist_ok=True)
    ensure_csv()
    _on_start()
    threading.Thread(target=worker_loop, daemon=True).start()


def jobs_view():
    with lock:
        out = [{k: v for k, v in jobs[j].items() if k not in HIDDEN_JOB_KEYS} for j in job_order[-20:]]
    return {"jobs": out, "csv_rows": count_rows(CSV_PATH), "comment_rows": count_rows(COMMENTS_CSV)}


def cancel(jid):
    with lock:
        j = jobs.get(jid)
        if j:
            j["cancel"] = True


def csv_bytes() -> bytes:
    ensure_csv()
    return CSV_PATH.read_bytes()


def comments_bytes() -> bytes:
    ensure_csv(COMMENTS_CSV, COMMENT_FIELDS)
    return COMMENTS_CSV.read_bytes()


def open_folder():
    ROOT.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "darwin": subprocess.Popen(["open", str(ROOT)])
        elif sys.platform.startswith("win"): os.startfile(str(ROOT))  # noqa
        else: subprocess.Popen(["xdg-open", str(ROOT)])
    except Exception:
        pass


def _queue(job):
    ensure_worker()
    with lock:
        jobs[job["id"]] = job
        job_order.append(job["id"])
    queue_event.set()


def _on_start():
    pass


def info():
    return {"folder": str(ROOT), "yt_dlp": yt_dlp.version.__version__ if yt_dlp else "", "warnings": []}


def start(body):
    """(http_status, response) for a request to start collecting."""
    raw = str(body.get("urls", ""))
    urls = [u.strip() for u in re.split(r"[\s,]+", raw) if u.strip()]
    good = [u for u in urls if is_tiktok_url(u)]
    bad = [u for u in urls if not is_tiktok_url(u)]
    if not good:
        return 400, {"error": "No valid tiktok.com links found.", "rejected": bad}
    if len(good) > 500:
        return 400, {"error": "Max 500 links per batch."}
    o = body.get("opts", {})
    opts = {
        "delay": min(max(int(o.get("delay", 3)), 1), 30),
        "limit": min(max(int(o.get("limit", 0) or 0), 0), 500) or None,
        "captions": bool(o.get("captions")),
        "cookies": bool(o.get("cookies")),
        "skip_existing": bool(o.get("skip_existing", True)),
        "comments": bool(o.get("comments")),
        "max_comments": min(max(int(o.get("max_comments", 200) or 200), 1), 5000),
    }
    jid = secrets.token_hex(4)
    _queue({"id": jid, "urls": good, "opts": opts, "status": "queued", "items": [], "done": 0,
            "failed": 0, "current": "", "note": "", "cancel": False, "last_error": "",
            "created": time.strftime("%H:%M:%S")})
    return 200, {"id": jid, "accepted": len(good), "rejected": bad}
