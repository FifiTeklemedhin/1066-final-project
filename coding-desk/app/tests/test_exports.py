"""The three spreadsheets researchers analyze: joins, roll-up, short names, formula safety, coder columns, failures."""
import re
import unittest

from helpers import TempApp, read_csv


class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TempApp(videos=40)
        cls.m = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def setUp(self):
        s = self.m.state["settings"]
        s.update(rollup_codes=True, column_names="full", repeat_video_info=False, empty_bool="0")

    def notes_total(self):
        return sum(len(v.get("notes", [])) for v in self.m.state["videos"].values())

    def test_every_note_joins_to_exactly_one_video(self):
        notes, vids = read_csv(self.m.build_export()), read_csv(self.m.build_videos_export())
        self.assertEqual(len(notes), self.notes_total())
        keys = [v["video_file"] for v in vids]
        self.assertEqual(len(keys), len(set(keys)), "video_file is unique in videos.csv")
        self.assertTrue(all(n["video_file"] in set(keys) for n in notes), "every note's video_file is in videos.csv")
        folders = [v["video_folder"] for v in vids]
        self.assertEqual(len(set(folders)), len(folders), "the readable layout gives every video its own folder")
        self.assertTrue(all(re.match(r"^(tiktok|youtube)/[^/]+/\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_[a-z0-9-]+(-\d+)?$", f) for f in folders), folders[:3])

    def test_rollup_marks_parents_only_when_on(self):
        _, paths, anc = self.m.code_tables(self.m.state["columns"])
        child = next(cid for cid, a in anc.items() if a)               # some sub-code
        parent = paths[anc[child][0]]
        def counts():
            rows = read_csv(self.m.build_export())
            return sum(r[paths[child]] == "1" for r in rows), sum(r[parent] == "1" for r in rows), rows
        c_on, p_on, rows = counts()
        self.assertTrue(all(r[parent] == "1" for r in rows if r[paths[child]] == "1"), "roll-up: a coded sub-code marks its parent")
        self.m.state["settings"]["rollup_codes"] = False
        rows = read_csv(self.m.build_export())
        direct = sum(1 for v in self.m.state["videos"].values() for n in v["notes"] if n["vals"].get(anc[child][0]) is True)
        self.assertEqual(sum(r[parent] == "1" for r in rows), direct, "without roll-up, a parent counts only where it was picked")

    def test_short_names_are_valid_for_r_and_stata(self):
        self.m.state["settings"]["column_names"] = "short"
        for flat in (False, True):
            self.m.state["settings"]["repeat_video_info"] = flat
            for data in (self.m.build_export(), self.m.build_videos_export()):
                head = data.decode("utf-8-sig").splitlines()[0].split(",")
                self.assertEqual(len(head), len(set(head)))
                for h in head:
                    self.assertRegex(h, r"^[a-z][a-z0-9_]{0,31}$")
        book = read_csv(self.m.build_codebook())
        self.assertTrue(all(r["short_name"] for r in book), "codebook.csv maps every column to a short name")

    def test_formula_text_is_neutralized_in_exports(self):
        key = next(k for k, v in self.m.state["videos"].items() if v.get("notes"))
        note = self.m.state["videos"][key]["notes"][0]
        old = note["text"]
        note["text"] = '=HYPERLINK("http://example.invalid","click")'
        try:
            texts = [r["note"] for r in read_csv(self.m.build_export())]
            self.assertIn("'" + note["text"], texts)
            self.assertNotIn(note["text"], texts)
        finally:
            note["text"] = old

    def test_coders_column_lists_who_actually_coded(self):
        rows = {r["video_file"]: r for r in read_csv(self.m.build_videos_export())}
        for key, v in self.m.state["videos"].items():
            expected = "; ".join(c.lower() for c in sorted({n["coder"] for n in v.get("notes", [])}, key=str.lower))   # exports write coder names in lowercase
            self.assertEqual(rows[key]["coders"], expected)
        uncoded = [r for k, r in rows.items() if k not in self.m.state["videos"]]
        self.assertTrue(uncoded and all(r["coders"] == "" for r in uncoded), "uncoded videos have no coders")

    def test_export_failure_is_reported_not_swallowed(self):
        real = self.m.NOTES_FILE
        blocker = real.parent / "blocked_dir"
        blocker.mkdir(exist_ok=True)
        self.m.NOTES_FILE = blocker                                   # writing to a folder fails
        try:
            self.m.write_exports()
            self.assertIn("Couldn't update the spreadsheets", self.m.EXPORT_PROBLEM)
        finally:
            self.m.NOTES_FILE = real
            blocker.rmdir()
        self.m.write_exports()
        self.assertEqual(self.m.EXPORT_PROBLEM, "", "the notice clears after a successful save")

    def test_analysis_payload_matches_state(self):
        d = self.m.analysis_data()
        self.assertEqual(len(d["notes"]), self.notes_total())
        self.assertEqual(len(d["videos"]), 40)
        self.assertTrue(d["rollup"])


if __name__ == "__main__":
    unittest.main()
