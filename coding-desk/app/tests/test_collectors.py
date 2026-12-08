"""Collectors without the network: link checking, and regressions for videos wrongly marked "Saved"."""
import shutil
import tempfile
import types
import unittest
from pathlib import Path

import helpers  # noqa: F401  (puts the app folder on sys.path)
from collectors import tiktok, youtube


def job():
    return {"id": "j", "urls": [], "opts": {}, "status": "running", "items": [], "done": 0, "failed": 0, "current": "", "note": "",
            "cancel": False, "last_error": "", "skip_reason": "", "limits": {}}


class LinkTests(unittest.TestCase):
    def test_tiktok_links(self):
        ok = ["https://www.tiktok.com/@name/video/123", "https://vm.tiktok.com/AbC/", "https://www.tiktok.com/tag/vote"]
        bad = ["https://evil.example/tiktok.com", "ftp://www.tiktok.com/x", "not a link", "https://tiktok.com.evil.example/x"]
        self.assertTrue(all(tiktok.is_tiktok_url(u) for u in ok))
        self.assertFalse(any(tiktok.is_tiktok_url(u) for u in bad))

    def test_youtube_links_are_normalized(self):
        n = youtube.normalize_url
        self.assertEqual(n("https://youtu.be/abc123"), "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(n("https://www.youtube.com/watch?v=abc&list=PL1"), "https://www.youtube.com/watch?v=abc", "a video inside a playlist is just the video")
        self.assertEqual(n("https://www.youtube.com/@chan"), "https://www.youtube.com/@chan/videos", "a channel home goes to its Videos tab")
        self.assertTrue(n("https://www.youtube.com/shorts/xyz").endswith("/shorts/xyz"))
        self.assertIsNone(n("https://vimeo.com/123"))
        self.assertIsNone(n("javascript:alert(1)"))


class DownloadRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="codingdesk_collect_"))
        tiktok.set_home(self.tmp); youtube.set_home(self.tmp)
        self.saved = (tiktok.yt_dlp, youtube.extract_and_download)

    def tearDown(self):
        tiktok.yt_dlp, youtube.extract_and_download = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rows(self, mod):
        return helpers.read_csv(mod.CSV_PATH.read_bytes()) if mod.CSV_PATH.exists() else []

    def test_youtube_video_skipped_by_length_is_not_saved(self):
        def fake(j, url, opts, comments):          # yt-dlp's filter rejected it but still returned its details
            j["skip_reason"] = "longer than 2 minutes (5 min)"
            return {"id": "long1", "title": "Long video"}
        youtube.extract_and_download = fake
        with self.assertRaises(youtube.SkipVideo):
            youtube.download_video(job(), "https://www.youtube.com/watch?v=long1", "long1", {"max_minutes": 2}, False)
        self.assertEqual(self.rows(youtube), [], "no 'ok' row for a video that wasn't downloaded")

    def fake_tiktok(self, *exts):
        inc = self.tmp / "tiktok" / ".incoming" / "777"
        class FakeYDL:                                     # writes where yt-dlp would: the temporary download folder
            def __init__(self, opts): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def extract_info(self, url, download=True):
                inc.mkdir(parents=True, exist_ok=True)
                for ext in exts:
                    (inc / f"777.{ext}").write_bytes(b"x")
                return {"id": "777", "uploader": "creator1", "uploader_id": "6800000000000000001", "timestamp": 1770075471,
                        "description": "Senator says the SAVE Act #politics", "webpage_url": url}
        tiktok.yt_dlp = types.SimpleNamespace(YoutubeDL=FakeYDL)
        return self.tmp / "tiktok"

    def test_tiktok_slideshow_is_skipped_not_saved(self):
        home = self.fake_tiktok("m4a")
        j = job()
        tiktok.collect_one(j, {"id": "777", "webpage_url": "https://www.tiktok.com/@creator1/video/777"}, {"skip_existing": False})
        self.assertTrue(j["items"][0]["status"].startswith("skipped (a photo slideshow"), j["items"][0]["status"])
        self.assertEqual(j["failed"], 0)
        self.assertFalse((home / ".incoming").exists(), "the audio-only leftover is removed")
        self.assertFalse((home / "creator1").exists())
        self.assertFalse(any(r.get("status") == "ok" for r in self.rows(tiktok)))

    def test_tiktok_video_is_saved_in_a_readable_folder(self):
        home = self.fake_tiktok("mp4", "eng-US.vtt")
        j = job()
        tiktok.collect_one(j, {"id": "777", "webpage_url": "https://www.tiktok.com/@creator1/video/777"}, {"skip_existing": False})
        self.assertEqual(j["items"][0]["status"], "ok")
        folder = home / "creator1" / "2026-02-02_23-37-51_senator-says-the-save-act"
        self.assertEqual(sorted(f.name for f in folder.iterdir()), ["captions.eng-US.vtt", "details.json", "video.mp4"])
        self.assertFalse((home / ".incoming").exists(), "the temporary folder is cleaned up")
        rows = self.rows(tiktok)
        self.assertEqual([r["status"] for r in rows], ["ok"])
        self.assertEqual(rows[0]["video_file"], "creator1/2026-02-02_23-37-51_senator-says-the-save-act/video.mp4")


