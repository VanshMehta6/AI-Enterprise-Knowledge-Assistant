import hashlib
import logging
import os
import queue
import threading
import time
from pathlib import Path

from .chunk import chunk_segments
from .db import Database, now
from .extract import SUPPORTED, ExtractionError, extract, is_supported_file

log = logging.getLogger("kh.indexer")
MAX_BYTES = 100 * 1024 * 1024

TEMP_SUFFIXES = ("~", ".tmp", ".swp", ".swo", ".swx", ".part", ".crdownload")

def is_temp_name(name: str) -> bool:
    n = name.lower()
    return n.startswith(("~$", ".#", ".~lock.")) or (n.startswith("#") and n.endswith("#")) or n.endswith(TEMP_SUFFIXES)

def sha256_file(path, block=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(block)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

class Indexer:
    def __init__(self, db: Database, embedder=None, vectors=None):
        self.db, self.embedder, self.vectors = db, embedder, vectors
        self._pause = threading.Event()
        self._cancel = threading.Event()
        self.progress = {"state": "idle", "current": None, "total": 0, "done": 0, "indexed": 0,
                         "skipped": 0, "failed": 0, "errors": []}
        self._plock = threading.Lock()

    # ---- control
    def pause(self):
        self._pause.set()
        if self.status()["state"] == "running":
            self._set(state="paused")

    def resume(self):
        self._pause.clear()
        if self.status()["state"] == "paused":
            self._set(state="running")

    def cancel(self):
        self._cancel.set()
        # Force the UI to update immediately
        if self.status()["state"] in ("running", "paused", "embedding"):
            self._set(state="cancelled", current=None)

    def _set(self, **kw):
        with self._plock:
            self.progress.update(kw)

    def _bump(self, key, err=None):
        with self._plock:
            self.progress[key] += 1
            self.progress["done"] += 1
            if err:
                self.progress["errors"] = (self.progress["errors"] + [err])[-50:]

    def status(self):
        with self._plock:
            return dict(self.progress)

    # ---- discovery
    def walk(self, root):
        excludes = {e.lower() for e in self.db.excludes()}
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [d for d in dirs if d.lower() not in excludes and not os.path.islink(os.path.join(dirpath, d))]
            for f in files:
                p = os.path.join(dirpath, f)
                if f.lower() in excludes or os.path.islink(p) or is_temp_name(f):
                    continue
                if is_supported_file(p) or f.lower().endswith(".env.example"):
                    yield p

    def scan_folder(self, folder_id, force=False):
        folder = self.db.one("SELECT * FROM folders WHERE id=?", (folder_id,))
        if not folder:
            return
        self._cancel.clear()
        root = folder["path"]
        self._set(state="running", current=None, done=0, indexed=0, skipped=0, failed=0, errors=[])
        if not os.path.isdir(root):
            self._set(state="error", errors=[f"Folder not found or not accessible: {root}"])
            return
        try:
            self._scan(folder_id, folder, root, force)
        finally:
            self._pause.clear()
            if self.status()["state"] in ("running", "paused"):
                self._set(state="idle", current=None)

    def _scan(self, folder_id, folder, root, force):
        found = list(self.walk(root))
        found_set = set(found)
        self._set(total=len(found))
        for p in found:
            if self._cancel.is_set():
                break
            if self._pause.is_set():
                self._set(state="paused")
                while self._pause.is_set() and not self._cancel.is_set():
                    time.sleep(0.1)
                self._set(state="running")
            try:
                self.index_file(folder_id, p, force=force)
            except Exception as e:
                log.exception(
                    "index_file crashed for %s",
                    os.path.basename(p)
                )
                self._mark_crashed(folder_id, p, e)
        if not self._cancel.is_set():
            for row in self.db.query("SELECT id,path FROM files WHERE folder_id=?", (folder_id,)):
                if row["path"] not in found_set:
                    self.remove_file(row["id"])
            self._promote_orphan_duplicates(folder_id)
        self.db.execute("UPDATE folders SET last_scan=? WHERE id=?", (now(), folder_id))
        self._set(state="cancelled" if self._cancel.is_set() else "idle", current=None)

    def _mark_crashed(self, folder_id, path, exc):
        name, ext = os.path.basename(path), Path(path).suffix.lower()
        msg = f"Unexpected error while indexing: {type(exc).__name__}"
        try:
            st = os.stat(path)
            row = self.db.one("SELECT * FROM files WHERE path=?", (path,))
            self._record(folder_id, path, name, ext, st, None, "failed", msg, row)
        except Exception:
            self._bump("failed", f"{name}: {msg}")

    def _promote_orphan_duplicates(self, folder_id):
        rows = self.db.query(
            "SELECT path FROM files f WHERE folder_id=? AND status='duplicate' AND NOT EXISTS "
            "(SELECT 1 FROM files t WHERE t.id=f.duplicate_of AND t.status='indexed')", (folder_id,))
        for r in rows:
            if os.path.exists(r["path"]):
                try:
                    self.index_file(folder_id, r["path"], force=True)
                except Exception as e:
                    log.warning("promote duplicate failed: %s", type(e).__name__)

    # ---- single file
    def index_file(self, folder_id, path, force=False):
        self._set(current=path)
        name, ext = os.path.basename(path), Path(path).suffix.lower()
        if name.lower().endswith(".env.example"):
            ext = ".env.example"
        try:
            st = os.stat(path)
        except OSError as e:
            self._bump("failed", f"{name}: cannot stat ({e.strerror})")
            return "failed"
        row = self.db.one("SELECT * FROM files WHERE path=?", (path,))
        if row and not force and row["size"] == st.st_size and abs((row["mtime"] or 0) - st.st_mtime) < 1e-6 \
                and row["status"] in ("indexed", "duplicate", "skipped"):
            self._bump("skipped")
            return "unchanged"
        try:
            sha = sha256_file(path)
        except OSError as e:
            return self._record(folder_id, path, name, ext, st, None, "failed", f"Cannot read file: {e.strerror}", row)
        if row and not force and row["sha256"] == sha and row["status"] == "indexed":
            self.db.execute("UPDATE files SET mtime=?, size=? WHERE id=?", (st.st_mtime, st.st_size, row["id"]))
            self._bump("skipped")
            return "unchanged"
        if st.st_size > MAX_BYTES:
            return self._record(folder_id, path, name, ext, st, sha, "skipped", "File larger than 100 MB.", row)
        twin = self.db.one("SELECT * FROM files WHERE sha256=? AND path<>? AND status='indexed'", (sha, path))
        if twin and not os.path.exists(twin["path"]) and not row:
            self.db.execute("UPDATE files SET path=?, name=?, ext=?, mtime=?, size=?, folder_id=? WHERE id=?",
                            (path, name, ext, st.st_mtime, st.st_size, folder_id, twin["id"]))
            self._bump("indexed")
            return "renamed"
        if twin and os.path.exists(twin["path"]):
            fid = self._record(folder_id, path, name, ext, st, sha, "duplicate",
                               f"Same content as {twin['path']}", row, duplicate_of=twin["id"])
            return fid
        try:
            segs = extract(path)
            chunks = chunk_segments(segs)
            if not chunks:
                raise ExtractionError("No text after cleaning.")
        except ExtractionError as e:
            status = "skipped" if ("empty" in str(e).lower() or "Unsupported" in str(e)) else "failed"
            return self._record(folder_id, path, name, ext, st, sha, status, str(e), row)
        if row:
            self._purge_chunks(row["id"])
        file_id = self._record(folder_id, path, name, ext, st, sha, "indexed", None, row, chunk_count=len(chunks),
                               ret_id=True)
        self._insert_chunks(file_id, chunks)
        self._embed_file(file_id)
        self._bump("indexed")
        return "indexed"

    def _insert_chunks(self, file_id, chunks):
        """Insert chunk rows + FTS rows atomically; repair stale FTS rowids once if needed.

        Older interrupted indexing runs can leave orphan rowids in the standalone FTS5
        table. A later insert then raises sqlite3.IntegrityError even though chunks
        table is healthy. Rebuild FTS from authoritative chunks table and retry once.
        """
        import sqlite3

        def insert_batch():
            for i, c in enumerate(chunks):
                cur = self.db.conn.execute(
                    "INSERT INTO chunks(file_id,idx,text,page,line_start,line_end,section) VALUES(?,?,?,?,?,?,?)",
                    (file_id, i, c.text, c.page, c.line_start, c.line_end, c.section))
                self.db.conn.execute(
                    "INSERT INTO chunks_fts(rowid,text) VALUES(?,?)", (cur.lastrowid, c.text))

        with self.db.lock:
            try:
                insert_batch()
                self.db.conn.commit()
                return
            except sqlite3.IntegrityError:
                self.db.conn.rollback()
                # FTS is a derived index; chunks is source of truth.
                self.db.conn.execute("DELETE FROM chunks_fts")
                self.db.conn.execute(
                    "INSERT INTO chunks_fts(rowid,text) SELECT id,text FROM chunks ORDER BY id")
                self.db.conn.commit()
                try:
                    insert_batch()
                    self.db.conn.commit()
                except Exception:
                    self.db.conn.rollback()
                    raise

    def _record(self, folder_id, path, name, ext, st, sha, status, error, row, duplicate_of=None,
                chunk_count=0, ret_id=False):
        if row:
            self._purge_chunks(row["id"]) if status != "indexed" else None
            self.db.execute(
                "UPDATE files SET folder_id=?,name=?,ext=?,size=?,mtime=?,sha256=?,status=?,error=?,duplicate_of=?,"
                "indexed_at=?,chunk_count=?,semantic=0 WHERE id=?",
                (folder_id, name, ext, st.st_size, st.st_mtime, sha, status, error, duplicate_of, now(),
                 chunk_count, row["id"]))
            fid = row["id"]
        else:
            cur = self.db.execute(
                "INSERT INTO files(folder_id,path,name,ext,size,mtime,sha256,status,error,duplicate_of,indexed_at,chunk_count)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (folder_id, path, name, ext, st.st_size, st.st_mtime, sha, status, error, duplicate_of, now(),
                 chunk_count))
            fid = cur.lastrowid
        if status == "failed":
            self._bump("failed", f"{name}: {error}")
        elif status in ("skipped", "duplicate"):
            self._bump("skipped", None)
        return fid if ret_id else status

    def _purge_chunks(self, file_id):
        ids = [r["id"] for r in self.db.query("SELECT id FROM chunks WHERE file_id=?", (file_id,))]
        with self.db.lock:
            for i in ids:
                self.db.conn.execute("DELETE FROM chunks_fts WHERE rowid=?", (i,))
            self.db.conn.execute("DELETE FROM chunks WHERE file_id=?", (file_id,))
            self.db.conn.commit()
        if self.vectors and ids:
            try:
                self.vectors.delete_ids(ids)
            except Exception as e:
                log.warning("vector delete failed: %s", e)

    def remove_file(self, file_id):
        self._purge_chunks(file_id)
        self.db.execute("DELETE FROM files WHERE id=?", (file_id,))
        self.db.execute("DELETE FROM bookmarks WHERE file_id=?", (file_id,))
        self.db.execute("DELETE FROM recent_files WHERE file_id=?", (file_id,))

    def remove_folder_index(self, folder_id):
        for r in self.db.query("SELECT id FROM files WHERE folder_id=?", (folder_id,)):
            self.remove_file(r["id"])
        self.db.execute("DELETE FROM folders WHERE id=?", (folder_id,))

    def clear_all_data(self):
        self._cancel.set()
        
        # 1. Wipe ChromaDB
        ids = [r["id"] for r in self.db.query("SELECT id FROM chunks")]
        if self.vectors and ids:
            try:
                self.vectors.delete_ids(ids)
            except Exception as e:
                log.warning("vector clear failed: %s", e)
                
        # 2. Wipe SQLite
        self.db.clear_all()
        
        # 3. Force UI to reset
        self._set(state="idle", current=None, total=0, done=0, indexed=0, skipped=0, failed=0, errors=[])

    # ---- embeddings (optional)
    def _embed_file(self, file_id):
        if not (self.embedder and self.vectors):
            return False
        rows = self.db.query("SELECT id,text,page FROM chunks WHERE file_id=? ORDER BY idx", (file_id,))
        try:
            for i in range(0, len(rows), 16):
                batch = rows[i:i + 16]
                vecs = self.embedder.embed([r["text"] for r in batch])
                self.vectors.upsert([r["id"] for r in batch], vecs, [{"file_id": file_id} for _ in batch])
            self.db.execute("UPDATE files SET semantic=1 WHERE id=?", (file_id,))
            return True
        except Exception as e:
            log.warning("embedding failed for file %s: %s", file_id, type(e).__name__)
            return False

    def embed_pending(self):
        todo = self.db.query("SELECT id FROM files WHERE status='indexed' AND semantic=0")
        self._cancel.clear()
        self._set(state="embedding", total=len(todo), done=0, indexed=0, failed=0, skipped=0, errors=[], current=None)
        ok = bad = 0
        try:
            for r in todo:
                if self._cancel.is_set():
                    break
                if self._embed_file(r["id"]):
                    ok += 1
                else:
                    bad += 1
                self._set(done=ok + bad, indexed=ok, failed=bad)
        finally:
            self._set(state="idle")
        return {"embedded": ok, "failed": bad}

