# Coding Desk

A free, local app for qualitative researchers who study short social-media videos. It does three things in one place:

1. **Collect**: download TikTok and YouTube videos with their captions, transcripts, comments and metadata.
2. **Code**: watch a video, pause, type a note, and tag the moment with codes from a nested codebook.
3. **Analyze**: code frequencies, comparisons across groups, co-occurrence, inter-coder agreement and text analysis of transcripts, all exported as spreadsheets ready for R, Stata or Excel.

## New to research? What "coding" means

"Coding" here has nothing to do with programming. In social science, **coding** means labeling pieces of qualitative data (videos, interviews, text) with short category names, so that messy material can be counted and compared.

- A **code** is one label, like *Humor*, *Us vs. them* or *Call to action*.
- A **codebook** is the list of codes a study uses, with what each one means. Codes can be nested: *Humor › Sarcasm*.

Example: a politician says *"They want to take away your vote. Call your senator today."* A researcher pauses at 0:38 and tags it **Us vs. them** and **Call to action**. After coding hundreds of videos this way, they can ask questions with numbers, like "do left-leaning videos use *Us vs. them* more than right-leaning ones?"

Coding Desk makes that loop fast: watch, pause, tag, and every tag lands in a spreadsheet.

## Start it

- **Mac:** double-click `coding-desk/Coding Desk.app`.
- **Windows:** double-click `coding-desk/Start on Windows.bat`.

