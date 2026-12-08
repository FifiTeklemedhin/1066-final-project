# Mock study: test data for Coding Desk

This is the **Mock study** project (`coding-desk/projects/mock_study/`; pick "Mock study" in the app's project menu). Paths below are inside this folder.

The coding in `coding_data/` is **mock data** for testing data organization and visualizations. The videos, captions,
comments and metadata are real (collected with the Collect tab on 2026-11-26), but the codes and notes were written by AI
"research assistants" following the codebook below. Don't use them as findings.

**Research question (mock):** How does short-form political video around the 2026 US midterms use polarizing and
moralized rhetoric, and how does that differ by platform (TikTok vs. YouTube Shorts), creator type and political lean?

## What's in it

| | |
|---|---|
| Videos coded | 31 (12 TikTok, 19 YouTube), all under 2 minutes |
| Notes | 184 timestamped notes |
| Coders | Coder A codes everything; Coder B independently double-coded 20 videos (intercoder reliability; the second 10 were added by importing a coder file, Team > Import) |
| Status | 28 finished, 3 in progress |
| Comments | YouTube: up to 60 top comments per video in `library/youtube/comments.csv` (TikTok comments need a login, so none) |
| Also in the library | 8 older, mostly non-political videos with no coding (2 are over 2 minutes) |

Sources span the spectrum: news outlets (ABC, AP, NBC, CNN, Fox, Washington Post, local TV), the White House,
a left-leaning creator (Harry Sisson), a right-leaning shorts channel, politicians (Schumer, Mike Lee, AOC), and rallies.

## Codebook (Codebook button in the app)

Seven top-level codes with sub-codes up to three levels deep, each with a definition:

- **Framing** (Entman 1993): conflict/strategy, threat to democracy, election integrity/fraud, rights and access, economic, human interest
- **Polarizing rhetoric**: us vs. them (partisan label, elites vs. the people); out-group derogation (name-calling, mockery, bad-faith motives; Coe, Kenski & Rains 2014); moralization (care, fairness, loyalty, liberty; Moral Foundations); existential stakes
- **Evidence and claims**: statistic, cites a source, anecdote, unverified claim, fact-check
- **Emotional appeal**: anger, fear, humor (sarcasm, satire), hope
- **Mobilization**: vote/register, engage with content, contact officials/protest
- **Platform vernacular** (Abidin 2021): direct address, stitch/reaction, text overlay, trend/meme
- **Bridging**: acknowledges the other side, common ground

Note fields: **Speaker** (choice), **Intensity** (1-5), **Key quote** (text).
Video properties: primary issue, creator type, apparent political lean, format, overall polarization (1-5), uses music, AI-generated, emotional tone.

## Where the data lives

- `coding_data/coded_notes.csv`: one row per note (both coders; `coder` column), with a 1/0 column per code
- `coding_data/videos.csv`: one row per video: metadata + Coder A's video properties; `coders` lists who coded it.
  Join the two CSVs on `video_file`
- `coding_data/coding_data.json`: everything. For double-coded videos, Coder B's video properties and memo are under
  `videos[<key>].reliability["Coder B"]`, for agreement visualizations.

## Known quirks (realistic coder uncertainty)

- Coders couldn't hear audio, so "Uses music" is a judgment from visuals.
- 8 videos had no captions; those were coded from frames, title and description (memos say so; quotes are blank).
