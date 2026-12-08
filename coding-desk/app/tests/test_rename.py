"""The rename tool: old TikTok/YouTube layouts -> readable folders, with coding and spreadsheets following."""
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the app and tools folders on sys.path)
import rename_library as rl


def write(p: Path, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


class RenameTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="codingdesk_rename_"))
        self.lib, self.data = self.tmp / "library", self.tmp / "coding_data"
        # old TikTok layout: numeric account folder shared by two videos, files named by video id
        tt = self.lib / "tiktok" / "6794901038924923909"
        for vid, ts, desc in (("111", 1775156801, "moral superiority will turn you #fyp"), ("222", 1775243201, "Isn't all this discourse boring?")):
            write(tt / f"{vid}.mp4", "v"); write(tt / f"{vid}.eng-US.vtt", "WEBVTT")
            write(tt / f"{vid}.info.json", {"id": vid, "uploader": "hannahglenn", "uploader_id": "6794901038924923909", "timestamp": ts, "description": desc})
        write(tt.parent / "metadata.csv", "collected_at,id,url,video_file,json_file,caption_file,status\n"
              "x,111,u,downloads/6794901038924923909/111.mp4,downloads/6794901038924923909/111.info.json,downloads/6794901038924923909/111.eng-US.vtt,ok\n")
        # old YouTube layout: <channel>/<post time>/ with no title words
        yt = self.lib / "youtube" / "48news" / "2026-02-02_23-37-51"
        write(yt / "video.mp4", "v"); write(yt / "captions.en.vtt", "WEBVTT"); write(yt / "transcript.txt", "hi"); write(yt / "comments.csv", "a")
        write(yt / "details.json", {"id": "xBAtraAXlFc", "uploader_id": "@48news", "timestamp": 1770075471,
                                    "title": "Chuck Schumer says the SAVE Act is 'nothing more than Jim Crow 2.0'"})
        write(self.data / "coding_data.json", {"settings": {}, "columns": [], "properties": [], "videos": {
            "tiktok/6794901038924923909/111.mp4": {"notes": [{"id": "n1", "t": 1, "text": "kept", "vals": {}}], "done": True},
            "youtube/48news/2026-02-02_23-37-51/video.mp4": {"notes": [{"id": "n2", "t": 2, "text": "also kept", "vals": {}}]}}})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_plan_then_apply_keeps_coding_attached(self):
        moves = rl.plan(self.lib)
        new = {m["old"]: m["new"] for m in moves}
        self.assertEqual(new["tiktok/6794901038924923909/111.mp4"], "tiktok/hannahglenn/2026-04-02_19-06-41_moral-superiority-will-turn-you/video.mp4")
        self.assertEqual(new["youtube/48news/2026-02-02_23-37-51/video.mp4"], "youtube/48news/2026-02-02_23-37-51_chuck-schumer-says-the-save-act/video.mp4")
        self.assertTrue((self.lib / "tiktok/6794901038924923909/111.mp4").exists(), "planning changes nothing")
        rl.apply(moves, self.lib, self.data)
        t1 = self.lib / "tiktok/hannahglenn/2026-04-02_19-06-41_moral-superiority-will-turn-you"
        self.assertEqual(sorted(f.name for f in t1.iterdir()), ["captions.eng-US.vtt", "details.json", "video.mp4"], "only this video's files moved in")
        y1 = self.lib / "youtube/48news/2026-02-02_23-37-51_chuck-schumer-says-the-save-act"
        self.assertEqual(sorted(f.name for f in y1.iterdir()), ["captions.en.vtt", "comments.csv", "details.json", "transcript.txt", "video.mp4"])
        self.assertFalse((self.lib / "tiktok/6794901038924923909").exists(), "the emptied numeric folder is gone")
        state = json.loads((self.data / "coding_data.json").read_text())
        self.assertEqual(state["videos"][f"tiktok/hannahglenn/{t1.name}/video.mp4"]["notes"][0]["text"], "kept")
        self.assertIn(f"youtube/48news/{y1.name}/video.mp4", state["videos"])
        self.assertTrue(list(self.data.glob("coding_data.before-rename-*.json")), "a backup was made")
        row = next(csv.DictReader((self.lib / "tiktok/metadata.csv").read_text(encoding="utf-8-sig").splitlines()))
        self.assertEqual(row["video_file"], f"hannahglenn/{t1.name}/video.mp4")
        self.assertEqual(row["caption_file"], f"hannahglenn/{t1.name}/captions.eng-US.vtt")
        log = list(csv.DictReader((self.data / "library_renames.csv").read_text(encoding="utf-8-sig").splitlines()))
        self.assertEqual(len(log), 3)
        self.assertEqual(rl.plan(self.lib), [], "running it again finds nothing to do")


if __name__ == "__main__":
    unittest.main()
