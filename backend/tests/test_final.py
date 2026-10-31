"""Regression tests for the final hardening pass (see BUGFIXES.md BUG-101..BUG-107)."""
import ast
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.kh import answer  # noqa: E402
from app.kh.llm import Ollama  # noqa: E402
from tests.test_core import Base, MockOllama  # noqa: E402
from tests.test_regressions import serve  # noqa: E402

HUB = Path(__file__).resolve().parents[1] / "app" / "api" / "hub.py"


class TestFinal(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv, cls.url = serve(MockOllama)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        super().setUp()
        self.llm = Ollama(self.url)

    def test_bug101_no_route_function_shadows_an_import(self):
        tree = ast.parse(HUB.read_text(encoding="utf-8"))
        imported = set()
        for n in tree.body:
            if isinstance(n, ast.ImportFrom):
                imported |= {a.asname or a.name for a in n.names}
            elif isinstance(n, ast.Import):
                imported |= {(a.asname or a.name).split(".")[0] for a in n.names}
        defs = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.assertEqual(imported & defs, set(), "a route function hides an imported module (breaks Projects & Codebase)")

    def test_bug102_status_is_cached_briefly(self):
        o = Ollama("http://127.0.0.1:9", timeout=1)
        calls = []
        o._status_now = lambda: calls.append(1) or {"running": False, "chat_ready": False, "embed_ready": False}
        o.status(); o.status(); o.status()
        self.assertEqual(len(calls), 1)
        o.status(max_age=0)
        self.assertEqual(len(calls), 2)

    def test_bug103_prompt_is_small(self):
        for i in range(12):
            (self.root / f"doc{i}.txt").write_text(("quarterly budget review item %d. " % i) * 200)
        self.scan()
        answer.ask(self.db, self.llm, "quarterly budget review")
        self.assertLess(len(MockOllama.last_prompt), 5200)

    def test_bug104_pause_never_outlives_its_scan(self):
        import threading
        for i in range(20):
            (self.root / f"f{i}.txt").write_text(f"content number {i}")
        fid = self.add_folder()
        self.ix.pause()
        t = threading.Thread(target=self.ix.scan_folder, args=(fid,)); t.start()
        time.sleep(0.4)
        self.assertEqual(self.ix.status()["state"], "paused")
        self.ix.resume(); t.join(10)
        self.assertEqual(self.ix.status()["state"], "idle")
        self.ix.resume()  # resume while idle must not fake a running scan
        self.assertEqual(self.ix.status()["state"], "idle")
        self.ix.scan_folder(fid)  # next scan is not blocked by a stale flag
        self.assertEqual(self.ix.status()["state"], "idle")

    def test_bug105_embed_pending_after_cancel(self):
        (self.root / "a.txt").write_text("alpha content here")
        self.scan()
        self.ix.cancel()
        self.ix.embedder = self.llm
        class V:
            def upsert(self, *a): pass
            def delete_ids(self, *a): pass
        self.ix.vectors = V()
        self.db.execute("UPDATE files SET semantic=0")
        out = self.ix.embed_pending()
        self.assertEqual(out["embedded"], 1, "a stale cancel flag must not block embedding")
        self.assertEqual(self.ix.status()["state"], "idle")

    def test_bug106_fallback_hides_model_name(self):
        (self.root / "AI prop.txt").write_text("The proposal pilots an assistant for HR.")
        self.scan()
        out = answer.ask(self.db, Ollama("http://127.0.0.1:9", timeout=1), "Summarize AI prop.txt")
        self.assertNotIn("qwen", out["answer"].lower())
        self.assertNotIn("bge", out["answer"].lower())


if __name__ == "__main__":
    unittest.main()
