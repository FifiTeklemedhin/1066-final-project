#!/usr/bin/env python3
"""
Build a large SYNTHETIC Coding Desk project for testing scale, layout and analyses: "Stress test (synthetic)".

Everything in it is generated: placeholder video clips (solid color, playable), made-up creators, transcripts, comments
and coding. Patterns are planted on purpose so you can check that each chart surfaces them:
  * partisan (left/right) videos carry more polarizing rhetoric and anger; center/news videos more evidence and framing
  * TikTok carries more platform vernacular and humor; YouTube more news clips and citations
  * calls to vote / engage cluster near the END of videos; framing near the START
  * themes co-occur (polarizing <-> anger, evidence <-> framing, mobilization <-> hope)
  * transcript words near a coded moment come from that theme's vocabulary (words-by-code, distinctive words)
  * three coders: Coder A codes everything; Coder B and Coder C double-code subsets with realistic disagreement

Run it with Coding Desk's Python (it needs the bundled ffmpeg):
    .venv/bin/python tools/make_stress_corpus.py            # 400 videos (default)
    .venv/bin/python tools/make_stress_corpus.py --videos 1000
It writes coding-desk/projects/stress_test/ (replacing an earlier one). Open it from the project menu in the header.
"""
import argparse
import csv
import json
import math
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
PID, NAME = "stress_test", "Stress test (synthetic)"
PALETTE = ["#d9480f", "#1971c2", "#2f9e44", "#9c36b5", "#e8a900", "#0c8599", "#c2255c", "#5f3dc4", "#495057", "#a61e4d"]

