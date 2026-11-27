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

    def fake_tiktok(self, ext):
        out = self.tmp / "tiktok" / "creator1"
        class FakeYDL:
            def __init__(self, opts): pass
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def extract_info(self, url, download=True):
                out.mkdir(parents=True, exist_ok=True)
                (out / f"777.{ext}").write_bytes(b"x")
                return {"id": "777", "uploader_id": "creator1", "description": "test", "webpage_url": url}
        tiktok.yt_dlp = types.SimpleNamespace(YoutubeDL=FakeYDL)
        return out

    def test_tiktok_slideshow_is_skipped_not_saved(self):
        folder = self.fake_tiktok("m4a")
        j = job()
        tiktok.collect_one(j, {"id": "777", "webpage_url": "https://www.tiktok.com/@creator1/video/777"}, {"skip_existing": False})
        self.assertTrue(j["items"][0]["status"].startswith("skipped (a photo slideshow"), j["items"][0]["status"])
        self.assertEqual(j["failed"], 0)
        self.assertFalse(folder.exists() and any(folder.iterdir()), "the audio-only leftover is removed")
        self.assertFalse(any(r.get("status") == "ok" for r in self.rows(tiktok)))

    def test_tiktok_video_is_saved(self):
        self.fake_tiktok("mp4")
        j = job()
        tiktok.collect_one(j, {"id": "777", "webpage_url": "https://www.tiktok.com/@creator1/video/777"}, {"skip_existing": False})
        self.assertEqual(j["items"][0]["status"], "ok")
        self.assertEqual([r["status"] for r in self.rows(tiktok)], ["ok"])


if __name__ == "__main__":
    unittest.main()
