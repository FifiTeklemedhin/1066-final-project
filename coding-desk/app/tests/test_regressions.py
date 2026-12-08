"""Regression tests for the features researchers rely on day to day: coder identity, per-coder answers (memo,
properties, finished), notes over HTTP, the spreadsheets, coder files, and the page's structure (every control the
script wires up exists, the Collect/Settings/Annotations/Team/Code layouts keep their pieces)."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import APP, Server, TempApp, read_csv

NODE = shutil.which("node")


def a_video_coded_by(m, coder):
    return next((k, v) for k, v in m.state["videos"].items() if any(n.get("coder") == coder for n in v["notes"]))


# ---------------------------------------------------------------- coder identity
class CoderNameTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp(videos=12, seed=3)
        self.m = self.ctx.__enter__()
        self.srv = Server(self.m)

    def tearDown(self):
        self.srv.close(); self.ctx.__exit__(None, None, None)

    def name(self):
        return self.srv.get("/api/state")[2]["settings"]["coder_name"]

    def test_picking_an_existing_coder_ignores_case(self):
        for typed in ("coder a", "CODER A", "  Coder a  "):
            self.srv.post("/api/settings", {"coder_name": typed})
            self.assertEqual(self.name(), "Coder A", typed)

    def test_a_new_name_is_kept_as_typed(self):
        self.srv.post("/api/settings", {"coder_name": "Dana R."})
        self.assertEqual(self.name(), "Dana R.")

    def test_team_list_offers_existing_coders(self):
        coders = {c["coder"] for c in self.srv.get("/api/team")[2]["coders"]}
        self.assertTrue({"Coder A", "Coder B"} <= coders, coders)

    def test_notes_saved_after_picking_by_case_are_signed_with_the_existing_name(self):
        key, _ = a_video_coded_by(self.m, "Coder A")
        self.m.resolve_video = lambda k: True
        self.srv.post("/api/settings", {"coder_name": "coder a"})
        status, _, body = self.srv.post("/api/notes", {"v": key, "op": "add", "note": {"t": 3, "text": "case check"}})
        self.assertEqual(status, 200)
        self.assertEqual(body["note"]["coder"], "Coder A")


# ---------------------------------------------------------------- exports: lowercase coder names, memo columns
class ExportCoderNameTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp(videos=20, seed=5)
        self.m = self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def test_coder_names_are_lowercase_in_every_spreadsheet(self):
        m = self.m
        for r in read_csv(m.build_export()):
            self.assertEqual(r["coder"], r["coder"].lower())
        for r in read_csv(m.build_videos_export()):
            for col in ("coders", "properties_by", "finished_by"):
                self.assertEqual(r[col], r[col].lower(), col)

    def test_codebook_history_who_is_lowercase(self):
        m = self.m
        m.state["settings"]["coder_name"] = "Coder A"
        cols = [dict(c, definition="changed") if i == 0 else c for i, c in enumerate(m.state["columns"])]
        m.apply_schema({"columns": cols})
        rows = read_csv(m.build_codebook_log())
        self.assertTrue(rows)
        who = [r for r in rows[0].values()][1]
        self.assertEqual(who, "coder a")

    def test_saved_data_keeps_the_original_spelling(self):
        m = self.m
        m.build_export(); m.build_videos_export()
        self.assertTrue(any(n.get("coder") == "Coder A" for v in m.state["videos"].values() for n in v["notes"]))

    def test_videos_csv_has_a_memo_column_per_coder(self):
        heads = list(read_csv(self.m.build_videos_export())[0].keys())
        self.assertIn("video_memo", heads)
        self.assertIn("video_memo_by_coder", heads)
        self.assertLess(heads.index("video_memo"), heads.index("video_memo_by_coder"))

    def test_memo_column_name_is_reserved(self):
        self.assertIn("video_memo_by_coder", self.m.fixed_headers(), "a code can't be named like the memo column")


# ---------------------------------------------------------------- per-coder memo
class MemoTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp(videos=15, seed=9)
        self.m = self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def test_each_coder_keeps_their_own_memo(self):
        m = self.m
        key, v = a_video_coded_by(m, "Coder A")
        m.set_memo(v, "Coder A", "A's view"); m.set_memo(v, "Coder B", "B's view")
        self.assertEqual(m.memo_for(v, "Coder A"), "A's view")
        self.assertEqual(m.memo_for(v, "Coder B"), "B's view")
        self.assertEqual(m.memo_for(v, "Coder Z"), "")

    def test_an_older_single_memo_belongs_to_the_primary_coder(self):
        m = self.m
        key, v = a_video_coded_by(m, "Coder A")
        v.pop("memo_by", None); v["memo"] = "legacy memo"
        primary = m.primary_coder(v)
        self.assertEqual(m.memo_for(v, primary), "legacy memo")
        other = "Coder B" if primary != "Coder B" else "Coder A"
        self.assertEqual(m.memo_for(v, other), "", "another coder doesn't see the primary coder's memo")

    def test_primary_coder_memo_still_fills_the_old_field(self):
        m = self.m
        key, v = a_video_coded_by(m, "Coder A")
        primary = m.primary_coder(v)
        m.set_memo(v, primary, "primary text")
        self.assertEqual(v["memo"], "primary text")
        other = "Somebody Else"
        m.set_memo(v, other, "other text")
        self.assertEqual(v["memo"], "primary text", "another coder never overwrites the primary memo")

    def test_memo_over_http_is_per_coder(self):
        m = self.m
        key, v = a_video_coded_by(m, "Coder A")
        m.resolve_video = lambda k: Path(__file__)
        m.full_meta = lambda *a, **k: {}
        m.captions_for = lambda *a, **k: []
        srv = Server(m)
        try:
            get = lambda: srv.get("/api/video?v=" + __import__("urllib.parse").parse.quote(key))[2]["memo"]
            srv.post("/api/settings", {"coder_name": "Coder A"}); srv.post("/api/video-meta", {"v": key, "memo": "from A"})
            srv.post("/api/settings", {"coder_name": "Coder B"})
            self.assertEqual(get(), "" if m.primary_coder(v) == "Coder A" else get())
            srv.post("/api/video-meta", {"v": key, "memo": "from B"})
            self.assertEqual(get(), "from B")
            srv.post("/api/settings", {"coder_name": "coder a"})
            self.assertEqual(get(), "from A")
        finally:
            srv.close()

    def test_memos_appear_in_videos_csv_labelled_by_coder(self):
        m = self.m
        key, v = a_video_coded_by(m, "Coder A")
        m.set_memo(v, "Coder A", "alpha"); m.set_memo(v, "Coder B", "beta")
        row = next(r for r in read_csv(m.build_videos_export()) if r["video_file"] == key)
        self.assertEqual(row["video_memo_by_coder"], "coder a: alpha | coder b: beta")

    def test_coded_notes_rows_carry_their_own_coders_memo(self):
        m = self.m
        key, v = next((k, v) for k, v in m.state["videos"].items() if {"Coder A", "Coder B"} <= set(m.coders_of(v)))
        m.set_memo(v, "Coder A", "alpha"); m.set_memo(v, "Coder B", "beta")
        m.state["settings"]["repeat_video_info"] = True          # the option that repeats video info (and memo) on each note row
        rows = [r for r in read_csv(m.build_export()) if r["video_file"] == key and r["note"] != "(no notes)"]
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["video_memo"], {"coder a": "alpha", "coder b": "beta"}[r["coder"]])

    def test_memo_travels_in_coder_files(self):
        with TempApp(videos=15, seed=9) as lead:
            m = self.m
            m.state["settings"]["coder_name"] = "Coder B"
            key, v = a_video_coded_by(m, "Coder B")
            m.set_memo(v, "Coder B", "B wrote this at home")
            pkg = m.build_coder_file("Coder B")
            self.assertEqual(next(x for x in pkg["videos"] if x["key"] == key)["memo"], "B wrote this at home")
            lead.state["settings"]["coder_name"] = "Coder A"
            lead.import_coder_file(pkg)
            self.assertEqual(lead.memo_for(lead.state["videos"][key], "Coder B"), "B wrote this at home")
            self.assertNotEqual(lead.memo_for(lead.state["videos"][key], "Coder A"), "B wrote this at home")


# ---------------------------------------------------------------- notes, properties, finished over HTTP
class CodingOverHttpTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp(videos=10, seed=4)
        self.m = self.ctx.__enter__()
        self.m.resolve_video = lambda k: k in self.m.state["videos"]
        self.srv = Server(self.m)
        self.key = next(iter(self.m.state["videos"]))

    def tearDown(self):
        self.srv.close(); self.ctx.__exit__(None, None, None)

    def test_add_update_delete_a_note(self):
        code = next(c["id"] for c in self.m.state["columns"] if c["type"] == "bool")
        _, _, b = self.srv.post("/api/notes", {"v": self.key, "op": "add", "note": {"t": 12.5, "text": "first", "vals": {code: True}}})
        nid = b["note"]["id"]
        self.assertEqual(b["note"]["vals"], {code: True})
        _, _, b = self.srv.post("/api/notes", {"v": self.key, "op": "update", "note": {"id": nid, "t": 13, "text": "edited", "vals": {}}})
        self.assertEqual((b["note"]["text"], b["note"]["t"]), ("edited", 13.0))
        _, _, b = self.srv.post("/api/notes", {"v": self.key, "op": "delete", "note": {"id": nid}})
        self.assertFalse(any(n["id"] == nid for n in self.m.state["videos"][self.key]["notes"]))

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.srv.post("/api/notes", {"v": "nope.mp4", "op": "add", "note": {}})[0], 404)
        self.assertEqual(self.srv.post("/api/notes", {"v": self.key, "op": "explode", "note": {}})[0], 400)
        self.assertEqual(self.srv.post("/api/notes", {"v": self.key, "op": "update", "note": {"id": "missing"}})[0], 404)
        self.assertEqual(self.srv.post("/api/notes", {"v": self.key, "op": "add", "note": {"t": 1}}, token=False)[0], 403)

    def test_unknown_codes_and_out_of_range_times_are_cleaned(self):
        _, _, b = self.srv.post("/api/notes", {"v": self.key, "op": "add", "note": {"t": -40, "text": "x", "vals": {"c_not_real": True}}})
        self.assertEqual(b["note"]["t"], 0.0)
        self.assertEqual(b["note"]["vals"], {})

    def test_finished_and_properties_are_per_coder(self):
        self.srv.post("/api/settings", {"coder_name": "Coder Q"})
        self.srv.post("/api/video-meta", {"v": self.key, "done": True})
        pid = self.m.state["properties"][0]["id"]
        self.srv.post("/api/settings", {"coder_name": "Coder R"})
        v = self.m.state["videos"][self.key]
        self.assertTrue(self.m.done_for(v, "Coder Q"))
        self.srv.post("/api/video-meta", {"v": self.key, "done": False})
        self.assertTrue(self.m.done_for(v, "Coder Q"), "Coder R un-finishing doesn't change Coder Q")
        self.assertFalse(self.m.done_for(v, "Coder R"))
        before = dict(self.m.props_for(v, "Coder Q"))
        self.srv.post("/api/video-props", {"v": self.key, "vals": {pid: self.m.state["properties"][0].get("choices", ["x"])[0] if self.m.state["properties"][0].get("choices") else True}})
        self.assertEqual(self.m.props_for(v, "Coder Q"), before, "Coder R's answers never overwrite Coder Q's")


# ---------------------------------------------------------------- folder picker
class FolderPickerTests(unittest.TestCase):
    """The computer's own folder dialog, faked here so tests never open a window."""
    def setUp(self):
        self.ctx = TempApp()
        self.m = self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def fake(self, returncode=0, stdout="", stderr=""):
        import types
        calls = []
        def run(cmd, **kw):
            calls.append(cmd)
            return types.SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)
        self.m.subprocess = types.SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired)
        self.m.sys = types.SimpleNamespace(platform="darwin")
        return calls

    def test_chosen_folder_is_returned_without_trailing_slash(self):
        calls = self.fake(stdout="/Users/me/Videos for study/\n")
        self.assertEqual(self.m.pick_folder("Pick"), "/Users/me/Videos for study")
        self.assertEqual(calls[0][0], "osascript")

    def test_cancel_returns_none(self):
        self.fake(returncode=1, stderr="execution error: User canceled. (-128)")
        self.assertIsNone(self.m.pick_folder())

    def test_other_failures_are_reported(self):
        self.fake(returncode=1, stderr="something broke")
        with self.assertRaises(RuntimeError):
            self.m.pick_folder()

    def test_prompt_and_start_folder_are_quoted_safely(self):
        calls = self.fake(stdout="/tmp\n")
        self.m.pick_folder('Say "hi"', start=str(APP))
        script = calls[0][-1]
        self.assertIn('\\"hi\\"', script)
        self.assertIn("default location", script)

    def test_endpoint_returns_the_path_or_cancelled(self):
        srv = Server(self.m)
        try:
            self.m.pick_folder = lambda *a: "/chosen/folder"
            self.assertEqual(srv.post("/api/pick-folder", {})[2], {"path": "/chosen/folder", "cancelled": False})
            self.m.pick_folder = lambda *a: None
            self.assertEqual(srv.post("/api/pick-folder", {})[2], {"path": None, "cancelled": True})
            def broken(*a):
                raise RuntimeError("no picker")
            self.m.pick_folder = broken
            self.assertEqual(srv.post("/api/pick-folder", {})[0], 501)
            self.assertEqual(srv.post("/api/pick-folder", {}, token=False)[0], 403)
        finally:
            srv.close()