# ------------------------------------------------------------------ codebook: 8 themes, ~135 codes, up to 4 levels
TREE = [
    ("Framing", "How the issue is packaged (Entman 1993).", [
        ("Conflict / strategy", "", [("Horse race", "", []), ("Scandal", "", []), ("Insider maneuvering", "", [])]),
        ("Threat to democracy", "", [("Authoritarianism", "", []), ("Election subversion", "", []), ("Institutional decay", "", [])]),
        ("Election integrity", "", [("Voter fraud claims", "", []), ("Election security", "", []), ("Counting process", "", [])]),
        ("Rights and access", "", [("Voter suppression", "", []), ("Ballot access", "", []), ("Disability access", "", [])]),
        ("Economic consequences", "", [("Prices and inflation", "", []), ("Jobs", "", []), ("Taxes", "", []), ("Money in politics", "", [])]),
        ("Human interest", "", [("Personal story", "", []), ("Victim narrative", "", []), ("Hero narrative", "", [])]),
        ("Morality frame", "", []),
    ]),
    ("Polarizing rhetoric", "Language that sorts people into opposed camps.", [
        ("Us vs. them", "", [("Partisan label", "", []), ("Elites vs. the people", "", []), ("Ideological label", "", []), ("Geographic divide", "", [])]),
        ("Out-group derogation", "", [("Name-calling", "", [("Insult nickname", "", [])]), ("Mockery / ridicule", "", []), ("Bad-faith motives", "", []),
                                     ("Dehumanization", "", []), ("Threat attribution", "", [])]),
        ("Moralization", "", [("Care / harm", "", []), ("Fairness / cheating", "", []), ("Loyalty / betrayal", "", []), ("Authority / subversion", "", []),
                              ("Sanctity / degradation", "", []), ("Liberty / oppression", "", [])]),
        ("Existential stakes", "", [("Last election", "", []), ("Civil conflict talk", "", [])]),
        ("Conspiracy framing", "", [("Hidden actors", "", []), ("Cover-up", "", [])]),
    ]),
    ("Evidence and claims", "How assertions are supported.", [
        ("Statistic or number", "", []), ("Poll citation", "", []),
        ("Cites a source", "", [("News outlet", "", []), ("Official document", "", []), ("Expert", "", []), ("Social media post", "", [])]),
        ("Anecdote as evidence", "", []),
        ("Unverified claim", "", [("Misleading context", "", []), ("Fabricated quote", "", []), ("Missing source", "", [])]),
        ("Correction / fact-check", "", []), ("Video clip as evidence", "", []),
    ]),
    ("Emotional appeal", "Emotion expressed or evoked.", [
        ("Anger", "", [("Outrage", "", []), ("Contempt", "", [])]),
        ("Fear", "", [("Threat", "", []), ("Anxiety about the future", "", [])]),
        ("Humor", "", [("Sarcasm / irony", "", []), ("Satire / parody", "", []), ("Absurdist", "", []), ("Self-deprecation", "", [])]),
        ("Hope", "", [("Solidarity", "", []), ("Optimism", "", [])]),
        ("Sadness / grief", "", []), ("Pride", "", [("National pride", "", []), ("Group pride", "", [])]), ("Disgust", "", []),
    ]),
    ("Mobilization", "Asks the audience to do something.", [
        ("Vote or register", "", [("Check registration", "", []), ("Early voting", "", []), ("Get an ID", "", [])]),
        ("Engage with the content", "", [("Follow", "", []), ("Share", "", []), ("Comment bait", "", []), ("Part 2", "", [])]),
        ("Contact officials", "", []), ("Protest or boycott", "", []), ("Donate", "", []), ("Volunteer", "", []),
    ]),
    ("Platform vernacular", "Short-form video conventions (Abidin 2021).", [
        ("Direct address", "", []), ("Stitch, duet or reaction", "", []), ("Green screen", "", []),
        ("Text overlay", "", [("Burned-in captions", "", []), ("Emphasis text", "", [])]),
        ("Trend or meme", "", [("Trending sound", "", []), ("Meme template", "", []), ("Challenge", "", [])]),
        ("Editing style", "", [("Jump cuts", "", []), ("Zoom punch-in", "", []), ("B-roll", "", [])]),
        ("Hashtag strategy", "", []), ("POV format", "", []),
    ]),
    ("Bridging", "Depolarizing moves.", [
        ("Acknowledges the other side", "", []), ("Common ground", "", []), ("Calls for civility", "", []),
        ("Cross-partisan source", "", []), ("Intellectual humility", "", []),
    ]),
    ("Identity and groups", "Social groups invoked.", [
        ("Race and ethnicity", "", []), ("Gender", "", []), ("Religion", "", []), ("Age and generation", "", []), ("Class", "", []),
        ("Immigrant status", "", []), ("LGBTQ+", "", []), ("Veterans", "", []), ("Rural and urban", "", []),
    ]),
]
THEMES = [t[0] for t in TREE]
VOCAB = {   # words a speaker uses near a coded moment of that theme (plants signal for the text views)
    "Framing": "race campaign strategy polls frontrunner scandal democracy institutions ballots counting access economy prices jobs taxes story family".split(),
    "Polarizing rhetoric": "they them radical extremists elites establishment traitors corrupt destroying enemies lying agenda puppets crazy dangerous".split(),
    "Evidence and claims": "percent according report study data documents court record survey analysis records shows sources confirmed numbers".split(),
    "Emotional appeal": "outrageous disgusting terrifying furious heartbreaking unbelievable hilarious proud scared angry hopeful ashamed".split(),
    "Mobilization": "vote register deadline polls early ballot share follow comment link bio sign donate volunteer november".split(),
    "Platform vernacular": "watch pov stitch duet trend sound caption screen look here wait part okay guys".split(),
    "Bridging": "fair point both sides agree common respect listen understand reasonable honestly maybe".split(),
    "Identity and groups": "women young voters workers veterans immigrants faith black latino rural families seniors".split(),
}
ISSUES = ["Voting and election rules", "Candidates and campaigns", "Immigration", "Economy", "Democracy and institutions", "Culture war", "Other"]
ISSUE_WORDS = {"Voting and election rules": "voter id registration mail ballots polling places", "Candidates and campaigns": "candidate senate house governor debate rally",
               "Immigration": "border asylum deportation immigrants ice", "Economy": "inflation groceries rent wages tariffs",
               "Democracy and institutions": "congress court constitution filibuster", "Culture war": "schools books parents values", "Other": "community local news"}