You need Python 3.10 or newer. The first launch installs the video downloader, which takes about a minute. It opens the **Mock study** project, so there is coded data to look at right away. For YouTube you also need [Node.js](https://nodejs.org) (the LTS installer); the Collect tab tells you if it's missing.

**📖 How to use it: [User manual](coding-desk/USER_MANUAL.md)**, a walkthrough of every feature, with screenshots.

## What's where

```
README.md                  this file
journals/                  project journals 1-3
presentation/              slide deck and demo flow
coding-desk/               the app: everything a user needs is at this level
├── Coding Desk.app        Mac: double-click to start
├── Start on Windows.bat   Windows: double-click to start
├── USER_MANUAL.md         how to use every feature (screenshots in manual-images/)
├── projects/              your work: each project has its own videos (library/) and coding (coding_data/)
│   └── mock_study/        test data for trying the app (see MOCK_STUDY.md inside)
└── app/                   the program; users never need to open it
    ├── coding_desk.py     the local web server and the Collect and Code pages
    ├── collectors/        TikTok and YouTube downloaders
    ├── web/               Analyze tab, analysis math, guided tour
    ├── start-manually/    coding.command: start with a Terminal window, for troubleshooting
    ├── tests/             Python and JavaScript tests
    └── tools/             Mac app builder, library rename tool, synthetic test-data generator
```

Your own projects stay on your computer: only `projects/mock_study/` is in git. Its 39 videos are included so you can play them right away; one uncoded video over 50 MB is left out. Videos you collect yourself are never committed.

The coding in `coding-desk/projects/mock_study/` is **mock data** written to test the app. The videos are real, but the notes are not findings (see [MOCK_STUDY.md](coding-desk/projects/mock_study/MOCK_STUDY.md)).

## Testing

95 automated tests, run from `coding-desk/app/`:

```bash
python3 -m unittest discover -s tests -v
```

Every test runs against a temporary copy with a synthetic corpus, never against your projects. The JavaScript tests need Node.js; without it they are skipped.

| Area | What the tests check |
|---|---|
| Spreadsheets (`test_exports.py`) | Every note joins to exactly one video; sub-code roll-up on and off; short column names valid for R and Stata; formula-like text neutralized; export failures reported, not hidden |
| Analysis math (`test_analysis_js.py`, `tests/js/`) | Kappa, log-odds and TF-IDF unit tests; the Analyze tab's code counts match the CSV exports exactly |
| Team coding (`test_team.py`) | Properties and "finished" kept per coder; blind coding; exporting and merging coder files; re-import replaces; codes matched by path |
| Codebook and server (`test_codebook_and_server.py`) | Removing and restoring codes; change history; saves from a stale tab refused; projects kept separate; token and local-host checks |
| Collectors (`test_collectors.py`) | TikTok and YouTube link handling; readable folder names; skipped videos aren't saved |
| Screenshots, renaming, core (`test_screenshots.py`, `test_rename.py`, `test_core.py`) | Only real images saved and served; renaming the library keeps coding attached; code trees, number ranges, caption cleanup |
| Regressions (`test_regressions.py`) | Coder names matched regardless of case and written lowercase in exports; each coder's own memo; adding, editing and deleting notes over HTTP; downloads saved to the chosen videos folder; projects stored in a chosen folder; the folder picker; every control the page's script uses exists; the layout of each page keeps its parts |

I also tested by hand in Chrome on macOS: collecting from TikTok and YouTube, coding the mock study (two coders, 20 double-coded videos) and a 400-video synthetic stress test, and checking each Analyze view against the spreadsheets.

## Known limitations

- **Collecting depends on the platforms.** TikTok often blocks automated downloads, and both sites change without notice. The app updates its downloader and lists what to try, but some downloads will still fail.
- **Windows has no app yet.** On Windows you start Coding Desk from `Start on Windows.bat`, which shows a command window; only the Mac has a double-click app. I tested mainly on macOS.
- **Minor UI Adjustments and Bugs Remain**
  - The buttons on the demo for instance are slightly out of the box. These are small UI fixes that are a little finicky even after several prompts. I made sure they don't impact actual functionality to the best of my ability with the time I had after building out core features.
  - **"Finished only" uses the first coder.** In Analyze, the "Finished only" filter uses the status of the video's first coder, not each coder's own.
### Research
-  **Agreement is per video, not per moment.** Intercoder reliability asks whether both coders used a code somewhere in a video. It doesn't match notes made at different seconds, so it can't tell whether two coders tagged the same moment.
- **Charts are leads, not tests.** Distinctive words and code networks show patterns to look into; they are not significance tests.

## Next steps

1. **Test with researchers.** Have two or three qualitative researchers code a real sample and note where they get stuck.
2. **UX fine-tuning.** Short guides for the Collect and Code pages; move features people miss to where they look first.
3. **One-click start on Windows**, like the Mac app.
4. **Moment-level agreement.** Match two coders' notes within a few seconds of each other, alongside the current per-video agreement.
5. **Code sequences.** Show which codes tend to follow which within a video (for example, a threat followed by a call to action), using the timestamps the app already records.

## Credits

- **Downloads:** [yt-dlp](https://github.com/yt-dlp/yt-dlp) for TikTok and YouTube videos and captions; [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) for joining video and audio; [Playwright](https://playwright.dev/python/) for reading TikTok comments.
- **Methods:**
  - Cohen, J. (1960). A coefficient of agreement for nominal scales. *Educational and Psychological Measurement*, 20(1). Used for kappa and its approximate standard error.
  - Landis, J. R., & Koch, G. G. (1977). The measurement of observer agreement for categorical data. *Biometrics*, 33(1). Used for the "rough band" labels.
  - Monroe, B. L., Colaresi, M. P., & Quinn, K. M. (2008). Fightin' words. *Political Analysis*, 16(4). Used for distinctive words (weighted log-odds).
  - Entman, R. M. (1993). Framing: Toward clarification of a fractured paradigm. *Journal of Communication*, 43(4). Used for the framing codes in the mock codebook.
- **AI assistance:** I used Claude (Anthropic) through Claude Code to help write and test code, draft this README and the slides, and plan the demo. I reviewed and tested what it produced.
- No code was copied from online tutorials. Everything else uses Python's standard library and plain JavaScript.

## Links

- Journals: [1](journals/Journal01.md), [2](journals/Journal02.md), [3](journals/Journal03.md)
- [Presentation](https://drive.google.com/drive/folders/1ZpRqFsLxgcXEI5t7BVjGzjPEQPtXeu1N?usp=sharing)
