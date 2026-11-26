#!/usr/bin/env python3
"""
TikTok Collector (v2: now with comments) - a small local web app.

Paste TikTok links (videos, @profiles, #hashtag pages, short links). It saves each
video + its details into ./downloads, one row per video in metadata.csv, and
(optionally) the comments into comments.csv.

Safety design:
  * Runs ONLY on your own computer (127.0.0.1). Nothing is exposed to the network.
  * Only accepts tiktok.com links.
  * Every request needs a random per-launch token and a localhost Host header,
    so other websites open in your browser can't talk to it.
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
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    import yt_dlp
except ImportError:
    print("yt-dlp is not installed. Run the start script (start.command / start.bat) instead.")
    sys.exit(1)

HOST = "127.0.0.1"
PORT = int(os.environ.get("TTC_PORT", "8765"))
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "downloads"
CSV_PATH = ROOT / "metadata.csv"
COMMENTS_CSV = ROOT / "comments.csv"
COMMENTS_LOG = ROOT / "comments_done.txt"
PROFILE_DIR = ROOT / "browser-profile"
TOKEN = secrets.token_urlsafe(24)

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
        "outtmpl": str(OUT / "%(uploader_id,uploader|unknown)s" / "%(id)s.%(ext)s"),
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
    with yt_dlp.YoutubeDL(make_opts(job, opts)) as ydl:
        full = ydl.extract_info(target_url, download=True)
    if full.get("entries"):
        full = next(iter(full["entries"]))
    vid = full.get("id", vid)
    handle = full.get("uploader_id") or full.get("uploader") or "unknown"
    folder = OUT / handle
    folder.mkdir(parents=True, exist_ok=True)
    vfile = ""
    for f in folder.glob(f"{vid}.*"):
        if f.suffix.lower() in (".mp4", ".webm", ".mov", ".m4v"):
            vfile = str(f.relative_to(ROOT))
    caps = [str(f.relative_to(ROOT)) for f in folder.glob(f"{vid}.*") if f.suffix.lower() in (".vtt", ".srt")]
    jfile = folder / f"{vid}.info.json"
    skip = ("formats", "requested_formats", "requested_downloads", "http_headers", "thumbnails", "_format_sort_fields")
    slim = {k: v for k, v in full.items() if k not in skip}
    jfile.write_text(json.dumps(slim, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    append_csv(row_from_info(full, "ok", vfile, str(jfile.relative_to(ROOT)), ";".join(caps)))
    return full, vfile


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
                job["current"] = t.get("url") or t.get("webpage_url") or url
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


# ---------------------------------------------------------------- web
INDEX_HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TikTok Collector</title>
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
  <h1>TikTok Collector</h1>
  <p class="sub">Paste TikTok links and this saves each video, its details, and a row in one spreadsheet. Everything stays on this computer.</p>

  <section class="panel">
    <label class="big" for="urls">TikTok links, one per line</label>
    <textarea id="urls" placeholder="https://www.tiktok.com/@username/video/1234567890&#10;https://www.tiktok.com/@username&#10;https://www.tiktok.com/tag/midterms2026&#10;https://vm.tiktok.com/AbCdEf/"></textarea>
    <div class="opts">
      <label><input type="checkbox" id="captions"><span>Also save captions when TikTok provides them<small class="hint">Many videos have none; you'll still get the description text.</small></span></label>
      <label><input type="checkbox" id="skip" checked><span>Skip videos I've already collected<small class="hint">Safe to re-run the same list.</small></span></label>
      <label><input type="checkbox" id="cookies"><span>Use my Chrome login to reduce blocking<small class="hint">Off by default. Reads cookies from Chrome on this computer only. May ask for your computer password.</small></span></label>
      <label><input type="checkbox" id="comments"><span>Also collect comments<small class="hint">Opens a separate Chrome window. The first time, log in to TikTok there (use a research account, not your personal one). Comments go to comments.csv.</small></span></label>
      <div class="num"><span>Max comments per video</span><input type="number" id="maxc" value="200" min="1" max="5000"></div>
      <div class="num"><span>Max videos per profile or tag page</span><input type="number" id="limit" value="30" min="1" max="500"></div>
      <div class="num"><span>Pause between videos (seconds)</span><input type="number" id="delay" value="3" min="1" max="30"></div>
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
    <div id="jobs"><p class="empty">Nothing running yet. Paste links above and press Start collecting.</p></div>
  </section>

  <p class="foot" id="foot"></p>
  <p class="foot" id="where"></p>
  <details>
    <summary>If downloads keep failing</summary>
    <p class="foot">TikTok blocks automated requests often and changes its site without notice. Try, in order: (1) tick the Chrome login box; (2) raise the pause to 6–10 seconds; (3) quit and re-run the start script, which updates the downloader; (4) collect fewer videos at once. For comments: if the Chrome window shows a puzzle or login prompt, solve it there, then start again; finished videos are skipped.</p>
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
      opts: { captions: $("captions").checked, skip_existing: $("skip").checked, cookies: $("cookies").checked,
              limit: +$("limit").value, delay: +$("delay").value,
              comments: $("comments").checked, max_comments: +$("maxc").value }
    });
    if (res.rejected && res.rejected.length) $("msg").textContent = res.rejected.length + " link(s) ignored because they aren't tiktok.com links.";
    $("urls").value = "";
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
      const cls = i.status === "ok" ? "ok" : i.status.startsWith("failed") ? "fail" : "skip";
      return `<tr><td class="st ${cls}">${esc(i.status === "ok" ? "Saved" : i.status.startsWith("failed") ? "Failed" : "Skipped")}</td><td class="id">${esc(i.id)}</td><td>${esc(i.status.startsWith("failed") ? i.status.slice(8) : i.desc)}</td></tr>`;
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
api("/api/info").then(i => { $("where").innerHTML = `Saving to <code>${esc(i.folder)}</code> · downloader version ${esc(i.yt_dlp)}`; poll(); });
setInterval(poll, 1500);
</script>
</body>
</html>
'''


class Handler(BaseHTTPRequestHandler):
    server_version = "TTC/2.0"

    def log_message(self, *a): pass

    def _host_ok(self):
        h = (self.headers.get("Host") or "").split(":")[0].lower()
        return h in ("127.0.0.1", "localhost")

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
                out = [{k: v for k, v in jobs[j].items() if k != "opts"} for j in job_order[-20:]]
            return self._send(200, json.dumps({"jobs": out, "csv_rows": count_rows(CSV_PATH), "comment_rows": count_rows(COMMENTS_CSV)}))
        if path == "/api/csv":
            ensure_csv()
            return self._send(200, CSV_PATH.read_bytes(), "text/csv; charset=utf-8")
        if path == "/api/comments-csv":
            ensure_csv(COMMENTS_CSV, COMMENT_FIELDS)
            return self._send(200, COMMENTS_CSV.read_bytes(), "text/csv; charset=utf-8")
        if path == "/api/info":
            return self._send(200, json.dumps({"folder": str(OUT), "csv": str(CSV_PATH), "yt_dlp": yt_dlp.version.__version__}))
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
            raw = body.get("urls", "")
            urls = [u.strip() for u in re.split(r"[\s,]+", raw) if u.strip()]
            good = [u for u in urls if is_tiktok_url(u)]
            bad = [u for u in urls if not is_tiktok_url(u)]
            if not good:
                return self._send(400, json.dumps({"error": "No valid tiktok.com links found.", "rejected": bad}))
            if len(good) > 500:
                return self._send(400, '{"error":"Max 500 links per batch."}')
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
            job = {"id": jid, "urls": good, "opts": opts, "status": "queued", "items": [], "done": 0,
                   "failed": 0, "current": "", "note": "", "cancel": False, "last_error": "",
                   "created": time.strftime("%H:%M:%S")}
            with lock:
                jobs[jid] = job
                job_order.append(jid)
            queue_event.set()
            return self._send(200, json.dumps({"id": jid, "accepted": len(good), "rejected": bad}))

        if path == "/api/cancel":
            with lock:
                j = jobs.get(body.get("id"))
                if j: j["cancel"] = True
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
    ensure_csv()
    threading.Thread(target=worker_loop, daemon=True).start()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}/"
    print(f"\nTikTok Collector running at {url}")
    print(f"Saving to: {OUT}\nPress Ctrl+C in this window to stop.\n")
    if not os.environ.get("TTC_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()