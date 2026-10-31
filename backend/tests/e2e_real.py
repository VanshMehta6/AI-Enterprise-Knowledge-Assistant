"""REAL end-to-end check (no mocks): starts the actual FastAPI backend as a subprocess with a temp data dir,
drives it over HTTP, and talks to a REAL local Ollama. Run on a machine with `pip install -r backend/requirements-dev.txt`,
Ollama running and `ollama pull qwen3:4b` done:   python backend/tests/e2e_real.py [--model qwen3:4b] [--model2 qwen3:4b]
Prints PASS/FAIL/NOT VERIFIED per step. Manual-only steps (stop/restart Ollama, internet off) are listed as prompts."""
import argparse, json, os, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "e2e-token"
res = []

def rec(name, ok, note=""):
    res.append((name, "PASS" if ok else "FAIL", note)); print(f"{'PASS' if ok else 'FAIL'}  {name} {note}")

def call(port, method, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "X-KH-Token": TOKEN})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode())

def start(port, data):
    env = {**os.environ, "KH_TOKEN": TOKEN, "KH_DATA_DIR": str(data)}
    p = subprocess.Popen([sys.executable, "run_server.py", "--port", str(port)], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1); return p
        except Exception:
            time.sleep(0.5)
    p.kill(); raise SystemExit("FAIL backend did not start")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", default="qwen3:4b"); ap.add_argument("--model2", default="")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp()); docs = tmp / "docs"; docs.mkdir(); data = tmp / "data"
    try:
        from reportlab.pdfgen import canvas
        c = canvas.Canvas(str(docs / "policy.pdf")); c.drawString(72, 750, "Employees receive 24 days of paid annual leave each year.")
        c.drawString(72, 730, "Remote work is allowed two days per week with manager approval."); c.save()
    except ImportError:
        (docs / "policy.txt").write_text("Employees receive 24 days of paid annual leave each year.\nRemote work is allowed two days per week with manager approval.\n")
    port = 8799; p = start(port, data)
    try:
        o = call(port, "GET", "/api/ollama/status"); real = o["running"] and o["chat_ready"]
        rec("ollama running + selected model installed", real, f"({o['chat_model']}; installed={o['installed']})")
        call(port, "POST", "/api/folders", {"path": str(docs)})
        for _ in range(60):
            fl = call(port, "GET", "/api/files")
            if fl and all(f["status"] == "indexed" for f in fl): break
            time.sleep(1)
        rec("document imported and indexed", bool(fl) and fl[0]["status"] == "indexed")
        r = call(port, "POST", "/api/ask", {"question": "How many days of paid annual leave do employees get?"})
        rec("answer found in document", "24" in r["answer"], f"mode={r['mode']}")
        rec("answer cites the correct source", any(s["file"].startswith("policy") for s in r["sources"]))
        rec("mode is llm (real Ollama)" if real else "mode is fallback (Ollama unavailable)", r["mode"] == ("llm" if real else "extractive_fallback"))
        n = call(port, "POST", "/api/ask", {"question": "What is the CEO salary in 2031?"})
        rec("abstains when evidence is insufficient", n["mode"] == "no_evidence")
        s = call(port, "POST", "/api/search", {"query": "remote work"})
        rec("search finds document", bool(s) and s[0]["file"]["name"].startswith("policy"))
        if a.model2:
            try: m = call(port, "PUT", "/api/ollama/model", {"model": a.model2}); rec("model switch", m["chat_model"] == a.model2)
            except Exception as e: rec("model switch", False, str(e))
            call(port, "PUT", "/api/ollama/model", {"model": a.model})
        try: call(port, "PUT", "/api/ollama/model", {"model": "not-installed:1b"}); rec("rejects uninstalled model", False)
        except urllib.error.HTTPError as e: rec("rejects uninstalled model", e.code == 400)
        call(port, "PUT", "/api/expert/rules", {"id": "r1", "if": [{"fact": "years", "op": ">=", "value": 5}], "then": {"fact": "senior", "value": True}})
        call(port, "PUT", "/api/expert/facts", {"key": "years", "value": 6})
        rec("forward chaining", call(port, "POST", "/api/expert/forward")["inferred_facts"] == {"senior": True})
        rec("backward chaining", call(port, "POST", "/api/expert/backward", {"fact": "senior", "value": True})["status"] == "proved")
        call(port, "PUT", "/api/settings", {"answer_mode": "extractive"})
        e = call(port, "POST", "/api/ask", {"question": "How many days of paid annual leave do employees get?"})
        rec("extractive mode works without model", e["mode"] == "extractive" and "24" in e["answer"])
        call(port, "PUT", "/api/settings", {"answer_mode": "llm"})
        p.terminate(); p.wait(15); p = start(port, data)
        rec("index + rules + settings persist after restart", bool(call(port, "GET", "/api/files")) and call(port, "GET", "/api/settings")["answer_mode"] == "llm"
            and any(x["id"] == "r1" for x in call(port, "GET", "/api/expert")["rules"]))
    finally:
        p.terminate(); shutil.rmtree(tmp, ignore_errors=True)
    print("\nMANUAL / NOT VERIFIED by this script: stop-Ollama fallback in the UI, restart recovery, internet-disabled run, installer, Electron UI.")
    sys.exit(1 if any(r[1] == "FAIL" for r in res) else 0)

if __name__ == "__main__":
    main()