class Watcher:
    def __init__(self, indexer: Indexer, debounce=1.0):
        self.indexer, self.debounce = indexer, debounce
        self.observer = None
        self.q = queue.Queue()
        self.pending = {}
        self._stop = threading.Event()
        self.available = False

    def start(self, folders):
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
        except Exception as e:
            import logging
            logging.getLogger("kh").warning("watchdog unavailable (%s): live folder monitoring disabled; "
                                            "folders are still rescanned at startup and on demand. "
                                            "Fix: pip install -r backend/requirements.txt", e)
            return False
        outer = self

        class H(FileSystemEventHandler):
            def __init__(self, folder_id):
                self.folder_id = folder_id

            def on_any_event(self, ev):
                if ev.is_directory and ev.event_type != "moved":
                    return
                for p in {getattr(ev, "src_path", None), getattr(ev, "dest_path", None)}:
                    if p:
                        outer.q.put((self.folder_id, str(p)))

        self.observer = Observer()
        for f in folders:
            if os.path.isdir(f["path"]):
                self.observer.schedule(H(f["id"]), f["path"], recursive=True)
        self.observer.start()
        threading.Thread(target=self._worker, daemon=True).start()
        self.available = True
        return True

    def _worker(self):
        while not self._stop.is_set():
            try:
                fid, p = self.q.get(timeout=0.3)
                self.pending[(fid, p)] = time.time()
            except queue.Empty:
                pass
            ready = [k for k, t in self.pending.items() if time.time() - t >= self.debounce]
            for fid, p in ready:
                self.pending.pop((fid, p), None)
                try:
                    self._apply(fid, p)
                except Exception as e:
                    log.warning("watcher apply failed for %s: %s", Path(p).name, e)

    def _apply(self, fid, p):
        db = self.indexer.db
        if not db.one("SELECT 1 FROM folders WHERE id=?", (fid,)):
            return
        if is_temp_name(os.path.basename(p)):
            return
        if os.path.isfile(p):
            ext = Path(p).suffix.lower()
            excl = {e.lower() for e in db.excludes()}
            if ext in SUPPORTED and not any(part.lower() in excl for part in Path(p).parts):
                self.indexer.index_file(fid, p)
        else:
            row = db.one("SELECT id FROM files WHERE path=?", (p,))
            if row:
                self.indexer.remove_file(row["id"])

    def stop(self):
        self._stop.set()
        if self.observer:
            self.observer.stop()