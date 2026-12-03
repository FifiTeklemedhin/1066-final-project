# Coding Desk

A free, local app for qualitative researchers who study short social-media videos. It does three things in one place:

1. **Collect**: download TikTok and YouTube videos with their captions, transcripts, comments and metadata.
2. **Code**: watch a video, pause, type a note, and tag the moment with codes from a nested codebook.
3. **Analyze**: code frequencies, comparisons across groups, co-occurrence, inter-coder agreement and text analysis of transcripts, all exported as spreadsheets ready for R, Stata or Excel.

Everything stays on the researcher's computer. Nothing is uploaded.

CS 1066 final project.

## Start it

- **Mac:** double-click `coding-desk/Coding Desk.app`.
- **Windows:** double-click `coding-desk/coding.bat`.

You need Python 3.10 or newer. The first launch installs the video downloader, which takes about a minute. The full user guide is in [coding-desk/README.md](coding-desk/README.md).

## What's where

```
README.md               this file
journals/               project journals 1-3
presentation/           slide deck link and demo flow
coding-desk/            the app
├── Coding Desk.app     Mac launcher (built by tools/make_app.py)
├── coding.command      Mac launcher that shows a Terminal window
├── coding.bat          Windows launcher
├── coding_desk.py      the local web server and the Collect/Code pages
├── collectors/         TikTok and YouTube downloaders, readable folder names
├── web/                Analyze tab, analysis math, guided tour
├── tests/              Python and JavaScript tests
├── tools/              app builder, library rename tool, synthetic test-data generator
├── library/            downloaded videos for the main project (the .mp4 files are not in git)
├── coding_data/        the coding and the exported spreadsheets for the main project
├── projects/           other projects, each with its own library/ and coding_data/
├── README.md           user guide
└── MOCK_STUDY.md       about the mock study's test data
```

The coding in `coding-desk/coding_data/` is **mock data** written to test the app. The videos are real, but the notes are not findings (see [MOCK_STUDY.md](coding-desk/MOCK_STUDY.md)).

## Tests

From `coding-desk/`:

```bash
python3 -m unittest discover -s tests -v
```

The JavaScript analysis tests need Node.js and run as part of the suite above.

## Links

- Journals: [1](journals/Journal01.md), [2](journals/Journal02.md), [3](journals/Journal03.md)
- Presentation and demo flow: [presentation/DEMO_FLOW.md](presentation/DEMO_FLOW.md)