# ---------------------------------------------------------------- where downloads and projects are stored
class StorageLocationTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp()
        self.m = self.ctx.__enter__()
        self.base = Path(tempfile.mkdtemp(prefix="cd_where_"))

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True); self.ctx.__exit__(None, None, None)

    def homes(self):
        return {k: Path(c.ROOT).parent for k, c in self.m.COLLECTORS.items()}

    def test_downloads_follow_the_videos_folder(self):
        if not self.m.COLLECTORS:
            self.skipTest("collectors unavailable")
        srv = Server(self.m)
        try:
            chosen = self.base / "My scrapes"
            srv.post("/api/settings", {"library_path": str(chosen)})
            self.assertTrue(all(h == chosen for h in self.homes().values()), self.homes())
            self.assertTrue(srv.get("/api/state")[2]["collect"]["reads_library"])
            srv.post("/api/settings", {"library_path": ""})
            self.assertTrue(all(h == self.m.LIBRARY_DIR for h in self.homes().values()))
        finally:
            srv.close()

    def test_videos_folder_cannot_change_mid_download(self):
        if not self.m.COLLECTORS:
            self.skipTest("collectors unavailable")
        col = next(iter(self.m.COLLECTORS.values()))
        busy = col.busy
        col.busy = lambda: True
        srv = Server(self.m)
        try:
            status, _, body = srv.post("/api/settings", {"library_path": str(self.base)})
            self.assertEqual(status, 409)
            self.assertNotEqual(self.m.state["settings"].get("library_path"), str(self.base))
            self.assertEqual(srv.post("/api/settings", {"coder_name": "Coder A"})[0], 200, "other settings still save")
        finally:
            col.busy = busy; srv.close()

    def test_opening_a_project_points_downloads_at_its_videos_folder(self):
        if not self.m.COLLECTORS:
            self.skipTest("collectors unavailable")
        pid = self.m.create_project("Field study")
        self.m.set_project(pid, remember=False)
        self.assertTrue(all(h == self.m.LIBRARY_DIR for h in self.homes().values()))
        self.assertIn(pid, str(self.m.LIBRARY_DIR))

    def test_a_project_can_be_stored_in_a_chosen_folder(self):
        m = self.m
        pid = m.create_project("Soc study", str(self.base))
        folder = self.base / pid
        self.assertTrue((folder / "project.json").is_file())
        self.assertFalse((m.PROJECTS_DIR / pid).exists(), "nothing is created in Coding Desk's own projects folder")
        listed = {p["id"]: p for p in m.list_projects()}
        self.assertEqual(listed[pid]["name"], "Soc study")
        m.set_project(pid, remember=False)
        self.assertEqual(m.PROJECT, pid)
        self.assertEqual(m.DATA_DIR, folder / "coding_data")
        self.assertEqual(m.LIBRARY_DIR, folder / "library")

    def test_a_second_project_with_the_same_name_gets_its_own_folder(self):
        a = self.m.create_project("Twin", str(self.base)); b = self.m.create_project("Twin", str(self.base))
        self.assertNotEqual(a, b)
        self.assertNotEqual(self.m._project_folder(a), self.m._project_folder(b))

    def test_a_missing_folder_is_refused(self):
        with self.assertRaises(ValueError):
            self.m.create_project("Nowhere", str(self.base / "does not exist"))

    def test_creating_over_http_with_a_location(self):
        srv = Server(self.m)
        try:
            status, _, body = srv.post("/api/project", {"create": "Over http", "location": str(self.base)})
            self.assertEqual(status, 200)
            self.assertTrue((self.base / body["current"] / "coding_data").is_dir())
            self.assertEqual(srv.post("/api/project", {"create": "Bad", "location": str(self.base / "nope")})[0], 400)
        finally:
            srv.close()