if __name__ == "__main__":
    unittest.main()


class TikTokCaptionRetryTests(unittest.TestCase):
    """TikTok sometimes leaves captions out during long batches: ask once more, captions only."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.saved = (tiktok.ROOT, tiktok.OUT, tiktok.CSV_PATH, tiktok.COMMENTS_CSV, tiktok.COMMENTS_LOG, tiktok.yt_dlp, tiktok.time.sleep)
        tiktok.set_home(self.tmp)
        tiktok.time.sleep = lambda s: None
        self.calls = []
        test = self

        class FakeYDL:
            def __init__(self, o): self.o = o
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def extract_info(self, url, download=True):
                test.calls.append(bool(self.o.get("skip_download")))
                inc = Path(self.o["outtmpl"]).parent.parent / "123"
                inc.mkdir(parents=True, exist_ok=True)
                if not self.o.get("skip_download"):
                    (inc / "123.mp4").write_bytes(b"x")
                elif test.second_has_caps:
                    (inc / "123.eng-US.vtt").write_text("WEBVTT\n")
                return {"id": "123", "uploader": "someone", "timestamp": 1700000000, "title": "hello there"}
        tiktok.yt_dlp = types.SimpleNamespace(YoutubeDL=FakeYDL)

    def tearDown(self):
        (tiktok.ROOT, tiktok.OUT, tiktok.CSV_PATH, tiktok.COMMENTS_CSV, tiktok.COMMENTS_LOG, tiktok.yt_dlp, tiktok.time.sleep) = self.saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def job(self):
        return {"id": "j", "items": [], "note": "", "last_error": "", "cancel": False}

    def test_missing_captions_are_fetched_again(self):
        self.second_has_caps = True
        full, vfile = tiktok.download_video(self.job(), "https://www.tiktok.com/@someone/video/123", "123", {"captions": True})
        self.assertEqual(self.calls, [False, True])
        self.assertTrue(list((self.tmp / "tiktok").glob("someone/*/captions.eng-US.vtt")))

    def test_no_retry_when_captions_are_off(self):
        self.second_has_caps = True
        tiktok.download_video(self.job(), "https://www.tiktok.com/@someone/video/123", "123", {"captions": False})
        self.assertEqual(self.calls, [False])

    def test_video_still_saved_when_retry_finds_none(self):
        self.second_has_caps = False
        full, vfile = tiktok.download_video(self.job(), "https://www.tiktok.com/@someone/video/123", "123", {"captions": True})
        self.assertTrue((self.tmp / "tiktok" / vfile).exists())
