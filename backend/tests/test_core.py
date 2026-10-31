import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.kh import answer, expert, search  # noqa: E402
from app.kh.db import Database  # noqa: E402
from app.kh.indexer import Indexer, Watcher  # noqa: E402
from app.kh.llm import LLMUnavailable, Ollama  # noqa: E402


def make_pdf(path, pages):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path))
    for t in pages:
        c.drawString(72, 750, t)
        c.showPage()
    c.save()


class MockOllama(BaseHTTPRequestHandler):
    last_prompt = None

    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send({"models": [{"name": "qwen3:4b"}, {"name": "bge-m3:latest"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/chat":
            MockOllama.last_prompt = body["messages"][1]["content"]
            self._send({"message": {"content": "<think>hidden reasoning</think>## Answer\nIt proposes an AI pilot [S1]."}})
        else:
            self._send({"embeddings": [[1.0, 0.0] for _ in body["input"]]})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "docs"
        self.root.mkdir()
        self.db = Database(self.tmp / "t.sqlite3")
        self.ix = Indexer(self.db)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add_folder(self):
        return self.db.execute("INSERT INTO folders(path,added_at) VALUES(?,0)", (str(self.root),)).lastrowid

    def scan(self):
        fid = getattr(self, "fid", None) or self.add_folder()
        self.fid = fid
        self.ix.scan_folder(fid)
        return fid


class TestExtractionAndIndexing(Base):
    def test_formats_and_errors(self):
        from docx import Document
        from pptx import Presentation
        make_pdf(self.root / "AI prop.pdf", ["AI proposal: pilot a local assistant.", "Budget is under review."])
        d = Document(); d.add_heading("Leave Policy", 1); d.add_paragraph("Employees get leave."); d.save(self.root / "p.docx")
        pr = Presentation(); s = pr.slides.add_slide(pr.slide_layouts[1]); s.shapes.title.text = "Roadmap"; pr.save(self.root / "d.pptx")
        (self.root / "n.md").write_text("# Notes\nhello world")
        (self.root / "p.html").write_text("<html><script>evil()</script><p>Visible text</p></html>")
        (self.root / "t.csv").write_text("a,b\n1,2\n")
        (self.root / "m.py").write_text("def hello():\n    return 1\n")
        (self.root / "empty.txt").write_text("")
        (self.root / "bad.pdf").write_bytes(b"%PDF-1.4 garbage")
        (self.root / "bin.txt").write_bytes(b"\x00\x01\x02" * 100)
        self.scan()
        st = {r["name"]: r for r in self.db.query("SELECT * FROM files")}
        for ok in ("AI prop.pdf", "p.docx", "d.pptx", "n.md", "p.html", "t.csv", "m.py"):
            self.assertEqual(st[ok]["status"], "indexed", (ok, st[ok]["error"]))
        self.assertIn(st["empty.txt"]["status"], ("skipped",))
        self.assertEqual(st["bad.pdf"]["status"], "failed")
        self.assertEqual(st["bin.txt"]["status"], "failed")
        txt = " ".join(r["text"] for r in self.db.query("SELECT text FROM chunks"))
        self.assertNotIn("evil()", txt)
        pg = self.db.query("SELECT page FROM chunks WHERE file_id=?", (st["AI prop.pdf"]["id"],))
        self.assertEqual(sorted(p["page"] for p in pg), [1, 2])

    def test_exclusions_incremental_dup_rename_delete(self):
        (self.root / "node_modules").mkdir(); (self.root / "node_modules" / "x.txt").write_text("skip me")
        (self.root / "a.txt").write_text("alpha content here")
        (self.root / "b.txt").write_text("alpha content here")  # duplicate
        self.scan()
        names = {r["name"]: r["status"] for r in self.db.query("SELECT name,status FROM files")}
        self.assertNotIn("x.txt", names)
        self.assertEqual(sorted(names.values()), ["duplicate", "indexed"])
        # unchanged rescan does not reprocess
        before = self.db.one("SELECT indexed_at FROM files WHERE status='indexed'")["indexed_at"]
        time.sleep(0.02); self.scan()
        self.assertEqual(self.db.one("SELECT indexed_at FROM files WHERE status='indexed'")["indexed_at"], before)
        # modify
        (self.root / "a.txt").write_text("alpha content CHANGED zebra")
        self.scan()
        self.assertTrue(search.keyword_chunks(self.db, "zebra"))
        # rename keeps one row, no reprocessing
        os.rename(self.root / "a.txt", self.root / "renamed.txt")
        self.scan()
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM files WHERE name='renamed.txt'")["n"], 1)
        # delete
        os.remove(self.root / "renamed.txt"); self.scan()
        self.assertFalse(search.keyword_chunks(self.db, "zebra"))
        self.assertTrue((self.root / "b.txt").exists())  # originals untouched

    def test_originals_never_modified(self):
        p = self.root / "keep.txt"; p.write_text("original"); m = p.stat().st_mtime
        self.scan()
        self.assertEqual(p.read_text(), "original"); self.assertEqual(p.stat().st_mtime, m)

    def test_remove_folder_index_keeps_files(self):
        p = self.root / "keep.txt"; p.write_text("some content")
        fid = self.scan(); self.ix.remove_folder_index(fid)
        self.assertTrue(p.exists())
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM chunks")["n"], 0)

    def test_pause_resume(self):
        for i in range(30):
            (self.root / f"f{i}.txt").write_text(f"content number {i}")
        fid = self.add_folder(); self.ix.pause()
        t = threading.Thread(target=self.ix.scan_folder, args=(fid,)); t.start()
        time.sleep(0.5)
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM files")["n"], 0)
        self.ix.resume(); t.join(10)
        self.assertEqual(self.db.one("SELECT COUNT(*) n FROM files WHERE status='indexed'")["n"], 30)

    def test_watcher(self):
        """With watchdog: live add/delete events update the index. Without it: Watcher reports unavailable (loudly)
        and manual rescans keep working. Never silently passes without exercising one of the two behaviours."""
        try:
            import watchdog  # noqa: F401
        except ImportError:
            import warnings
            warnings.warn("watchdog NOT installed: live monitoring untested; run pip install -r backend/requirements.txt")
            fid = self.add_folder()
            (self.root / "live.txt").write_text("watcher found quokka")
            w = Watcher(self.ix, debounce=0.3)
            self.assertFalse(w.start([{"id": fid, "path": str(self.root)}]))
            self.assertFalse(w.available)
            self.ix.scan_folder(fid)
            self.assertTrue(search.keyword_chunks(self.db, "quokka"))
            return
        fid = self.add_folder()
        w = Watcher(self.ix, debounce=0.3)
        self.assertTrue(w.start([{"id": fid, "path": str(self.root)}]))
        try:
            (self.root / "live.txt").write_text("watcher found quokka")
            for _ in range(40):
                if search.keyword_chunks(self.db, "quokka"):
                    break
                time.sleep(0.25)
            self.assertTrue(search.keyword_chunks(self.db, "quokka"))
            os.remove(self.root / "live.txt")
            for _ in range(40):
                if not search.keyword_chunks(self.db, "quokka"):
                    break
                time.sleep(0.25)
            self.assertFalse(search.keyword_chunks(self.db, "quokka"))
        finally:
            w.stop()


class TestWatcherDegradesGracefully(Base):
    def test_without_watchdog_start_reports_unavailable_and_scan_still_works(self):
        import builtins
        real = builtins.__import__

        def blocked(name, *a, **k):
            if name.startswith("watchdog"):
                raise ImportError("blocked for test")
            return real(name, *a, **k)
        (self.root / "a.txt").write_text("alpha quokka")
        fid = self.add_folder()
        builtins.__import__ = blocked
        try:
            w = Watcher(self.ix)
            self.assertFalse(w.start([{"id": fid, "path": str(self.root)}]))
            self.assertFalse(w.available)
        finally:
            builtins.__import__ = real
        self.ix.scan_folder(fid)
        self.assertTrue(search.keyword_chunks(self.db, "quokka"))

    def test_state_starts_and_rescans_without_watchdog(self):
        import builtins
        from app.core.state import State
        real = builtins.__import__

        def blocked(name, *a, **k):
            if name.startswith("watchdog"):
                raise ImportError("blocked for test")
            return real(name, *a, **k)
        (self.root / "b.txt").write_text("bravo quokka")
        os.environ["KH_DATA_DIR"] = str(self.tmp / "appdata")
        builtins.__import__ = blocked
        try:
            st = State()
        finally:
            builtins.__import__ = real
        try:
            self.assertFalse(st.watcher.available)
            fid = st.db.execute("INSERT INTO folders(path,added_at) VALUES(?,0)", (str(self.root),)).lastrowid
            st.indexer.scan_folder(fid)
            self.assertTrue(search.keyword_chunks(st.db, "quokka"))
        finally:
            st.close()
            os.environ.pop("KH_DATA_DIR", None)

    def test_watchdog_declared_and_bundled(self):
        root = Path(__file__).resolve().parents[2]
        self.assertIn("watchdog", (root / "backend" / "requirements.txt").read_text())
        self.assertIn("watchdog", (root / "scripts" / "build-backend.js").read_text())


class TestSearchAndAnswer(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), MockOllama)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        super().setUp()
        make_pdf(self.root / "AI prop.pdf", ["AI proposal: pilot a local assistant for HR."])
        (self.root / "other.txt").write_text("Cafeteria menu: pilot pizza on Friday. The assistant is lunch.")
        (self.root / "ai_prop_copy").mkdir()
        self.scan()
        self.llm = Ollama(self.url)

    def test_filename_exact_first(self):
        r = search.search_files(self.db, "AI prop.pdf")
        self.assertEqual(r[0]["file"]["name"], "AI prop.pdf")
        self.assertIn("Exact filename match", r[0]["why"])

    def test_content_search_and_filters(self):
        r = search.search_files(self.db, "cafeteria pizza")
        self.assertEqual(r[0]["file"]["name"], "other.txt")
        self.assertEqual(search.search_files(self.db, "pizza", {"exts": [".pdf"]}), [])

    def test_named_pdf_question_uses_only_that_file(self):
        out = answer.ask(self.db, self.llm, "Tell me what's written in AI prop.pdf.")
        self.assertEqual(out["mode"], "llm")
        self.assertNotIn("hidden reasoning", out["answer"])
        self.assertEqual({s["file"] for s in out["sources"]}, {"AI prop.pdf"})
        self.assertEqual(out["sources"][0]["page"], 1)
        self.assertIn("untrusted_document_context", MockOllama.last_prompt)
        self.assertNotIn("pizza", MockOllama.last_prompt)

    def test_no_evidence_skips_llm(self):
        MockOllama.last_prompt = None
        out = answer.ask(self.db, self.llm, "What is the CEO's salary for 2031?")
        self.assertEqual(out["mode"], "no_evidence"); self.assertEqual(out["sources"], [])
        self.assertIsNone(MockOllama.last_prompt)

    def test_llm_down_falls_back_to_excerpts(self):
        dead = Ollama("http://127.0.0.1:9", timeout=1)
        out = answer.ask(self.db, dead, "Tell me what's written in AI prop.pdf")
        self.assertEqual(out["mode"], "extractive_fallback"); self.assertTrue(out["sources"])

    def test_remote_host_blocked(self):
        with self.assertRaises(ValueError):
            Ollama("https://api.example.com")

    def test_status(self):
        s = self.llm.status(); self.assertTrue(s["chat_ready"] and s["embed_ready"])
        self.assertFalse(Ollama("http://127.0.0.1:9", timeout=1).status()["running"])

    def test_ambiguous_names(self):
        sub = self.root / "sub"; sub.mkdir(); make_pdf(sub / "AI prop.pdf", ["Second version of the proposal."])
        self.scan()
        out = answer.ask(self.db, self.llm, "what is in AI prop.pdf")
        self.assertEqual(len(out["candidates"]), 2)

    def test_semantic_embed_pending_with_fake_store(self):
        class Fake:
            def __init__(s): s.n = 0
            def upsert(s, ids, v, m): s.n += len(ids)
            def delete_ids(s, ids): pass
        ix = Indexer(self.db, embedder=self.llm, vectors=Fake())
        res = ix.embed_pending(); self.assertGreater(res["embedded"], 0); self.assertEqual(self.db.one("SELECT COUNT(*) n FROM files WHERE semantic=0 AND status='indexed'")["n"], 0)


class TestExpert(unittest.TestCase):
    RULES = [
        {"id": "r1", "name": "service ok", "source": "fixture", "if": [{"fact": "service_months", "op": ">=", "value": 6}],
         "then": {"fact": "service_met", "value": True}},
        {"id": "r2", "name": "wfh", "source": "fixture", "if": [{"fact": "service_met", "value": True},
         {"fact": "policy_allows_wfh", "value": True}, {"fact": "restriction", "op": "missing"}],
         "then": {"fact": "wfh_eligible", "value": True}},
    ]

    def test_forward(self):
        r = expert.forward_chain({"service_months": 12, "policy_allows_wfh": True}, self.RULES)
        self.assertEqual(r["inferred_facts"], {"service_met": True})
        self.assertEqual(r["unresolved_rules"][0]["rule"], "r2")  # 'missing' unknown, not assumed
        r = expert.forward_chain({"service_months": 12, "policy_allows_wfh": True, "restriction": "x"}, self.RULES)
        self.assertEqual(r["blocked_rules"][0]["rule"], "r2")
        self.assertTrue(r["trace"][0]["because"])

    def test_forward_missing_info(self):
        r = expert.forward_chain({"service_months": 3}, self.RULES)
        self.assertEqual(r["inferred_facts"], {}); self.assertIn("policy_allows_wfh", r["missing_information"])

    def test_backward(self):
        goal = {"fact": "service_met", "value": True}
        p = expert.backward_chain(goal, {"service_months": 8}, self.RULES)
        self.assertEqual(p["status"], "proved"); self.assertEqual(p["attempts"][0]["rule"], "r1")
        d = expert.backward_chain(goal, {"service_months": 2}, self.RULES)
        self.assertEqual(d["status"], "disproved")
        u = expert.backward_chain(goal, {}, self.RULES)
        self.assertEqual(u["status"], "unknown"); self.assertIn("service_months", u["missing"])
        p2 = expert.backward_chain({"fact": "wfh_eligible", "value": True},
                                   {"service_months": 8, "policy_allows_wfh": True}, self.RULES)
        self.assertEqual(p2["status"], "unknown")  # restriction not known

    def test_validation(self):
        with self.assertRaises(ValueError):
            expert.validate_rule({"id": "x", "if": [], "then": {"fact": "a", "value": 1}})


if __name__ == "__main__":
    unittest.main(verbosity=2)
