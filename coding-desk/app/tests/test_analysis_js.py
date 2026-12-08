"""The browser-side analysis math (web/analysis_core.js), run with Node: its own tests, and a cross-check that the
Analyze tab counts every code exactly as the CSV exports do, with sub-code roll-up on and off. Skipped without Node."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from helpers import APP, TempApp, read_csv

NODE = shutil.which("node")


@unittest.skipUnless(NODE, "Node.js isn't installed (needed only for the JavaScript tests)")
class AnalysisJsTests(unittest.TestCase):
    def test_javascript_unit_tests(self):
        r = subprocess.run([NODE, "--test", str(APP / "tests" / "js")], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])

    def test_analyze_counts_match_exports(self):
        with TempApp(videos=40) as m:
            _, paths, _ = m.code_tables(m.state["columns"])
            for rollup in (True, False):
                m.state["settings"].update(rollup_codes=rollup, column_names="full", empty_bool="0")
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                    json.dump(m.analysis_data(), f)
                js = json.loads(subprocess.run([NODE, str(APP / "tests" / "js" / "count_codes.js"), f.name],
                                               capture_output=True, text=True, timeout=60, check=True).stdout)
                Path(f.name).unlink()
                rows = read_csv(m.build_export())
                py = {cid: sum(r[paths[cid]] == "1" for r in rows) for cid in paths}
                self.assertEqual(js, py, f"Analyze and the CSV disagree (roll-up {'on' if rollup else 'off'})")


if __name__ == "__main__":
    unittest.main()
