"""Pure functions in coding_desk.py: the codebook tree, cleaning, names, spreadsheet safety, captions."""
import re
import unittest

from helpers import TempApp


class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TempApp()
        cls.m = cls.ctx.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def codes(self):
        return [{"id": "c_a", "name": "Humor", "type": "bool", "parent": ""},
                {"id": "c_b", "name": "Dark humor", "type": "bool", "parent": "c_a"},
                {"id": "c_c", "name": "Gallows", "type": "bool", "parent": "c_b"},
                {"id": "c_d", "name": "Anger", "type": "bool", "parent": ""}]

    def test_code_paths_and_ancestors(self):
        by_id, paths, anc = self.m.code_tables(self.codes())
        self.assertEqual(paths["c_c"], "Humor > Dark humor > Gallows")
        self.assertEqual(anc["c_c"], ["c_b", "c_a"])
        self.assertEqual(anc["c_d"], [])

    def test_rollup_on_and_off(self):
        by_id, _, anc = self.m.code_tables(self.codes())
        direct, eff = self.m.applied_codes({"c_c": True}, by_id, anc, rollup=True)
        self.assertEqual(direct, {"c_c"}); self.assertEqual(eff, {"c_a", "c_b", "c_c"})
        _, eff = self.m.applied_codes({"c_c": True}, by_id, anc, rollup=False)
        self.assertEqual(eff, {"c_c"})

    def test_clean_columns_fixes_bad_trees(self):
        raw = [{"id": "c_x", "name": "X", "type": "bool", "parent": "c_y", "hotkey": 1},
               {"id": "c_y", "name": "Y", "type": "bool", "parent": "c_x", "hotkey": 1},        # a loop, and a duplicate hotkey
               {"id": "c_1", "name": "L1", "type": "bool", "parent": ""}, {"id": "c_2", "name": "L2", "type": "bool", "parent": "c_1"},
               {"id": "c_3", "name": "L3", "type": "bool", "parent": "c_2"}, {"id": "c_4", "name": "L4", "type": "bool", "parent": "c_3"},
               {"id": "c_5", "name": "L5", "type": "bool", "parent": "c_4"},                     # 5 levels deep: one too many
               {"id": "c_n", "name": "Score", "type": "number", "min": 9, "max": 1}]
        out = {c["id"]: c for c in self.m.clean_columns(raw, "c")}
        self.assertTrue(out["c_x"]["parent"] == "" or out["c_y"]["parent"] == "", "a parent loop must be broken")
        self.assertEqual(sum(1 for c in out.values() if c.get("hotkey") == 1), 1, "a hotkey belongs to one code")
        self.assertEqual(out["c_5"]["parent"], "", "codes nest at most 4 levels")
        self.assertTrue(all(c["color"] for c in out.values() if c["type"] == "bool" and not c["parent"]), "top-level codes get a color")
        self.assertEqual((out["c_n"]["min"], out["c_n"]["max"]), (1.0, 9.0), "a reversed range is swapped")

    def test_number_ranges_are_enforced(self):
        col = {"type": "number", "min": 1.0, "max": 5.0}
        self.assertEqual(self.m.clean_val(col, "3"), 3.0)
        self.assertIsNone(self.m.clean_val(col, 9))
        self.assertIsNone(self.m.clean_val(col, 0))
        self.assertIsNone(self.m.clean_val(col, "abc"))
        self.assertEqual(self.m.number_range(col), "1 to 5")
        self.assertEqual(self.m.number_range({"min": 0, "max": None}), "at least 0")

    def test_spreadsheet_formulas_are_neutralized(self):
        s = self.m.sheet_safe
        self.assertEqual(s('=HYPERLINK("x")'), "'=HYPERLINK(\"x\")")
        self.assertEqual(s("+1 555"), "'+1 555")
        self.assertEqual(s("@user"), "'@user")
        self.assertEqual(s("-0.5"), "-0.5")
        self.assertEqual(s(-2.5), -2.5)
        self.assertEqual(s("plain text"), "plain text")
        self.assertEqual(s(""), "")

    def test_short_names_are_safe_and_unique(self):
        cols = self.codes() + [{"id": "c_e", "name": "Dark humor", "type": "bool", "parent": "c_d"},   # same name, other branch
                               {"id": "c_f", "name": "A very long code name that keeps going and going", "type": "bool", "parent": "c_a"},
                               {"id": "c_g", "name": "2020 election", "type": "bool", "parent": ""}]
        names = self.m.short_names(self.m.clean_columns(cols, "c"))
        self.assertEqual(len(set(names.values())), len(names), "short names must be unique")
        for n in names.values():
            self.assertRegex(n, r"^[a-z][a-z0-9_]{0,31}$")
        self.assertEqual(names["c_b"], "humor_dark_humor")

    def test_captions_decode_entities_and_skip_rolling_repeats(self):
        vtt = ("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n&gt;&gt; Senator, it&#39;s &amp; done\n\n"
               "00:00:02.000 --> 00:00:03.000\nSenator, it's & done\nand more\n")
        cues = self.m.parse_captions(vtt)
        self.assertEqual(cues[0]["text"], "Senator, it's & done")
        self.assertEqual(cues[1]["text"], "and more", "a rolling caption's repeated line is dropped")


if __name__ == "__main__":
    unittest.main()
