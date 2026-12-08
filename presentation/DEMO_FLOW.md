# Coding Desk: presentation and demo flow

Total: **under 5 minutes**. Slides about 2:25 (2:10 without the last slide), demo about 3:00.
Deck: https://claude.ai/artifact/ChHqXZu2BxCsESNFBreyhV (speaker notes are on each slide).

## Slides (about 2:25)

| # | Slide | Say (short) | Time |
|---|---|---|---|
| 1 | Coding Desk | What it is in one sentence. | 0:10 |
| 2 | What is coding? | A politician's quote becomes coded rows (us vs. them, threat, call to action) that can be counted across videos. | 0:20 |
| 3 | The problem | Researchers collect, code (label what happens at each moment) and compare. Mostly by hand; no free tool does all three. | 0:20 |
| 4 | Each tool covers one piece | NVivo: paid, no TikTok. QualCoder: text-first. Downloaders: collect only. Coding Desk: all three, free, videos kept. | 0:20 |
| 5 | One local app, three steps | Double-click to open; readable folders; transcript follows along; coder agreement. This is the flow you're about to see. | 0:25 |
| 6 | Three choices shaped the build | Local-first; moments plus a code tree into clean spreadsheets; every chart leads back to evidence. | 0:35 |
| 7 | What's next | Researcher testing, UX fine-tuning, one click on Windows. Peer presentation only: drop it from the Dec 7 submission. | 0:15 |

## Demo (about 3:00): one story, following the problem statement

The story: *"I'm studying how politicians talk about the SAVE Act on short-form video."*
Each part answers one piece of the problem slide: collecting, coding, comparing.

### 1. Collect: 0:00–0:30 (answers "research tools don't import TikTok or YouTube")
1. Click **Collect** → **YouTube**. Paste one short link you prepared.
2. Untick **Also collect comments** (keeps it fast) and press **Start collecting**.
3. Say: *"It downloads the video, captions and metadata into folders on my computer, named by creator, date and title, not a cloud service."*
4. Don't wait for it. Move on, and come back at the end.

### 2. Code: 0:30–1:30 (answers "timestamps and codes copied into spreadsheets by hand")
1. Click **Code**. In the video list, open **"Chuck Schumer says the SAVE Act is 'nothing more than Jim Crow 2.0'."** Click the **Transcript** tab on the right.
2. Play it. Point at the transcript: *"The words scroll along with the video."* When he says "Jim Crow", press **N**: the video pauses and the time is captured.
3. Type a short note, e.g. *"Historical analogy casts the bill as voter suppression."*
4. In **Add a code**, click **▸ Polarizing rhetoric**, then **▸ Moralization**, then **Fairness / cheating**. Set **Intensity** to 4.
5. Click **Screenshot** (or **Alt+S**; plain S would type into the note) to attach the exact frame, then click back in the note and press **Enter**. Point at the new row: time, note, code tag and screenshot, all saved on this computer (the replicability point from slide 5).

### 3. Analyze: 1:30–2:35 (answers "comparing codes across groups"; shows key decision 3)
1. Click **Analyze** → **Compare groups**. Set **Compare by** to **Apparent political lean**.
2. Point at **Us vs. them** and **Out-group derogation**: much higher for left- and right-leaning videos than center ones.
3. Click one of those cells. The drawer lists the actual moments, with quotes.
4. Click **Open at 0:…** on one: it jumps to that second of that video. Say: *"Every number leads back to the evidence."*
5. **Intercoder reliability**, 10 seconds: Coder A vs. Coder B. Point at the tiles: **20 videos coded by both, 22 of 33 codes at kappa .60 or higher**. Say: *"Two coders, coded blind and merged from a file, compared code by code with confidence intervals. The low ones are where the codebook needs work."*

### 4. Close: 2:35–3:00
1. **Download** → **Everything (zip)**: *"Analysis-ready spreadsheets for Excel, R or Stata."*
2. Glance back at **Collect**: the video from step 1 is saved (or still finishing).
3. Last line: *"Three tools become one, and the data never leaves my computer."*

## Before you present (checklist)

- [ ] **Open Coding Desk.app** (in the coding-desk folder; quit any older copy first with the **Quit** button next to Settings) so it runs the latest version.
- [ ] Project menu (top left) shows **Mock study**, coding as **Coder A**. **Team** → blind coding **off** (so the Schumer video shows both coders' notes, each tagged).
- [ ] Open the app once before presenting so the welcome tour doesn't pop up mid-demo (or press Skip).
- [ ] Pick the YouTube link for step 1: a short (under 1 minute) that **isn't already collected**. Test it once at home on the same Wi-Fi.
- [ ] Browser zoomed to about 125%, full screen, other tabs closed.
- [ ] Practice once with a timer. Delete the practice note afterwards (Edit → Delete note).
- [ ] **Backup:** record one clean run of the demo. If the Wi-Fi or a download fails, play the recording or skip step 1 ("this one's already collected").

## What not to demo (keep it to the major flow)
Projects, the stress-test corpus, the codebook history, the team file import itself, text analysis, the guided tour. Mention them in one sentence only if asked.
