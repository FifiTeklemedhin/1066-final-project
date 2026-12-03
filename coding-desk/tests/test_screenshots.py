"""Screenshots: saving frames, safe serving, attaching to notes, deleting, and exports."""
import base64
import io
import unittest
import zipfile

from helpers import Server, TempApp, read_csv

JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 64).decode()
PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64).decode()


class ScreenshotTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp(videos=8)
        self.m = self.ctx.__enter__()
        self.key = next(item["key"] for item in self.m.scan_library())

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def test_save_names_and_refuses_non_images(self):
        m = self.m
        a = m.save_screenshot(self.key, 72.34, JPEG)
        b = m.save_screenshot(self.key, 72.34, PNG)
        self.assertTrue(a["file"].startswith("screenshots/") and a["file"].endswith("01m12_3s.jpg"), a["file"])
        self.assertTrue(b["file"].endswith(".png"))
        self.assertNotEqual(a["file"], m.save_screenshot(self.key, 72.34, JPEG)["file"], "same second: a new name, nothing overwritten")
        self.assertEqual(len(m.state["videos"][self.key]["shots"]), 3)
        for bad in ("data:image/jpeg;base64," + base64.b64encode(b"not an image").decode(), "javascript:alert(1)", ""):
            with self.assertRaises(ValueError):
                m.save_screenshot(self.key, 1, bad)

    def test_only_files_inside_the_screenshots_folder_are_served(self):
        m = self.m
        shot = m.save_screenshot(self.key, 5, JPEG)
        self.assertIsNotNone(m.screenshot_path(shot["file"]))
        for evil in ("../coding_data/coding_data.json", "coding_data.json", "screenshots/../coding_data.json", "/etc/hosts"):
            self.assertIsNone(m.screenshot_path(evil), evil)
        srv = Server(m)
        try:
            self.assertEqual(srv.get("/shot?f=" + shot["file"])[0], 200)
            self.assertEqual(srv.get("/shot?f=../coding_data/coding_data.json")[0], 404)
            self.assertEqual(srv.get("/shot?f=" + shot["file"], token=False)[0], 403)
        finally:
            srv.close()

    def test_notes_keep_only_this_videos_screenshots_and_delete_cleans_up(self):
        m = self.m
        srv = Server(m)
        try:
            shot = srv.post("/api/screenshot", {"v": self.key, "t": 3.2, "data": JPEG})[2]["shot"]
            status, _, r = srv.post("/api/notes", {"v": self.key, "op": "add", "note": {"t": 3.2, "text": "frame", "vals": {},
                                                                                         "shots": [shot["file"], "screenshots/other/fake.jpg"]}})
            self.assertEqual(status, 200)
            self.assertEqual(r["note"]["shots"], [shot["file"]], "a screenshot from elsewhere can't be attached")
            row = next(x for x in read_csv(m.build_export()) if x["note"] == "frame")
            self.assertEqual(row["screenshots"], shot["file"])
            names = zipfile.ZipFile(io.BytesIO(m.build_zip())).namelist()
            self.assertIn(shot["file"], names, "the zip download includes the frames")
            r = srv.post("/api/screenshot-delete", {"v": self.key, "file": shot["file"]})[2]
            self.assertTrue(r["ok"])
            self.assertEqual(next(n for n in m.state["videos"][self.key]["notes"] if n["text"] == "frame")["shots"], [])
            self.assertIsNone(m.screenshot_path(shot["file"]), "the file is gone")
        finally:
            srv.close()


if __name__ == "__main__":
    unittest.main()
