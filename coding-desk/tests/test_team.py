"""Team coding: per-coder answers, blind coding, and exchanging coder files between two "computers"."""
import copy
import unittest

from helpers import TempApp, read_csv


def count_by(m, coder):
    return sum(1 for v in m.state["videos"].values() for n in v["notes"] if n.get("coder") == coder)


class TeamTests(unittest.TestCase):
    def setUp(self):
        self.lead_ctx, self.coder_ctx = TempApp(videos=30, seed=11), TempApp(videos=30, seed=11)   # same corpus on two computers
        self.lead, self.coder = self.lead_ctx.__enter__(), self.coder_ctx.__enter__()

    def tearDown(self):
        self.lead_ctx.__exit__(None, None, None); self.coder_ctx.__exit__(None, None, None)

    def test_properties_and_finished_are_kept_per_coder(self):
        m = self.lead
        key, v = next((k, v) for k, v in m.state["videos"].items() if v.get("props_by") == "Coder A")
        a_props = dict(v["props"])
        m.state["settings"]["coder_name"] = "Coder Z"
        m.set_props(v, "Coder Z", {"p_lean": "Left"})
        m.set_done(v, "Coder Z", True)
        self.assertEqual(v["props"], a_props, "Coder Z didn't overwrite Coder A's answers")
        self.assertEqual(m.props_for(v, "Coder Z"), {"p_lean": "Left"})
        self.assertEqual(m.props_for(v, "Coder A"), a_props)
        self.assertTrue(m.done_for(v, "Coder Z"))

    def test_blind_coding_shows_only_your_notes(self):
        m = self.lead
        key, v = next((k, v) for k, v in m.state["videos"].items() if len(m.coders_of(v)) > 1)
        m.state["settings"].update(coder_name="Coder B", blind_coding=True)
        self.assertTrue(all(n["coder"] == "Coder B" for n in m.visible_notes(v)))
        row = next(x for x in m.scan_library() if x["key"] == key)
        self.assertEqual(row["notes"], sum(1 for n in v["notes"] if n["coder"] == "Coder B"))
        m.state["settings"]["blind_coding"] = False
        self.assertEqual(len(m.visible_notes(v)), len(v["notes"]))

    def test_export_import_merges_and_reimport_replaces(self):
        lead, coder = self.lead, self.coder
        b_total = count_by(coder, "Coder B")
        for v in lead.state["videos"].values():               # the lead doesn't have Coder B's work yet
            v["notes"] = [n for n in v["notes"] if n["coder"] != "Coder B"]
            (v.get("reliability") or {}).pop("Coder B", None)
        coder.state["settings"]["coder_name"] = "Coder B"
        pkg = coder.build_coder_file()
        self.assertEqual(pkg["coder"], "Coder B")
        self.assertEqual(sum(len(x["notes"]) for x in pkg["videos"]), b_total)
        out = lead.import_coder_file(copy.deepcopy(pkg))
        self.assertEqual((out["notes"], out["missing"], out["codes_added"]), (b_total, 0, 0))
        self.assertEqual(count_by(lead, "Coder B"), b_total)
        out = lead.import_coder_file(copy.deepcopy(pkg))
        self.assertEqual(count_by(lead, "Coder B"), b_total, "re-importing replaces, never duplicates")
        self.assertEqual(out["replaced"], b_total)
        self.assertTrue(any("Coder B" in r["coders"] for r in read_csv(lead.build_videos_export())), "Coder B now appears in videos.csv")

    def test_import_matches_codes_by_path_and_adds_unknown_ones(self):
        lead, coder = self.lead, self.coder
        coder.state["settings"]["coder_name"] = "Coder B"
        pkg = coder.build_coder_file()
        # a different id for an existing code (same path), and a code the lead doesn't have
        target = next(c for c in pkg["codebook"]["columns"] if c.get("name") == "Sarcasm / irony")
        old_id, new_id = target["id"], "c_otherid"
        target["id"] = new_id
        for x in pkg["codebook"]["columns"]:
            if x.get("parent") == old_id: x["parent"] = new_id
        extra = {"id": "c_newcode", "name": "Dog whistle", "type": "bool", "choices": [], "definition": "Coded language", "parent": "", "color": "#123456", "hotkey": None}
        pkg["codebook"]["columns"].append(extra)
        uses = 0
        for pv in pkg["videos"]:
            for n in pv["notes"]:
                if n["vals"].pop(old_id, None):
                    n["vals"][new_id] = True; uses += 1
        pkg["videos"][0]["notes"][0]["vals"]["c_newcode"] = True
        for v in lead.state["videos"].values():
            v["notes"] = [n for n in v["notes"] if n["coder"] != "Coder B"]
        out = lead.import_coder_file(pkg)
        self.assertEqual(out["codes_added"], 1, "only the truly new code is added")
        sarcasm = next(c["id"] for c in lead.state["columns"] if c.get("name") == "Sarcasm / irony")
        got = sum(1 for v in lead.state["videos"].values() for n in v["notes"] if n["coder"] == "Coder B" and n["vals"].get(sarcasm))
        self.assertEqual(got, uses, "notes coded with the renamed-id code land on the lead's code")
        self.assertTrue(any(c.get("name") == "Dog whistle" for c in lead.state["columns"]))
        self.assertEqual(lead.state["codebook_log"][-1]["to"], "imported from Coder B's file")

    def test_unknown_videos_are_reported_and_own_file_is_refused(self):
        lead = self.lead
        pkg = {"format": "coding-desk-coder-file", "version": 1, "coder": "Coder Q", "codebook": {"columns": lead.state["columns"], "properties": []},
               "videos": [{"key": "youtube/nobody/2026-01-01_00-00-00/video.mp4", "video_id": "nope", "notes": [{"id": "x", "t": 1, "text": "hi", "vals": {}}]}]}
        out = lead.import_coder_file(pkg)
        self.assertEqual((out["videos"], out["missing"]), (0, 1))
        with self.assertRaises(ValueError):
            lead.import_coder_file(dict(pkg, coder=lead.me()))
        with self.assertRaises(ValueError):
            lead.import_coder_file({"format": "something else"})


if __name__ == "__main__":
    unittest.main()
