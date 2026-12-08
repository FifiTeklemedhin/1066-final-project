"""Shared test setup: load Coding Desk against a throwaway folder, so tests never touch real projects."""
import importlib.util
import json
import shutil
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))          # so `collectors` imports
if str(APP / "tools") not in sys.path:
    sys.path.insert(0, str(APP / "tools"))

_n = 0


def load_app(tmp: Path, corpus_videos: int = 0, seed: int = 7):
    """A fresh coding_desk module whose main project lives in `tmp` (optionally filled with a small synthetic corpus).
    Spreadsheet rebuilds run immediately instead of in the background, so tests can read them right away."""
    global _n
    _n += 1
    tmp = Path(tmp)
    if corpus_videos:
        import make_stress_corpus
        make_stress_corpus.build(corpus_videos, seed, tmp, media=False, quiet=True)
    spec = importlib.util.spec_from_file_location(f"coding_desk_test_{_n}", APP / "coding_desk.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.ROOT, m.PROJECTS_DIR, m.APP_SETTINGS, m.MAIN_DIR = tmp, tmp / "projects", tmp / "app_settings.json", tmp
    m.schedule_exports = lambda *a, **k: m.write_exports()
    m.set_project("main", remember=False)
    return m


class TempApp:
    """with TempApp(videos=40) as m: ...  -> a loaded app in a temporary folder, cleaned up afterwards."""
    def __init__(self, videos=0, seed=7):
        self.videos, self.seed = videos, seed

    def __enter__(self):
        self.dir = Path(tempfile.mkdtemp(prefix="codingdesk_test_"))
        self.m = load_app(self.dir, self.videos, self.seed)
        return self.m

    def __exit__(self, *exc):
        shutil.rmtree(self.dir, ignore_errors=True)


class Server:
    """Run the app's HTTP handler on a free local port: s.get(path), s.post(path, body) -> (status, headers, json-or-bytes)."""
    def __init__(self, m):
        self.m = m
        self.srv = m.ThreadingHTTPServer(("127.0.0.1", 0), m.Handler)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def _req(self, method, path, body=None, token=True, host=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("X-Token", self.m.TOKEN)
        if host:
            req.add_header("Host", host)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw, status, headers = r.read(), r.status, dict(r.headers)
        except urllib.error.HTTPError as e:
            raw, status, headers = e.read(), e.code, dict(e.headers)
            e.close()
        try:
            return status, headers, json.loads(raw)
        except ValueError:
            return status, headers, raw

    def get(self, path, **kw):
        return self._req("GET", path, **kw)

    def post(self, path, body, **kw):
        return self._req("POST", path, body, **kw)

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def read_csv(data: bytes):
    import csv
    import io
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
