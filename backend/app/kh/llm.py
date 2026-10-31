"""Local-only Ollama client. Refuses any non-loopback host so content never leaves the machine."""
import json
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

LOOPBACK = {"127.0.0.1", "localhost", "::1"}

def is_embedding_model(name: str) -> bool:
    n = (name or "").lower().split(":")[0]
    return any(tag in n for tag in ("embed", "bge", "e5-", "nomic-embed", "snowflake-arctic-embed"))


class LLMUnavailable(Exception):
    pass


class ModelNotFound(LLMUnavailable):
    pass


class Ollama:
    def __init__(self, host="http://127.0.0.1:11434", chat_model="qwen3:4b", embed_model="bge-m3", timeout=90):
        if (urlparse(host).hostname or "") not in LOOPBACK:
            raise ValueError("Ollama host must be loopback (127.0.0.1/localhost); remote hosts are blocked.")
        self.host, self.chat_model, self.embed_model, self.timeout = host.rstrip("/"), chat_model, embed_model, timeout
        self._st, self._st_t, self._st_lock = None, 0.0, threading.Lock()

    def _call(self, path, payload=None, timeout=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.host + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            detail = ""
            try: detail = e.read().decode("utf-8", errors="replace")[:600]
            except Exception: pass
            if e.code == 404:
                raise ModelNotFound(f"Model not found in Ollama (HTTP 404) for {path}: {detail}") from e
            raise LLMUnavailable(f"Ollama returned HTTP {e.code} for {path}: {detail}") from e
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            raise LLMUnavailable(f"Ollama not reachable at {self.host}: {e}") from e
        except json.JSONDecodeError as e:
            raise LLMUnavailable(f"Bad response from Ollama: {e}") from e

    def models(self):
        data = self._call("/api/tags", timeout=3)
        return [m["name"] for m in data.get("models", [])]

    @staticmethod
    def _has(models, wanted):
        return any(m == wanted or m.split(":")[0] == wanted.split(":")[0] and ":" not in wanted for m in models)

    def status(self, max_age=4.0):
        """Live status, cached for a few seconds so every ask/search/health call doesn't block on /api/tags."""
        with self._st_lock:
            if self._st is not None and time.time() - self._st_t < max_age:
                return dict(self._st)
        st = self._status_now()
        with self._st_lock:
            self._st, self._st_t = st, time.time()
        return dict(st)

    def _status_now(self):
        try:
            models = self.models()
        except LLMUnavailable as e:
            return {"running": False, "chat_model": self.chat_model, "embed_model": self.embed_model,
                    "chat_ready": False, "embed_ready": False, "error": str(e), "installed": []}
        return {"running": True, "installed": models, "chat_model": self.chat_model, "embed_model": self.embed_model,
                "chat_ready": self._has(models, self.chat_model), "embed_ready": self._has(models, self.embed_model),
                "error": None}

    def chat(self, system, user, temperature=0.0, max_tokens=500):
        out = self._call("/api/chat", {
            "model": self.chat_model, "stream": False, "keep_alive": "30m",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": 4096}})
        text = re.sub(r"<think>.*?</think>", "", (out.get("message") or {}).get("content", ""), flags=re.S).strip()
        if not text:
            raise LLMUnavailable("Model returned an empty response (is the model pulled?).")
        return text

    def embed(self, texts):
        if not texts:
            return []
        out = self._call("/api/embed", {"model": self.embed_model, "input": texts, "keep_alive": "30m"})
        vecs = out.get("embeddings")
        if not vecs or len(vecs) != len(texts):
            raise LLMUnavailable("Embedding model returned no vectors (is it installed?).")
        return vecs
