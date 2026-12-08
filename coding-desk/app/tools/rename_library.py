#!/usr/bin/env python3
"""
Rename a project's downloaded videos to the readable layout (see collectors/naming.py), keeping all coding attached:

    tiktok/6794901038924923909/7627160009872379158.mp4
      -> tiktok/hannahglennhannahglenn/2026-04-02_19-06-41_moral-superiority-will-turn-you/video.mp4

It moves each video's files (video, details, captions, transcript, comments), re-keys the coding in
coding_data/coding_data.json (notes, properties, screenshots, status), and updates each platform's metadata.csv.
It backs up coding_data.json first and writes every old -> new path to coding_data/library_renames.csv.

Quit Coding Desk first (it keeps your coding in memory and would write the old paths back). Then, from coding-desk/:
    python3 tools/rename_library.py                       # show the plan for the main project; changes nothing
    python3 tools/rename_library.py --apply               # do it
    python3 tools/rename_library.py --project stress_test --apply
"""
import argparse
import calendar
import csv
import json
import re
import shutil
import socket
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))
from collectors import naming  # noqa: E402

VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v", ".mkv"}


def project_dirs(pid: str, app: Path = APP):
    base = app.parent / "projects" / pid           # app is coding-desk/app; projects sit next to it (main is projects/main)
    return base / "library", base / "coding_data"


def _info(video: Path):
    for f in (video.parent / "details.json", video.with_name(video.stem + ".info.json")):
        if f.is_file():
            try:
                return json.loads(f.read_text(encoding="utf-8")), f
            except Exception:
                return {}, f
    return {}, None


def plan(library: Path) -> list:
    """Every video that isn't already in its readable folder: where it goes, and which files go with it."""
    moves, taken = [], set()
    for plat in ("tiktok", "youtube"):
        home = library / plat
        if not home.is_dir():
            continue
        for video in sorted(home.rglob("*")):
            rel = video.relative_to(library)
            if video.suffix.lower() not in VIDEO_EXT or not video.is_file() or any(p.startswith(".") for p in rel.parts):
                continue
            info, info_file = _info(video)
            first = video.relative_to(home).parts[0]
            if plat == "youtube":
                handle = (info.get("uploader_id") or "").lstrip("@") or first
                title = info.get("title") or info.get("description")
            else:                                   # TikTok: the @username, never the numeric account id
                handle = info.get("uploader") or ("" if first.isdigit() else first) or info.get("uploader_id") or first
                title = info.get("description") or info.get("title")
            ts, exact = info.get("timestamp") or info.get("release_timestamp"), True
            if not ts and re.fullmatch(r"\d{8}", str(info.get("upload_date") or "")):
                d = str(info["upload_date"]); ts, exact = calendar.timegm((int(d[:4]), int(d[4:6]), int(d[6:]), 0, 0, 0)), False
            vid = str(info.get("id") or video.stem)
            target = naming.unique_dir(home / naming.handle_folder(handle) / naming.video_folder_name(ts, title, exact), vid, taken)
            taken.add(str(target))
            new_video = target / ("video" + video.suffix.lower())
            if new_video == video:
                continue                            # already readable
            own_folder = video.stem == "video"      # YouTube-style: the folder holds only this video's files
            files = []
            for f in sorted(video.parent.iterdir()):
                if not f.is_file():
                    continue
                if f == video:
                    dst = new_video.name
                elif f == info_file:
                    dst = "details.json"
                elif not own_folder and f.name.startswith(video.stem + "."):
                    rest = f.name[len(video.stem):]
                    dst = ("captions" + rest) if f.suffix.lower() in (".vtt", ".srt") else f.name
                elif own_folder:
                    dst = f.name
                else:
                    continue                        # another video's file in a shared creator folder
                files.append((f, target / dst))
            moves.append({"id": vid, "platform": plat, "old": rel.as_posix(), "new": new_video.relative_to(library).as_posix(),
                          "old_dir": video.parent, "files": files})
    return moves