# ---------------------------------------------------------------- the page: structure and wiring
class PageStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with TempApp() as m:
            cls.html = m.INDEX_HTML
            cls.tour = (APP / "web" / "tour.js").read_text()
            cls.analyze = (APP / "web" / "analyze.js").read_text()
        body = cls.html.split("<script>", 1)
        cls.markup, cls.script = body[0], body[1].split("</script>", 1)[0] if len(body) > 1 else ""

    def ids(self):
        return re.findall(r'\bid="([^"$]+)"', self.markup) + re.findall(r'\bid="([^"$]+)"', self.script)

    def block(self, start, end):
        a = self.markup.index(start)
        return self.markup[a:self.markup.index(end, a)]

    def test_page_was_found(self):
        self.assertIn("<dialog", self.markup)
        self.assertTrue(self.script.strip())

    def test_every_control_the_script_uses_exists(self):
        have = set(self.ids())
        used = set(re.findall(r'\$\("([A-Za-z][\w-]*)"\)', self.script))
        self.assertFalse(sorted(used - have), "the script refers to elements that aren't on the page")

    def test_element_ids_are_unique(self):
        ids = re.findall(r'\bid="([^"$]+)"', self.markup)
        dups = sorted({i for i in ids if ids.count(i) > 1})
        self.assertFalse(dups, dups)

    @unittest.skipUnless(NODE, "Node.js isn't installed")
    def test_page_script_parses(self):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(self.script)
        r = subprocess.run([NODE, "--check", f.name], capture_output=True, text=True)
        Path(f.name).unlink()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_tour_points_only_at_things_that_exist(self):
        have = set(self.ids())
        for sel in re.findall(r'el:\s*"#([\w-]+)"', self.tour):
            self.assertIn(sel, have, "tour step targets #" + sel)

    # Collect
    def test_collect_has_heading_and_description(self):
        self.assertIn("<h2>Video Collectors</h2>", self.markup)
        self.assertIn("Coding Desk downloads YouTube and TikTok videos with their details, captions and comments.", self.markup)

    def test_collect_settings_are_grouped_and_ids_unchanged(self):
        for plat in ("tiktok", "youtube"):
            form = self.block(f'data-form="{plat}"', "</fieldset>\n          </div>")
            legends = re.findall(r"<legend>(\w+)</legend>", form)
            self.assertEqual(legends, ["General", "Captions", "Comments", "Login"], plat)
        for i in ("ttUrls ttCaptions ttSkip ttComments ttCookies ttMaxc ttLimit ttDelay ytUrls ytQ ytN ytByDate ytCaptions "
                  "ytLangs ytComments ytMaxc ytSort ytReplies ytQuality ytMaxMin ytLimit ytDelay ytSkip ytCookies").split():
            self.assertIn(f'id="{i}"', self.markup, i)

    def test_options_that_need_steps_open_a_closable_popup(self):
        for box, pop in (("ttComments", "popTtComments"), ("ttCookies", "popTtCookies"), ("ytCookies", "popYtCookies")):
            self.assertRegex(self.markup, rf'id="{box}" data-pop="{pop}"')
            dlg = self.markup[self.markup.index(f'<dialog id="{pop}"'):]
            dlg = dlg[:dlg.index("</dialog>")]
            self.assertIn('class="x"', dlg); self.assertIn('class="primary ok"', dlg)
        self.assertIn("I've logged into TikTok", self.markup)

    def test_troubleshooting_lives_under_progress_as_lists(self):
        prog = self.markup[self.markup.index("Progress <span"):]
        prog = prog[:prog.index("</section>")]
        self.assertEqual(prog.count('class="cfail"'), 2)
        self.assertEqual(prog.count("<ol>"), 2)
        self.assertNotIn("If downloads keep failing", self.block('data-form="tiktok"', "Progress <span"))

    def test_progress_shows_page_links_and_long_links_cannot_stretch_the_page(self):
        for plat in ("tiktok", "youtube"):
            src = (APP / "collectors" / f"{plat}.py").read_text()
            self.assertIn('job["current"] = t.get("webpage_url") or t.get("url") or url', src, plat)
        self.assertIn(".collect .body { grid-template-columns:minmax(0,1fr); }", self.html)
        self.assertIn("text-overflow:ellipsis", self.html[self.html.index(".jcur {"):][:200])

    def test_save_folder_is_shown_once(self):
        self.assertNotIn("Saving to <code>", self.script)

    # Header, Settings, Annotations, Team
    def test_header_has_settings_and_quit_but_not_codebook_or_metadata(self):
        header = self.markup[self.markup.index("<header"):self.markup.index("</header>")]
        self.assertIn('id="btnSettings"', header); self.assertIn('id="btnQuit"', header)
        self.assertNotIn('id="btnCodebook"', header); self.assertNotIn('id="btnMeta"', header)
        self.assertNotIn('id="btnLib"', header); self.assertNotIn('id="btnPrev"', header)

    def test_settings_opens_annotations_and_metadata(self):
        dlg = self.block('<dialog id="dlgSettings">', "</dialog>")
        self.assertIn('id="btnCodebook"', dlg); self.assertIn('id="btnMeta"', dlg)
        self.assertNotIn("Quit", dlg)

    def test_videos_folder_has_a_folder_picker(self):
        dlg = self.block('<dialog id="dlgSettings">', "</dialog>")
        self.assertIn('id="sLib"', dlg); self.assertIn('id="sLibPick"', dlg); self.assertIn('id="sLibReset"', dlg)
        self.assertIn('"/api/pick-folder"', self.script)

    def test_coder_name_boxes_suggest_existing_coders(self):
        self.assertIn('id="sCoder" list="coderList"', self.markup)
        self.assertIn('id="tName" list="coderList"', self.markup)
        self.assertIn('<datalist id="coderList">', self.markup)

    def test_annotations_dialog(self):
        dlg = self.block('<dialog id="dlgCols">', "</dialog>")
        self.assertIn('<div class="dh">Annotations</div>', dlg)
        for tab in ("Codes", "Note fields", "Video properties", "History"):
            self.assertIn(f">{tab}</button>", dlg)
        self.assertLess(dlg.index('id="colAdd"'), dlg.index('id="colList"'), "the add button is above the list")
        self.assertIn('"Add a top-level code"', self.script)

    def test_code_rows_have_clear_nesting_controls(self):
        for label in ("&uarr; Up", "&darr; Down", "&larr; Un-nest", "Nest &rarr;", "+ Sub-code", "+ Add a sub-code to"):
            self.assertIn(label, self.script, label)
        self.assertIn("data-tog=", self.script)
        self.assertIn("kOpen.add(me.id)", self.script, "adding a sub-code opens its parent")

    def test_team_help_is_behind_a_question_mark(self):
        dlg = self.block('<dialog id="dlgTeam">', "</dialog>")
        self.assertIn('id="tHowBtn"', dlg)
        self.assertIn('id="tHow" hidden', dlg)
        self.assertNotIn("<details", dlg)

    # Code page
    def test_right_side_tabs(self):
        tabs = re.findall(r'data-p="(\w+)"', self.block('<section class="card" id="right">', "</section>"))
        self.assertEqual(tabs, ["pNotes", "pTrans", "pVnotes", "pVideo"])

    def test_video_notes_tab_holds_memo_properties_screenshots_and_finished(self):
        a = self.script.index('$("vnotesTab").innerHTML = `')
        tpl = self.script[a:self.script.index("`;", a)]
        for piece in ('id="memo"', 'id="propBox"', "Screenshots", 'id="done"'):
            self.assertIn(piece, tpl, piece)
        b = self.script.index('$("videoTab").innerHTML = `')
        meta = self.script[b:self.script.index("`;", b)]
        self.assertNotIn('id="memo"', meta)

    def test_video_list_collapses_from_its_own_button_and_next_is_under_the_player(self):
        lib = self.block('<section class="card" id="lib">', '<div class="tools">')
        self.assertIn('id="btnLib"', lib); self.assertIn('id="btnLibOpen"', lib)
        stage = self.block('<section class="card stage" id="stage">', "</section>")
        self.assertIn('id="btnPrev"', stage); self.assertIn('id="btnNext"', stage)

    # Analyze
    def test_kappa_values_are_in_their_own_column(self):
        self.assertIn('class="kval"', self.analyze)
        a = self.analyze.index('<td class="kbar">')
        self.assertNotIn("<text", self.analyze[a:self.analyze.index("</svg>", a)], "no number drawn over the interval line")


if __name__ == "__main__":
    unittest.main()
