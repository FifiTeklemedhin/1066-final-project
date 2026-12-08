# Coding Desk: user guide

Collect TikTok and YouTube videos, then watch, pause, type a note, and it is coded into a spreadsheet.
One app, three tabs at the top: **Collect**, **Code** and **Analyze**.

## Starting it

**Mac:** double-click **Coding Desk.app** (in this folder; you can drag it to your Dock, but keep the app itself here).

- It opens in your browser with no Terminal window. The first time, it sets itself up (about a minute; a notification says so).
- If macOS says it can't check the app, right-click it → **Open** → **Open**, once.
- To stop: the **Quit** button at the top. Opening the app again while it runs just brings the page back.
- If something goes wrong, details are in `~/Library/Logs/Coding Desk.log`.
- The app can be rebuilt with `python3 app/tools/make_app.py`.

**Windows:** double-click **Start on Windows.bat**. A page opens in your browser. Close the black window to stop.

**Troubleshooting on a Mac:** `app/start-manually/coding.command` starts it with a Terminal window, so you can see what it's doing (close the window to stop).

### What you need

- Python 3.10 or newer (<https://www.python.org/downloads/>).
- For YouTube, also Node.js (<https://nodejs.org>, the LTS installer). The Collect tab warns you if it can't find it.
- The first start installs the video downloader for you (about a minute). Coding alone works on any Python 3, so if collecting can't be set up, the Code tab still works.

## What's in this folder

| Item | What it is |
|---|---|
| `Coding Desk.app`, `Start on Windows.bat` | the two ways to start it |
| `projects/` | your work: one folder per project, each with `library/` (the videos) and `coding_data/` (your coding and the spreadsheets) |
| `app/` | the program itself; you never need to open it |

**New to it?** A short guided tour opens the first time (spotlight and arrows, about a minute). Replay it anytime with the **?** button at the top right. To show it again as if new, add `?tour=1` to the address, e.g. `http://127.0.0.1:8766/?tour=1`.

## Projects

- The menu at the top left switches projects. Each project has its own videos and its own coding, so separate studies don't mix.
- **+ New project…** makes an empty one (it starts with your current settings and the starter codebook).
- Projects live in `projects/<name>/`. When you make a new one you can also choose to store it somewhere else (for example a shared drive); it still shows in the menu.
- A fresh download opens the **Mock study** project: test data for trying the app (see [projects/mock_study/MOCK_STUDY.md](projects/mock_study/MOCK_STUDY.md)).
- **Settings → Videos folder** is saved per project: changing it in one project doesn't change the others.

### Test data

`app/tools/make_stress_corpus.py` builds a large **synthetic** project ("Stress test (synthetic)": 400 placeholder videos, about 135 codes, about 5,000 notes, three coders) for trying the app at scale. From `app/` run:

```bash
.venv/bin/python tools/make_stress_corpus.py
```

Its patterns are planted on purpose (see the top of the script), so nothing in it is a finding.

## Collect tab

Pick TikTok or YouTube, paste links (or, for YouTube, type search keywords), and press **Start collecting**. New videos appear in the Code tab automatically.

- **TikTok links that work:** a video, a profile (`https://www.tiktok.com/@name`), a hashtag page, a collection, a sound page, or a `vm.tiktok.com` short link.
- **YouTube links that work:** a video, a Short, a channel, a channel's Shorts or Streams tab, a playlist, or a `youtu.be` short link.

Everything is saved in the project's library folder (or the folder chosen in **Settings → Videos folder**, which is also where the Code tab reads from):

```
library/<tiktok or youtube>/<creator handle>/<posted date-time>_<first words of the title>/
    video.mp4, details.json (every field the platform gave), captions, transcript.txt, comments.csv
  e.g. library/youtube/48news/2026-02-02_23-37-51_chuck-schumer-says-the-save-act/video.mp4
library/<tiktok or youtube>/metadata.csv, comments.csv     one row per video / per comment
```

- Names are readable and searchable (sort by name for date order; search title words in Finder).
- Each name is unique: a creator plus the second a video was posted identifies it (`-2` is added if two ever match). The platform's own video id is in `details.json` and `metadata.csv`.
- Libraries saved by older versions (long numbers) can be renamed, with all coding kept attached. Quit Coding Desk and run from `app/`: `python3 tools/rename_library.py` (it shows the plan first; add `--apply` to do it, `--project <name>` for another project).

**Comments:** YouTube needs no login. TikTok opens a separate Chrome window the first time; log in there (use a research account, not your personal one). That login stays in `app/browser-profile` (never shared or committed). Please check your school's and the platforms' rules on collecting data before large pulls.

## Code tab

| Key or button | What it does |
|---|---|
| **N**, or just start typing | pause the video and capture the time |
| **S** (**Alt+S** while typing) | save the current frame as a screenshot; it attaches to the note you're writing. All screenshots are in the Video notes tab, `coding_data/screenshots` and the zip download |
| **Alt+C** | find or create a code (type `Humor > Dark humor` to make a sub-code) |
| **Enter** | save the note (**Shift+Enter** = new line, **Esc** = cancel) |
| **Alt+1** … **Alt+9** | toggle the codes you gave a hotkey |
| **Space**, **←/→** | play/pause, jump |
| **Settings → Annotations** | build your codes as a tree (colors, hotkeys, levels like Humor › Dark humor), add typed note fields, and video properties (uses music? AI? tone?). The **History** tab shows every codebook change (who, when, how many notes used it), saved as `codebook_changes.csv`. Removing a code warns you how often it's used and archives it; **Restore** brings it back with everything coded with it |
| **Settings** | your name, what an empty box is saved as (0 / FALSE / no / blank, NA …), and, if you want, a different videos folder |

The **Video notes** tab on the right holds each video's memo (one per coder), its properties, its screenshots and the "finished" checkbox.

## Analyze tab

Charts of your coding, filtered by coder, platform, status and how many code levels to show:

| View | What it shows |
|---|---|
| Code frequencies | how widespread each code is (share of coded videos) |
| Compare groups | codes across platform, political lean, creator type, issue… as a heatmap |
| Co-occurrence | which codes are applied together (same note or same video), as counts or Jaccard |
| Code network | the same links drawn as a network; clusters suggest themes |
| Codeline | where codes fall within videos, or every moment in one video by coder |
| Intercoder reliability | percent agreement and Cohen's kappa per code between two coders |
| Distinctive words | words and phrases that set one group's transcripts, comments or notes apart (weighted log-odds or TF-IDF), e.g. left- vs. right-leaning videos |
| Keyword in context | every use of a word or phrase (`vot*` for word endings) with the words around it |
| Words by code | the transcript vocabulary around the moments coded with a code |

Click any bar, cell, dot or link to read the coded segments behind it and jump to that moment. Every view downloads its table as CSV. A parent code always counts its sub-codes.

## Team coding

Click your name ("Coding as … Team") at the top right:

- Set the name your notes are signed with (each coder uses their own).
- **Blind coding:** see only your own notes, video properties and progress while coding independently.
- **Export my coding:** a small file with only your work, to send to whoever merges the team's coding.
- **Import a coder's file:** merges it under their name. A newer file from the same coder replaces their older notes; codes are matched by name if their ids differ, new ones are added and logged, and videos not in your library are listed.

Each coder keeps their own video properties, memo and "finished" status. Compare coders in **Analyze → Intercoder reliability**.

## Your data and spreadsheets

Your coding autosaves to the project's `coding_data/` folder (with a backup copy). It always keeps three spreadsheets up to date there:

| File | Contents |
|---|---|
| `videos.csv` | one row per video: its metadata, your video properties, memos, progress |
| `coded_notes.csv` | one row per coded moment: timestamp, note and your codes |
| `codebook.csv` | what every column means |

- Join `coded_notes.csv` to `videos.csv` on the `video_file` column (not `video_folder`: a TikTok creator's videos share one folder).
- `coded_notes.csv`'s `coder` column says who wrote each note; `videos.csv`'s `coders` column lists everyone who coded that video, and `properties_by` who filled in its video properties.
- In `coded_notes.csv` a `codes` column lists exactly what you picked, and each code has a 1/0 column (a sub-code also marks its parent unless you turn that off in Settings).
- The **Download** button gets any of them, or all three in one zip. Settings can also copy each video's info onto every note row if you want one flat sheet.
- **Column names:** codes are named by their full path (`Polarizing rhetoric > Us vs. them`), which Excel and pandas handle fine. For R or Stata, **Settings → Spreadsheet column names** switches to short safe names (`polarizing_us_vs_them`); `codebook.csv`'s `short_name` column always maps each short name to its full path.
- Text that starts with `=`, `+`, `-` or `@` gets a leading apostrophe (`'`) in the CSVs, so Excel or Sheets show it as text instead of running it as a formula.
- If the spreadsheets can't be updated (e.g. a CSV is open in Excel), a red notice says so.

## Running the tests (for anyone changing the code)

```bash
cd app && python3 -m unittest discover -s tests -v
```

Nothing to install. They build small synthetic projects in a temporary folder, so your real data is never touched. They check the export joins, sub-code roll-up, short column names, formula safety, codebook history (archive, restore, stale saves), projects, the server's safety checks, the collectors' link checking and "Saved" regressions, and the analysis math (kappa, log-odds, TF-IDF, co-occurrence) in `web/analysis_core.js`, including that the Analyze tab counts every code exactly as the CSV exports do. The JavaScript tests need Node.js; without it they are skipped.

## Safety

It only listens on your own computer, needs a random per-launch key, refuses requests from other websites, only accepts tiktok.com and youtube.com links, and runs no logins of its own.
