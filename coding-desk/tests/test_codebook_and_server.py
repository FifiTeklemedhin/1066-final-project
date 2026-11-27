"""Codebook history (archive, restore, change log, stale saves), projects, and the HTTP layer's safety checks."""
import unittest

from helpers import Server, TempApp, read_csv


class CodebookHistoryTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp(videos=25)
        self.m = self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def code(self, name):
        return next(c for c in self.m.state["columns"] if c.get("name") == name)

    def test_remove_archives_and_restore_brings_everything_back(self):
        m = self.m
        parent = self.code("Out-group derogation")
        kids = {c["id"] for c in m.state["columns"] if c.get("parent") == parent["id"]}
        uses = m.codebook_usage()[parent["id"]]["notes"]
        self.assertGreater(uses, 0)
        out = m.apply_schema({"columns": [c for c in m.state["columns"] if c["id"] != parent["id"]]})
        self.assertEqual(len(m.state["archive"]), 1)
        self.assertEqual(m.state["archive"][0]["used_in"], uses)
        actions = [e["action"] for e in m.state["codebook_log"]]
        self.assertEqual(actions.count("removed"), 1)
        self.assertEqual(actions.count("moved"), len(kids), "its sub-codes moved up a level")
        book = read_csv(m.build_codebook())
        self.assertTrue(any(r["status"].startswith("archived") and r["column"].endswith("Out-group derogation") for r in book))
        m.restore_archived(parent["id"])
        self.assertEqual({c["id"] for c in m.state["columns"] if c.get("parent") == parent["id"]}, kids, "sub-codes go back under it")
        self.assertEqual(m.codebook_usage()[parent["id"]]["notes"], uses, "all its coding is back")
        self.assertEqual(m.state["archive"], [])
        self.assertEqual(m.state["codebook_log"][-1]["action"], "restored")

    def test_renaming_a_parent_logs_only_the_parent(self):
        m = self.m
        cols = [dict(c, name="Name calling") if c.get("name") == "Name-calling" else c for c in m.state["columns"]]
        m.apply_schema({"columns": cols})
        self.assertEqual([(e["action"], e["item"].split(" > ")[-1]) for e in m.state["codebook_log"]], [("renamed", "Name calling")])

    def test_stale_tab_save_is_refused_over_http(self):
        srv = Server(self.m)
        try:
            v0 = self.m.state["schema_version"]
            status, _, body = srv.post("/api/schema", {"columns": self.m.state["columns"], "version": v0})
            self.assertEqual(status, 200)
            status, _, body = srv.post("/api/schema", {"columns": self.m.state["columns"], "version": v0})
            self.assertEqual(status, 409); self.assertTrue(body.get("stale"))
        finally:
            srv.close()


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.ctx = TempApp()
        self.m = self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None, None, None)

    def test_create_and_switch_keep_data_separate(self):
        m = self.m
        m.state["settings"]["coder_name"] = "Fifi"
        pid = m.create_project("Pilot: interviews!")
        self.assertRegex(pid, r"^[a-z0-9_]+$")
        self.assertEqual(m.create_project("Pilot: interviews!"), pid + "_2", "names stay unique")
        m.set_project(pid, remember=True)
        self.assertEqual(m.DATA_DIR, m.PROJECTS_DIR / pid / "coding_data")
        self.assertEqual(m.state["settings"]["coder_name"], "Fifi", "a new project starts with your settings")
        self.assertEqual(m.state["videos"], {})
        self.assertIn('"project": "' + pid, m.APP_SETTINGS.read_text())
        for col in m.COLLECTORS.values():
            self.assertTrue(str(col.ROOT).startswith(str(m.PROJECTS_DIR / pid / "library")), "collectors save into the open project")
        m.set_project("main", remember=False)
        self.assertEqual(m.DATA_DIR, m.ROOT / "coding_data")
        with self.assertRaises(ValueError):
            m.create_project("   ")


class HttpSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TempApp(videos=10)
        cls.m = cls.ctx.__enter__()
        cls.srv = Server(cls.m)

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()
        cls.ctx.__exit__(None, None, None)

    def test_requires_token_and_local_host(self):
        self.assertEqual(self.srv.get("/api/state", token=False)[0], 403)
        self.assertEqual(self.srv.get("/api/state", host="evil.example")[0], 403)
        self.assertEqual(self.srv.get("/api/state")[0], 200)

    def test_media_only_serves_library_videos(self):
        self.assertEqual(self.srv.get("/media?v=../coding_data/coding_data.json")[0], 404)

    def test_export_problem_header_is_present(self):
        _, headers, _ = self.srv.get("/api/state")
        self.assertIn("X-Export-Problem", headers)

    def test_switching_projects_is_blocked_while_collecting(self):
        col = next(iter(self.m.COLLECTORS.values()))
        real = col.busy
        col.busy = lambda: True
        try:
            status, _, body = self.srv.post("/api/project", {"open": "main"})
            self.assertEqual(status, 409)
        finally:
            col.busy = real


if __name__ == "__main__":
    unittest.main()
