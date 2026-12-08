"""How downloaded videos are named: one readable folder per video, the same for every platform.

    library/<platform>/<creator handle>/<posted date-time UTC>_<first words of the title>/
        video.mp4   details.json   captions.<lang>.vtt   transcript.txt   comments.csv

e.g. library/youtube/48news/2026-02-02_23-37-51_chuck-schumer-says-the-save-act/video.mp4

Unique: a creator plus the exact second a video was posted identifies it, and a -2, -3 is added in the rare case two
share it. The platform's own video id stays in details.json and metadata.csv. Readable and searchable: sort by name
for date order; search the title words in Finder or Explorer.
"""
import json
import re
import time
import unicodedata
from pathlib import Path

_DROP = re.compile(r"https?://\S+|[#@][\w.]+")       # links, #hashtags and @mentions don't describe a video well


def title_slug(text: str, words: int = 6, max_len: int = 40) -> str:
    """'Chuck Schumer says the SAVE Act is…' -> 'chuck-schumer-says-the-save-act'. ASCII only, so it's safe on every system."""
    t = unicodedata.normalize("NFKD", _DROP.sub(" ", str(text or ""))).encode("ascii", "ignore").decode().lower()
    parts = re.findall(r"[a-z0-9]+", t)[:words]
    out = ""
    for p in parts:
        if len(out) + len(p) + (1 if out else 0) > max_len:
            break
        out = f"{out}-{p}" if out else p
    return out or "untitled"


def handle_folder(name: str) -> str:
    """A creator's handle as a folder name (@ dropped, unsafe characters replaced)."""
    return re.sub(r"[^\w.\-]+", "_", str(name or "").lstrip("@")).strip("._") or "unknown"


def video_folder_name(timestamp, title: str, exact: bool = True) -> str:
    """<posted date-time>_<title words>; just the date when the platform gave no time of day."""
    if not timestamp:
        return "undated_" + title_slug(title)
    fmt = "%Y-%m-%d_%H-%M-%S" if exact else "%Y-%m-%d"
    return time.strftime(fmt, time.gmtime(int(timestamp))) + "_" + title_slug(title)


def unique_dir(base: Path, video_id: str, taken=()) -> Path:
    """`base`, or base-2, base-3... if another video already lives there (the same video reuses its folder)."""
    cand, n = Path(base), 1
    while True:
        if str(cand) not in taken:
            if not cand.exists() or not any(cand.iterdir()):
                return cand
            try:
                if str(json.loads((cand / "details.json").read_text(encoding="utf-8")).get("id", "")) == str(video_id):
                    return cand
            except Exception:
                pass
        n += 1
        cand = Path(base).with_name(f"{Path(base).name}-{n}")
