"""INTEGRATION test through the real FastAPI app (needs requirements-dev incl. httpx). NOT yet run by the author:
the authoring sandbox had no fastapi/chromadb/ollama. Run:  npm run test:integration
Real-Ollama asserts run only if Ollama + models are present; otherwise they are skipped, not faked."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ["KH_DATA_DIR"] = os.path.join(TMP, "data")
os.environ["KH_TOKEN"] = "test-token"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

H = {"X-KH-Token": "test-token"}


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = Path(TMP) / "docs"; cls.docs.mkdir()
        (cls.docs / "AI prop.txt").write_text("The AI proposal pilots a local assistant for HR in Q3.")
        (cls.docs / "menu.txt").write_text("Cafeteria menu: pizza on Friday.")
        (cls.docs / "empty.txt").write_text("")
        cls.cm = TestClient(app); cls.c = cls.cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.cm.__exit__(None, None, None); shutil.rmtree(TMP, ignore_errors=True)

    def wait_idle(self):
        for _ in range(120):
            s = self.c.get("/api/index/status", headers=H).json()
            if s["state"] in ("idle", "error", "cancelled") and s.get("total", 0) >= 0 and s["done"] >= s["total"]:
                return s
            time.sleep(0.5)
        self.fail("indexing did not finish")

    def test_01_token_required(self):
        self.assertEqual(self.c.get("/api/folders").status_code, 401)
        self.assertEqual(self.c.get("/api/ping").status_code, 200)

    def test_02_bad_folder(self):
        r = self.c.post("/api/folders", json={"path": str(self.docs / "nope")}, headers=H)
        self.assertEqual(r.status_code, 400)

    def test_03_index_search_ask_rescan(self):
        r = self.c.post("/api/folders", json={"path": str(self.docs)}, headers=H); self.assertEqual(r.status_code, 200)
        self.wait_idle()
        files = {f["name"]: f for f in self.c.get("/api/files", headers=H).json()}
        self.assertEqual(files["AI prop.txt"]["status"], "indexed"); self.assertEqual(files["empty.txt"]["status"], "skipped")
        s = self.c.post("/api/search", json={"query": "AI prop.txt"}, headers=H).json()
        self.assertEqual(s[0]["file"]["name"], "AI prop.txt")
        a = self.c.post("/api/ask", json={"question": "Tell me what's written in AI prop.txt"}, headers=H).json()
        self.assertTrue(a["sources"]); self.assertEqual({x["file"] for x in a["sources"]}, {"AI prop.txt"})
        self.assertIn(a["mode"], ("llm", "extractive_fallback"))
        n = self.c.post("/api/ask", json={"question": "What is the CEO salary in 2031?"}, headers=H).json()
        self.assertEqual(n["mode"], "no_evidence")
        (self.docs / "new.txt").write_text("brand new quokka document")
        fid = self.c.get("/api/folders", headers=H).json()[0]["id"]
        self.c.post(f"/api/folders/{fid}/rescan", headers=H); time.sleep(1); self.wait_idle()
        self.assertTrue(self.c.post("/api/search", json={"query": "quokka"}, headers=H).json())
        h = self.c.get("/api/health", headers=H).json()
        self.assertNotIn("graph", h); self.assertNotIn("chat_model", str(h))
        self.assertTrue((self.docs / "menu.txt").exists())

    def test_04_expert_endpoints(self):
        rule = {"id": "r1", "if": [{"fact": "m", "op": ">=", "value": 6}], "then": {"fact": "ok", "value": True}}
        self.assertEqual(self.c.put("/api/expert/rules", json=rule, headers=H).status_code, 200)
        self.c.put("/api/expert/facts", json={"key": "m", "value": 8}, headers=H)
        self.assertEqual(self.c.post("/api/expert/forward", headers=H).json()["inferred_facts"], {"ok": True})
        self.assertEqual(self.c.post("/api/expert/backward", json={"fact": "ok", "value": True}, headers=H).json()["status"], "proved")
        self.assertEqual(self.c.put("/api/expert/rules", json={"id": "bad"}, headers=H).status_code, 400)


    def test_06_meeting_requires_local_whisper_model(self):
        os.environ.pop("KH_WHISPER_MODEL_PATH", None)
        r = self.c.post("/api/meetings/transcribe", headers=H,
                        files={"file": ("meeting.mp4", b"not-a-real-video", "video/mp4")},
                        data={"language": "auto"})
        self.assertEqual(r.status_code, 409)
        self.assertIn("KH_WHISPER_MODEL_PATH", r.json()["detail"])

    def test_05_settings_ollama_endpoints(self):
        r = self.c.put("/api/settings", json={"ollama_host": "https://api.example.com"}, headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("ollama_host", r.json())
        st = self.c.get("/api/ollama/status", headers=H).json()
        self.assertTrue(st["host"].startswith("http://127.0.0.1"))
        self.assertEqual(self.c.put("/api/ollama/model", json={"model": "nope:1b"}, headers=H).status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