def app_is_running(port: int = 8766) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def apply(moves: list, library: Path, data_dir: Path) -> dict:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    data_file = data_dir / "coding_data.json"
    state = json.loads(data_file.read_text(encoding="utf-8")) if data_file.exists() else None
    if state is not None:
        shutil.copy2(data_file, data_dir / f"coding_data.before-rename-{stamp}.json")
    for m in moves:
        for src, dst in m["files"]:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists() and dst != src:
                dst.unlink()
            src.replace(dst)
        d = m["old_dir"]                            # tidy up emptied folders, up to the platform folder
        while d != library / m["platform"] and d.is_dir() and not any(p for p in d.iterdir() if p.name != ".DS_Store"):
            for junk in d.glob(".DS_Store"):
                junk.unlink()
            d.rmdir(); d = d.parent
    renamed = {m["old"]: m["new"] for m in moves}
    if state is not None:                           # re-key the coding so it follows its video
        state["videos"] = {renamed.get(k, k): v for k, v in state.get("videos", {}).items()}
        tmp = data_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(data_file)
    by_id = {}
    for m in moves:
        folder = str(Path(m["new"]).parent.relative_to(m["platform"]).as_posix())
        names = [dst.name for _, dst in m["files"]]
        by_id[(m["platform"], m["id"])] = {"folder": folder, "video_file": f"{folder}/{Path(m['new']).name}",
            "json_file": f"{folder}/details.json" if "details.json" in names else "",
            "caption_file": ";".join(f"{folder}/{n}" for n in names if n.startswith("captions")),
            "transcript_file": f"{folder}/transcript.txt" if "transcript.txt" in names else ""}
    for plat in ("tiktok", "youtube"):              # the collectors' spreadsheets point at the new files
        meta = library / plat / "metadata.csv"
        if not meta.exists():
            continue
        with open(meta, newline="", encoding="utf-8-sig") as f:
            r = csv.DictReader(f); fields = r.fieldnames or []; rows = list(r)
        for row in rows:
            upd = by_id.get((plat, row.get("id", "")))
            if upd and row.get("status", "ok") == "ok":
                for k, val in upd.items():
                    if k in fields and (val or k in ("video_file", "folder")):
                        row[k] = val
        with open(meta, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    if moves:
        log = data_dir / "library_renames.csv"
        new = not log.exists()
        data_dir.mkdir(parents=True, exist_ok=True)
        with open(log, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["renamed_at", "platform", "video_id", "old_path", "new_path"])
            for m in moves:
                w.writerow([stamp, m["platform"], m["id"], m["old"], m["new"]])
    return {"moved": len(moves), "rekeyed": sum(1 for k in renamed if state and k in renamed)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", default="main", help="project id: main (default) or a folder name in projects/")
    ap.add_argument("--apply", action="store_true", help="make the changes (without it, only the plan is shown)")
    ap.add_argument("--force", action="store_true", help="run even though Coding Desk seems to be open (not recommended)")
    args = ap.parse_args()
    library, data_dir = project_dirs(args.project)
    if not library.is_dir():
        sys.exit(f"No library at {library}")
    moves = plan(library)
    if not moves:
        print("Everything already has a readable name. Nothing to do."); return
    print(f"{len(moves)} video{'s' if len(moves) != 1 else ''} to rename in {library}:\n")
    for m in moves:
        print(f"  {m['old']}\n    -> {m['new']}")
    if not args.apply:
        print("\nNothing changed. Run again with --apply to rename (quit Coding Desk first)."); return
    if app_is_running() and not args.force:
        sys.exit("\nCoding Desk is open. Quit it first (it would write the old paths back), then run this again.")
    out = apply(moves, library, data_dir)
    print(f"\nRenamed {out['moved']} videos. Coding moved with them. A backup of coding_data.json and a list of every"
          f" change (library_renames.csv) are in {data_dir}.")


if __name__ == "__main__":
    main()