FILLER = "so here is the thing and what we are seeing is that this is about the people who right now you know if you look at it the question is".split()
LEANS = [("Left", 20, 1.0), ("Center-left", 18, .5), ("Center", 22, 0.0), ("Center-right", 15, .5), ("Right", 20, 1.0), ("Unclear", 5, .3)]
CTYPES = [("Individual creator", 45), ("News outlet", 30), ("Politician or campaign", 12), ("Advocacy group", 8), ("Government", 3), ("Other", 2)]
SYL = "civ pol vox lib nat fair true real news daily talk view point line hub cast now first core open free".split()


def wpick(rng, pairs):
    tot = sum(w for _, w in pairs)
    x = rng.random() * tot
    for v, w in pairs:
        x -= w
        if x <= 0:
            return v
    return pairs[-1][0]


def build_codebook():
    cols, by_path, kids, top_of, n = [], {}, {}, {}, 0
    def walk(name, defn, children, parent, top, path, depth, color, hotkey):
        nonlocal n
        n += 1
        cid = f"c_s{n:03d}"
        full = f"{path} > {name}" if path else name
        cols.append({"id": cid, "name": name, "type": "bool", "choices": [], "definition": defn or f"{full} (synthetic test code)",
                     "parent": parent, "color": color, "hotkey": hotkey})
        by_path[full] = cid; top_of[cid] = top or cid; kids.setdefault(parent, []).append(cid)
        for ch in children:
            walk(*ch, cid, top or cid, full, depth + 1, "", None)
    for i, (name, defn, ch) in enumerate(TREE):
        walk(name, defn, ch, "", "", "", 0, PALETTE[i], i + 1)
    fields = [{"id": "c_speaker", "name": "Speaker", "type": "choice", "choices": ["Creator", "Politician", "News anchor or clip", "Ordinary person", "Voiceover", "Unclear"], "definition": "Who is speaking at this moment."},
              {"id": "c_intensity", "name": "Intensity", "type": "number", "choices": [], "definition": "How strong the coded rhetoric is, 1 (mild) to 5 (extreme).", "min": 1.0, "max": 5.0},
              {"id": "c_quote", "name": "Key quote", "type": "text", "choices": [], "definition": "Verbatim words that justify the codes."}]
    props = [{"id": "p_issue", "name": "Primary issue", "type": "choice", "choices": ISSUES, "definition": "Main topic of the video."},
             {"id": "p_creator", "name": "Creator type", "type": "choice", "choices": [c for c, _ in CTYPES], "definition": "Who made the video."},
             {"id": "p_lean", "name": "Apparent political lean", "type": "choice", "choices": [l for l, _, _ in LEANS], "definition": "Lean the video expresses."},
             {"id": "p_format", "name": "Format", "type": "choice", "choices": ["Talking head", "News clip", "Skit", "Stitch or reaction", "Street interview", "Montage or slideshow", "Other"], "definition": "Dominant format."},
             {"id": "p_polar", "name": "Overall polarization", "type": "number", "choices": [], "definition": "1 (bridging) to 5 (highly polarizing).", "min": 1.0, "max": 5.0},
             {"id": "p_music", "name": "Uses music", "type": "bool", "choices": [], "definition": "Music or a trending sound is part of the video"},
             {"id": "p_ai", "name": "AI-generated or AI voice", "type": "bool", "choices": [], "definition": "Any sign of AI-made images, video or voice"},
             {"id": "p_tone", "name": "Emotional tone", "type": "choice", "choices": ["Neutral", "Humorous", "Angry", "Sad", "Hopeful", "Other"], "definition": "Overall emotional feel"}]
    return cols, fields, props, by_path, kids, top_of


def make_clips(ff, out_dir, durations):
    """One tiny playable H.264 clip per (duration, color); videos reuse them."""
    out_dir.mkdir(parents=True, exist_ok=True)
    colors = ["0x2b4c7e", "0x7e2b4c", "0x2b7e5a", "0x6b5a1e", "0x4a2b7e", "0x1e5a6b"]
    clips = {}
    for d in sorted(durations):
        for ci, col in enumerate(colors):
            f = out_dir / f"clip_{d:03d}_{ci}.mp4"
            if not f.exists():
                subprocess.run([ff, "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c={col}:s=128x228:d={d}:r=2",
                                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "45", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(f)], check=True)
            clips[(d, ci)] = f
    return clips


