import logging
import threading
from logging.handlers import RotatingFileHandler

from app.kh import vectors as V
from app.kh.db import Database
from app.kh.indexer import Indexer, Watcher
from app.kh.llm import Ollama, is_embedding_model
from app.kh.paths import db_path, log_dir

DEFAULTS = {
    "ollama_host": "http://127.0.0.1:11434", 
    "chat_model": "qwen3:4b", 
    "embed_model": "bge-m3", 
    "repo_path": ""
}

FIXED = {"ollama_host", "embed_model"}  # host is always loopback; chat model is user-selectable

class State:
    def __init__(self):
        h = RotatingFileHandler(log_dir() / "app.log", maxBytes=1_000_000, backupCount=3)
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logging.getLogger("kh").addHandler(h)
        logging.getLogger("kh").setLevel(logging.INFO)
        
        self.db = Database(db_path())
        self.vectors, self.vector_error = V.try_open()
        self.scan_lock = threading.Lock()
        self.closing = False
        
        self.rebuild_llm()
        self.indexer = Indexer(self.db, self.embedder_if_ready(), self.vectors)
        self.watcher = Watcher(self.indexer)
        self.watcher.start(self.db.query("SELECT * FROM folders WHERE watching=1"))
        self.startup_rescan()

    def close(self):
        """Orderly shutdown: stop watcher, cancel scans, wait for the running scan, then close the DB."""
        self.closing = True
        self.watcher.stop()
        self.indexer.cancel()
        if self.scan_lock.acquire(timeout=15):
            self.scan_lock.release()
        self.db.close()

    def db_ok(self):
        try:
            return self.db.one("SELECT 1 AS ok")["ok"] == 1
        except Exception:
            return False

    def startup_rescan(self):
        """Incremental rescan of the user's registered folders so changes made while the app was closed are picked up."""
        def run():
            for f in self.db.query("SELECT id FROM folders ORDER BY id"):
                if self.closing:
                    return
                with self.scan_lock:
                    self.refresh_embedder()
                    self.indexer.scan_folder(f["id"])
        threading.Thread(target=run, daemon=True).start()

    def setting(self, k):
        if k in FIXED:  # fixed: stored overrides are ignored
            return DEFAULTS[k]
        return self.db.get_setting(k, DEFAULTS.get(k))

    def rebuild_llm(self):
        chat_model = self.setting("chat_model")
        embed_model = self.setting("embed_model")
        # Older settings could accidentally store bge-m3 as the chat model.
        # That causes Ollama HTTP 400 because embedding models do not implement /api/chat.
        if is_embedding_model(chat_model) or chat_model == embed_model:
            chat_model = DEFAULTS["chat_model"]
            self.db.set_setting("chat_model", chat_model)
        self.llm = Ollama(self.setting("ollama_host"), chat_model, embed_model)

    def embedder_if_ready(self):
        s = self.llm.status()
        return self.llm if s["embed_ready"] and self.vectors else None

    def refresh_embedder(self):
        self.indexer.embedder, self.indexer.vectors = self.embedder_if_ready(), self.vectors

    def restart_watcher(self):
        self.watcher.stop()
        self.watcher = Watcher(self.indexer)
        self.watcher.start(self.db.query("SELECT * FROM folders WHERE watching=1"))

    def scan_async(self, folder_id, force=False):
        # Publish queued work before starting the thread so the UI/API cannot observe a false idle gap.
        self.indexer._set(state="running", current=None, total=0, done=0, indexed=0, skipped=0, failed=0, errors=[])
        def run():
            with self.scan_lock:
                self.refresh_embedder()
                self.indexer.scan_folder(folder_id, force=force)
        threading.Thread(target=run, daemon=True).start()