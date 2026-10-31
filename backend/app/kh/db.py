import json
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS folders(
  id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, added_at REAL NOT NULL,
  last_scan REAL, watching INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY, folder_id INTEGER NOT NULL, path TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL, ext TEXT NOT NULL, size INTEGER, mtime REAL, sha256 TEXT,
  status TEXT NOT NULL, error TEXT, duplicate_of INTEGER, indexed_at REAL,
  chunk_count INTEGER DEFAULT 0, semantic INTEGER DEFAULT 0, tags TEXT DEFAULT '[]');
CREATE INDEX IF NOT EXISTS idx_files_sha ON files(sha256);
CREATE INDEX IF NOT EXISTS idx_files_folder ON files(folder_id);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL, idx INTEGER NOT NULL, text TEXT NOT NULL,
  page INTEGER, line_start INTEGER, line_end INTEGER, section TEXT);
CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file_id, idx);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, tokenize='unicode61');
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS facts(key TEXT PRIMARY KEY, value TEXT NOT NULL, source TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS rules(
  id TEXT PRIMARY KEY, name TEXT, body TEXT NOT NULL, source TEXT, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY, ts REAL, question TEXT, answer TEXT, agent TEXT, sources TEXT, file_ids TEXT);
CREATE TABLE IF NOT EXISTS bookmarks(file_id INTEGER PRIMARY KEY, ts REAL);
CREATE TABLE IF NOT EXISTS recent_files(file_id INTEGER PRIMARY KEY, ts REAL);
"""

DEFAULT_EXCLUDES = [
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".cache", "dist", "build",
    ".idea", ".vscode", "target", ".next", ".gradle", "site-packages", ".DS_Store",
]

class Database:
    def __init__(self, path: str):
        self.path = str(path)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def execute(self, sql, params=()):
        with self.lock:
            cur = self.conn.execute(sql, params)
            self.conn.commit()
            return cur

    def query(self, sql, params=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def get_setting(self, key, default=None):
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def set_setting(self, key, value):
        self.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (key, json.dumps(value)))

    def excludes(self):
        return self.get_setting("excludes", DEFAULT_EXCLUDES)

    def clear_all(self):
        """Wipes all indexed folders, files, and chunks safely."""
        with self.lock:
            self.conn.execute("DELETE FROM files")
            self.conn.execute("DELETE FROM folders")
            self.conn.execute("DELETE FROM chunks")
            # This is a regular contentful FTS5 table; delete rows directly.
            self.conn.execute("DELETE FROM chunks_fts")
            self.conn.execute("DELETE FROM bookmarks")
            self.conn.execute("DELETE FROM recent_files")
            self.conn.commit()

    def close(self):
        with self.lock:
            self.conn.close()

def now():
    return time.time()