def vtt(cues):
    def ts(t):
        return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"
    return "WEBVTT\n\n" + "\n\n".join(f"{ts(a)} --> {ts(b)}\n{text}" for a, b, text in cues) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--videos", type=int, default=400)
    ap.add_argument("--seed", type=int, default=1066)
    ap.add_argument("--out", help="project folder to write (default: projects/stress_test); the tests use a temporary one")
    ap.add_argument("--no-media", action="store_true", help="empty placeholder .mp4 files instead of playable clips (fast; no ffmpeg)")
    args = ap.parse_args()
    build(args.videos, args.seed, Path(args.out) if args.out else APP / "projects" / PID, media=not args.no_media)


def build(n_videos=400, seed=1066, base=None, media=True, quiet=False):
    """Write a synthetic project to `base`. Returns a summary dict (also used by the tests)."""
    rng = random.Random(seed)
    base = Path(base or APP / "projects" / PID)
    ff = None
    if media:
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            sys.exit("Needs Coding Desk's Python with imageio-ffmpeg: run  .venv/bin/python tools/make_stress_corpus.py (or add --no-media)")

    if base.exists():
        shutil.rmtree(base)
    lib, data = base / "library", base / "coding_data"
    data.mkdir(parents=True); lib.mkdir()
    (base / "project.json").write_text(json.dumps({"name": NAME, "synthetic": True, "seed": seed}, indent=1))
    cols, fields, props, by_path, kids, top_of = build_codebook()
    byid = {c["id"]: c for c in cols}
    theme_id = {t: by_path[t] for t in THEMES}
    descendants = {}
    for t in THEMES:
        stack, out = [theme_id[t]], []
        while stack:
            k = stack.pop()
            for ch in kids.get(k, []):
                out.append(ch); stack.append(ch)
        order = out[:]; rng.shuffle(order)                     # fixed long-tail order per theme: a few common codes, many rare
        descendants[t] = order

    # creators
    creators = []
    for i in range(70):
        lean = wpick(rng, [(l, w) for l, w, _ in LEANS]); ctype = wpick(rng, CTYPES)
        if ctype == "News outlet" and rng.random() < .6:
            lean = "Center"
        plat = "TikTok" if rng.random() < (.65 if ctype == "Individual creator" else .3) else "YouTube"
        handle = (rng.choice(SYL) + rng.choice(SYL) + rng.choice(["", "_daily", "_now", "news", "tv", "_talks", str(rng.randint(2, 99))]))
        creators.append({"handle": f"{handle}_{i:02d}", "lean": lean, "ext": dict((l, e) for l, _, e in LEANS)[lean], "ctype": ctype, "plat": plat,
                         "tiktok_id": str(6800000000000000000 + rng.randint(0, 10**17)), "followers": int(rng.lognormvariate(10, 1.6))})

    durations = set(); videos = []
    election = time.mktime((2026, 11, 3, 12, 0, 0, 0, 0, -1))
    for i in range(n_videos):
        cr = rng.choice(creators); tt = cr["plat"] == "TikTok"
        d = int(min(120, max(10, rng.gauss(38 if tt else 70, 18 if tt else 25)))) // 5 * 5
        durations.add(d)
        days = abs(rng.gauss(0, 60)) if rng.random() < .6 else rng.uniform(0, 300)
        ts = int(election - days * 86400 + rng.uniform(-40000, 40000))
        issue = wpick(rng, [("Voting and election rules", 30), ("Candidates and campaigns", 25), ("Immigration", 12), ("Economy", 12),
                            ("Democracy and institutions", 10), ("Culture war", 8), ("Other", 3)])
        fmt = wpick(rng, [("Talking head", 40), ("Stitch or reaction", 25), ("Skit", 10), ("Montage or slideshow", 15), ("Other", 10)]) if tt else \
            wpick(rng, [("News clip", 45), ("Talking head", 25), ("Street interview", 15), ("Montage or slideshow", 10), ("Other", 5)])
        if cr["ctype"] == "News outlet":
            fmt = rng.choice(["News clip", "News clip", fmt])
        vid = f"syn{i:05d}"
        videos.append({"i": i, "id": vid, "cr": cr, "tt": tt, "dur": d, "ts": ts, "issue": issue, "fmt": fmt,
                       "captions": rng.random() > .12, "views": int(rng.lognormvariate(9.5, 1.8))})
    clips = make_clips(ff, base / ".clips", durations) if media else {}

    def theme_weights(v, pos):
        e, tt, news = v["cr"]["ext"], v["tt"], v["cr"]["ctype"] == "News outlet"
        w = {"Framing": 1.0 * (1.6 if pos < .3 else 1.0), "Polarizing rhetoric": .3 + 1.4 * e, "Evidence and claims": (.9 - .5 * e + (.7 if news else 0)) * (1.3 if .25 < pos < .75 else 1),
             "Emotional appeal": .3 + 1.1 * e + (.3 if tt else 0), "Mobilization": (.15 + (.35 if v["cr"]["ctype"] in ("Politician or campaign", "Advocacy group") else 0) + (.2 if tt else 0)) * (4 if pos > .8 else .5),
             "Platform vernacular": .9 if tt else .2, "Bridging": max(.04, .3 - .25 * e), "Identity and groups": .3 + (.3 if v["issue"] in ("Immigration", "Culture war") else 0)}
        return w
    AFFINITY = {("Polarizing rhetoric", "Emotional appeal"): 2.5, ("Evidence and claims", "Framing"): 1.8, ("Mobilization", "Emotional appeal"): 1.6,
                ("Polarizing rhetoric", "Identity and groups"): 1.7, ("Bridging", "Evidence and claims"): 1.6, ("Platform vernacular", "Emotional appeal"): 1.4}

    def pick_code(theme, v):
        order = descendants[theme]
        weights = [1 / (k + 1) ** 1.05 for k in range(len(order))]
        for k, cid in enumerate(order):                       # planted sub-code patterns
            nm = byid[cid]["name"]
            if v["tt"] and nm in ("Humor", "Sarcasm / irony", "Trending sound", "Direct address", "Stitch, duet or reaction"):
                weights[k] *= 3
            if v["cr"]["ext"] >= 1 and nm in ("Anger", "Outrage", "Name-calling", "Bad-faith motives", "Partisan label"):
                weights[k] *= 3
            if v["issue"] == "Voting and election rules" and nm in ("Voter fraud claims", "Voter suppression", "Ballot access", "Election integrity", "Get an ID"):
                weights[k] *= 4
        if rng.random() < .15:
            mids = [c for c in order if kids.get(c)]
            if mids:
                return rng.choice(mids)                       # coders sometimes stop at a mid-level code
        return rng.choices(order, weights)[0]

    def speaker(v):
        if v["fmt"] == "Street interview" and rng.random() < .6:
            return "Ordinary person"
        if v["fmt"] == "Montage or slideshow" and rng.random() < .5:
            return "Voiceover"
        return {"Individual creator": "Creator", "News outlet": "News anchor or clip", "Politician or campaign": "Politician"}.get(v["cr"]["ctype"], rng.choice(["Creator", "Unclear"]))

    # coding by Coder A, transcripts, comments
    state_videos, created_base = {}, time.mktime((2026, 11, 10, 9, 0, 0, 0, 0, -1))
    uncoded = set(rng.sample(range(len(videos)), k=max(1, len(videos) // 20)))
    TEMPL = ["{spk} leans on {code} while discussing {issue}.", "Shift toward {code}: the {spk_l} connects it to {issue}.",
             "Clear instance of {code}; delivered with {tone} energy.", "{code} carries this moment, framing {issue} for the viewer.",
             "{spk} uses {code} here, aimed at {target}.", "Moment of {code}; builds on the previous point about {issue}."]
    comment_rows = {"tiktok": [], "youtube": []}
    for v in videos:
        tt, d, cr = v["tt"], v["dur"], v["cr"]
        n_notes = 0 if v["i"] in uncoded else max(2, min(24, int(rng.gauss(d / 4.5, 2.5))))
        times = sorted(round(rng.uniform(.5, d - .5), 1) for _ in range(n_notes))
        notes = []
        for t in times:
            pos = t / d
            w = theme_weights(v, pos)
            k = rng.choices([1, 2, 3], [45, 40, 15])[0]
            chosen = []
            for _ in range(k):
                ww = dict(w)
                for c in chosen:
                    ww.pop(c, None)
                    for (a, b), f in AFFINITY.items():
                        if c == a and b in ww: ww[b] *= f
                        if c == b and a in ww: ww[a] *= f
                chosen.append(wpick(rng, list(ww.items())))
            codes = sorted({pick_code(th, v) for th in chosen})
            inten = int(min(5, max(1, round(1 + 2.2 * cr["ext"] + (1 if "Polarizing rhetoric" in chosen or "Emotional appeal" in chosen else 0) + rng.gauss(0, .8)))))
            notes.append({"t": t, "codes": codes, "themes": chosen, "speaker": speaker(v), "intensity": inten})
        # transcript: a cue every ~3 s; near a coded moment it draws on that moment's themes
        cues, t = [], 0.0
        while t < d - .5:
            near = [n for n in notes if abs(n["t"] - t) < 3]
            words = [rng.choice(FILLER) for _ in range(rng.randint(3, 6))]
            if near:
                for th in near[0]["themes"]:
                    words += rng.sample(VOCAB[th], 2)
            else:
                words += rng.sample(ISSUE_WORDS[v["issue"]].split(), 2)
            rng.shuffle(words)
            text = " ".join(words).capitalize() + rng.choice([".", ".", "?", "!"])
            span = rng.uniform(2.4, 3.6)
            cues.append((t, min(d, t + span), text)); t += span
        cue_at = lambda tt_: next((c[2] for c in cues if c[0] <= tt_ < c[1]), "")
        for n in notes:
            n["quote"] = cue_at(n["t"]) if v["captions"] else ""
            top_code = byid[n["codes"][0]]["name"].lower() if n["codes"] else "context"
            n["text"] = rng.choice(TEMPL).format(spk=n["speaker"], spk_l=n["speaker"].lower(), code=top_code, issue=v["issue"].lower(),
                                                 tone=rng.choice(["measured", "heated", "playful", "urgent"]), target=rng.choice(["opponents", "viewers", "officials", "the media"]))
        v["notes"], v["cues"] = notes, cues
        # files
        title = f"{v['issue']}: " + " ".join(rng.sample(VOCAB[rng.choice(THEMES)], 3)).title() + f" (#{v['i']})"
        info = {"id": v["id"], "title": title, "description": title + " #synthetic #" + v["issue"].split()[0].lower(),
                "uploader_id": ("@" if not tt else "") + cr["handle"], "uploader": cr["handle"], "channel": cr["handle"].replace("_", " ").title(),
                "timestamp": v["ts"], "webpage_url": f"https://synthetic.invalid/{'tiktok' if tt else 'youtube'}/{v['id']}",
                "extractor_key": "TikTok" if tt else "Youtube", "view_count": v["views"], "like_count": int(v["views"] * rng.uniform(.01, .12)),
                "comment_count": int(v["views"] * rng.uniform(.001, .01)), "duration": d, "tags": [v["issue"], "synthetic"], "categories": ["News & Politics"],
                "channel_follower_count": cr["followers"], "repost_count": int(v["views"] * .005), "save_count": int(v["views"] * .004),
                "track": "original sound" if tt else "", "scraped_at": "2026-11-26 12:00:00", "synthetic": True}
        clip = clips.get((d, v["i"] % 6))
        place = (lambda dst: shutil.copyfile(clip, dst)) if clip else (lambda dst: Path(dst).write_bytes(b""))
        if tt:
            folder = lib / "tiktok" / cr["tiktok_id"]; folder.mkdir(parents=True, exist_ok=True)
            key = f"tiktok/{cr['tiktok_id']}/{v['id']}.mp4"
            place(folder / f"{v['id']}.mp4")
            (folder / f"{v['id']}.info.json").write_text(json.dumps(info, indent=1))
            if v["captions"]:
                (folder / f"{v['id']}.eng-US.vtt").write_text(vtt(cues))
        else:
            stamp = time.strftime("%Y-%m-%d_%H-%M-%S", time.gmtime(v["ts"]))
            folder = lib / "youtube" / cr["handle"] / stamp; folder.mkdir(parents=True, exist_ok=True)
            key = f"youtube/{cr['handle']}/{stamp}/video.mp4"
            place(folder / "video.mp4")
            (folder / "details.json").write_text(json.dumps(info, indent=1))
            if v["captions"]:
                (folder / "captions.en.vtt").write_text(vtt(cues))
        v["key"] = key
        if rng.random() < (.4 if tt else .7):
            for _ in range(rng.randint(3, 20 if tt else 40)):
                words = rng.sample(VOCAB["Emotional appeal"] + VOCAB["Polarizing rhetoric"] * (1 + int(cr["ext"] * 2)) + VOCAB["Bridging"], 3) + rng.sample(ISSUE_WORDS[v["issue"]].split(), 1)
                comment_rows["tiktok" if tt else "youtube"].append({"collected_at": "2026-11-26 12:00:00", "video_id": v["id"], "video_url": info["webpage_url"],
                    "comment_id": f"{v['id']}_{rng.randint(0, 10**9)}", "text": " ".join(words).capitalize(), "likes": int(rng.lognormvariate(2, 1.5))})
    for plat, rows in comment_rows.items():
        (lib / plat).mkdir(exist_ok=True)
        with open(lib / plat / "comments.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["collected_at", "video_id", "video_url", "comment_id", "text", "likes"]); w.writeheader(); w.writerows(rows)

    # notes, properties, coders B and C (double-coding with realistic disagreement)
    def note_obj(n, coder, offset):
        vals = {cid: True for cid in n["codes"]}
        vals.update({"c_speaker": n["speaker"], "c_intensity": float(n["intensity"])})
        if n["quote"]:
            vals["c_quote"] = n["quote"]
        return {"id": f"{rng.getrandbits(32):08x}", "created": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created_base + offset)), "coder": coder,
                "t": n["t"], "text": n["text"], "vals": vals}
    def sibling(cid):
        sibs = [c for c in kids.get(byid[cid]["parent"], []) if c != cid]
        return rng.choice(sibs) if sibs else cid
    def video_props(v, noise):
        e, notes = v["cr"]["ext"], v["notes"]
        themes = [th for n in notes for th in n["themes"]]
        pol = min(5, max(1, round(1 + 3 * e + .3 * (themes.count("Polarizing rhetoric") > 2) + rng.gauss(0, .6))))
        tone = "Angry" if e >= 1 and themes.count("Emotional appeal") >= 2 else "Humorous" if v["tt"] and rng.random() < .3 else "Hopeful" if themes.count("Mobilization") >= 2 else "Neutral"
        p = {"p_issue": v["issue"], "p_creator": v["cr"]["ctype"], "p_lean": v["cr"]["lean"], "p_format": v["fmt"], "p_polar": float(pol), "p_tone": tone}
        if rng.random() < (.6 if v["tt"] else .15): p["p_music"] = True
        if rng.random() < .05: p["p_ai"] = True
        if noise:
            for k, choices in (("p_lean", [l for l, _, _ in LEANS]), ("p_format", props[3]["choices"]), ("p_tone", props[7]["choices"]), ("p_issue", ISSUES)):
                if rng.random() < noise:
                    i = choices.index(p[k]); p[k] = choices[min(len(choices) - 1, max(0, i + rng.choice([-1, 1])))]
            if rng.random() < noise * 2: p["p_polar"] = float(min(5, max(1, p["p_polar"] + rng.choice([-1, 1]))))
        return p
    coded = [v for v in videos if v["notes"]]
    b_set = set(v["i"] for v in rng.sample(coded, k=len(coded) // 4))
    c_set = set(v["i"] for v in rng.sample([v for v in coded if v["i"] in b_set], k=len(b_set) * 2 // 5) + rng.sample([v for v in coded if v["i"] not in b_set], k=len(coded) // 12))
    total = 0
    for v in videos:
        out = []
        for j, n in enumerate(v["notes"]):
            out.append(note_obj(n, "Coder A", v["i"] * 900 + j * 40))
        rel = {}
        for coder, keep, swap, jitter, extra, noise, sset in (("Coder B", .78, .12, 1.5, .10, .12, b_set), ("Coder C", .66, .22, 2.5, .15, .22, c_set)):
            if v["i"] not in sset:
                continue
            for j, n in enumerate(v["notes"]):
                if rng.random() > keep:
                    continue
                m = dict(n)
                m["codes"] = sorted({sibling(c) if rng.random() < swap else c for c in n["codes"]})
                if len(m["codes"]) > 1 and rng.random() < .25:
                    m["codes"] = m["codes"][:-1]
                m["t"] = round(min(v["dur"] - .3, max(.3, n["t"] + rng.gauss(0, jitter))), 1)
                m["intensity"] = min(5, max(1, n["intensity"] + rng.choice([-1, 0, 0, 1])))
                out.append(note_obj(m, coder, 86400 * 2 + v["i"] * 900 + j * 50))
            for _ in range(int(len(v["notes"]) * extra + rng.random())):
                th = wpick(rng, list(theme_weights(v, .5).items())); cid = pick_code(th, v)
                out.append(note_obj({"t": round(rng.uniform(.5, v["dur"] - .5), 1), "codes": [cid], "speaker": speaker(v), "intensity": rng.randint(1, 4),
                                     "quote": "", "text": f"Noted {byid[cid]['name'].lower()} here."}, coder, 86400 * 3 + v["i"] * 900))
            rel[coder] = {"props": video_props(v, noise), "memo": "", "done": True}
        total += len(out)
        if out:
            sv = {"notes": sorted(out, key=lambda x: (x["t"], x["coder"])), "memo": "", "done": rng.random() < .88,
                  "props": video_props(v, 0), "props_by": "Coder A"}
            if rel:
                sv["reliability"] = rel
            state_videos[v["key"]] = sv

    settings = {"coder_name": "Coder A", "library_path": "", "empty_bool": "0", "empty_number": "blank", "empty_text": "blank", "seek_step": 5,
                "pause_on_typing": True, "resume_after_save": True, "setup_done": True, "repeat_video_info": False, "rollup_codes": True, "column_names": "full",
                "metadata_fields": ["platform", "creator_handle", "posted_at", "scraped_at", "title", "hashtags", "views", "likes", "url"]}
    (data / "coding_data.json").write_text(json.dumps({"settings": settings, "columns": cols + fields, "properties": props, "videos": state_videos},
                                                       ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(base / ".clips", ignore_errors=True)
    n_codes = sum(1 for c in cols)
    summary = {"videos": len(videos), "coded": len(coded), "uncoded": len(uncoded), "codes": n_codes, "notes": total,
               "coder_b_videos": len(b_set), "coder_c_videos": len(c_set), "comments": sum(len(r) for r in comment_rows.values())}
    if quiet:
        return summary
    print(f"Built {NAME} in {base}")
    print(f"  {len(videos)} videos ({sum(v['tt'] for v in videos)} TikTok, {sum(not v['tt'] for v in videos)} YouTube), {len(coded)} coded, {len(uncoded)} left uncoded")
    print(f"  {n_codes} codes (deepest: 4 levels), {total} notes; Coder B double-coded {len(b_set)} videos, Coder C {len(c_set)}")
    print(f"  {sum(len(r) for r in comment_rows.values())} comments; {sum(not v['captions'] for v in videos)} videos without captions")
    print("Open it in Coding Desk from the project menu at the top left (spreadsheets are built on the first save).")
    return summary


if __name__ == "__main__":
    main()
