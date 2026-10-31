"""Local backup / restore / wipe of the app database (stdlib only). Original user files are never read-modified or deleted.
Scope: SQLite state (folders, files, extracted text chunks, FTS index, facts, rules, history, settings).
Not included: the optional ChromaDB vector store (rebuild via reindex)."""
import json
import os
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

DB_MEMBER, MANIFEST = "knowledge_hub.sqlite3", "manifest.json"
MAX_BACKUP_BYTES = 2 * 1024**3
TABLES = ["chunks", "files", "folders", "facts", "rules", "history", "bookmarks", "recent_files", "settings"]


class BackupError(Exception):
    pass


def create_backup(db, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    dest = out_dir / f"kh-backup-{ts}.zip"
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / DB_MEMBER
        dst = sqlite3.connect(snap)
        try:
            with db.lock:
                db.conn.backup(dst)  # consistent online snapshot
        finally:
            dst.close()
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, DB_MEMBER)
            z.writestr(MANIFEST, json.dumps({"app": "ai-knowledge-hub", "format": 1, "created": ts}))
    return {"path": str(dest), "bytes": dest.stat().st_size}


def restore_backup(db, zip_path):
    zp = Path(zip_path)
    if zp.suffix.lower() != ".zip" or not zp.is_file():
        raise BackupError("Choose an existing backup .zip file.")
    try:
        z = zipfile.ZipFile(zp)
    except zipfile.BadZipFile as e:
        raise BackupError("Not a valid backup file (corrupt zip).") from e
    with z:
        names = set(z.namelist())
        if DB_MEMBER not in names or MANIFEST not in names:
            raise BackupError("Not an AI Knowledge Hub backup (missing database or manifest).")
        info = z.getinfo(DB_MEMBER)
        if info.file_size > MAX_BACKUP_BYTES:
            raise BackupError("Backup database is unreasonably large; refusing to restore.")
        try:
            if json.loads(z.read(MANIFEST)).get("app") != "ai-knowledge-hub":
                raise BackupError("Backup manifest does not belong to this application.")
        except (ValueError, TypeError) as e:
            raise BackupError("Backup manifest is unreadable.") from e
        with tempfile.TemporaryDirectory() as td:
            snap = Path(td) / DB_MEMBER
            with z.open(DB_MEMBER) as src, open(snap, "wb") as out:  # fixed member name: no path traversal
                while chunk := src.read(1 << 20):
                    out.write(chunk)
            try:
                c = sqlite3.connect(snap)
                try:
                    ok = c.execute("PRAGMA integrity_check").fetchone()[0]
                    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if ok != "ok" or not {"files", "chunks", "rules"} <= have:
                        raise BackupError("Backup database failed integrity check; current data left untouched.")
                    with db.lock:
                        c.backup(db.conn)  # replace live DB contents atomically
                finally:
                    c.close()
            except sqlite3.DatabaseError as e:
                raise BackupError("Backup database is corrupt; current data left untouched.") from e
    n = db.one("SELECT COUNT(*) n FROM files")["n"]
    return {"restored": True, "files": n, "note": "Vector index (if any) is not part of a backup; run Reindex."}


def wipe_local_data(db):
    """Delete ALL app data (not user documents). Caller must have obtained explicit confirmation."""
    with db.lock:
        for t in TABLES:
            db.conn.execute(f"DELETE FROM {t}")
        # chunks_fts is a regular contentful FTS5 table, not contentless.
        db.conn.execute("DELETE FROM chunks_fts")
        db.conn.commit()
