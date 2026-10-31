import json
import logging
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Form
from pydantic import BaseModel

from app.kh import answer, expert, search
from app.kh.llm import is_embedding_model
from app.kh import backup
from app.kh.db import DEFAULT_EXCLUDES, now
from app.kh.paths import backups_dir, data_dir, db_path, log_dir, reports_dir
from app.kh.extract import VIDEO_EXT, AUDIO_EXT

api = APIRouter(prefix="/api")

def S(request: Request):
    return request.app.state.kh

class FolderIn(BaseModel):
    path: str

class AskIn(BaseModel):
    question: str
    file_ids: list[int] | None = None
    agent: str | None = None

class SearchIn(BaseModel):
    query: str
    exts: list[str] | None = None
    folder_id: int | None = None
    modified_after: float | None = None
    modified_before: float | None = None
    sort: str = "relevance"

@api.get("/health")
def health(request: Request):
    s = S(request)
    llm = s.llm.status()
    return {"backend": "ok", "database": "ok" if s.db_ok() else "error",
            "ai": {"running": llm["running"], "chat_ready": llm["chat_ready"], "embed_ready": llm["embed_ready"]},
            "vector_store": {"available": s.vectors is not None},
            "watcher": s.watcher.available}

@api.get("/folders")
def list_folders(request: Request):
    return S(request).db.query(
        "SELECT f.*,"
        "(SELECT COUNT(*) FROM files x WHERE x.folder_id=f.id AND x.status='indexed') AS indexed,"
        "(SELECT COUNT(*) FROM files x WHERE x.folder_id=f.id AND x.status='failed') AS failed,"
        "(SELECT COUNT(*) FROM files x WHERE x.folder_id=f.id AND x.status IN ('skipped','duplicate')) AS skipped "
        "FROM folders f ORDER BY id")

@api.post("/folders")
def add_folder(body: FolderIn, request: Request):
    s, p = S(request), os.path.abspath(body.path)
    if not os.path.isdir(p):
        raise HTTPException(400, f"Folder not found or not accessible: {p}")
    if s.db.one("SELECT id FROM folders WHERE path=?", (p,)):
        raise HTTPException(409, "Folder already added.")
    fid = s.db.execute("INSERT INTO folders(path,added_at) VALUES(?,?)", (p, now())).lastrowid
    s.restart_watcher()
    s.scan_async(fid)
    return {"id": fid, "path": p}

@api.delete("/folders/{fid}")
def remove_folder(fid: int, request: Request):
    """Removes index data only; original files are never touched."""
    s = S(request)
    with s.scan_lock:
        s.indexer.remove_folder_index(fid)
    s.restart_watcher()
    return {"ok": True}

@api.post("/folders/{fid}/rescan")
def rescan(fid: int, request: Request, force: bool = False):
    S(request).scan_async(fid, force)
    return {"started": True}

@api.post("/index/pause")
def pause(request: Request):
    S(request).indexer.pause(); return S(request).indexer.status()

@api.post("/index/resume")
def resume(request: Request):
    S(request).indexer.resume(); return S(request).indexer.status()

@api.post("/index/cancel")
def cancel(request: Request):
    S(request).indexer.cancel(); return {"ok": True}

@api.post("/index/clear-all")
def clear_all(request: Request):
    s = S(request)
    with s.scan_lock:
        s.indexer.clear_all_data()
    s.restart_watcher()
    return {"ok": True}

@api.get("/index/status")
def index_status(request: Request):
    return S(request).indexer.status()

@api.post("/index/embed-pending")
def embed_pending(request: Request):
    s = S(request); s.refresh_embedder()
    if not s.indexer.embedder:
        raise HTTPException(409, "Embedding model or ChromaDB unavailable. See Settings.")
    if s.indexer.status()["state"] in ("running", "embedding"):
        raise HTTPException(409, "Indexing is already in progress.")

    s.indexer._set(state="embedding", total=0, done=0, indexed=0, failed=0)

    def run():
        with s.scan_lock:
            s.indexer.embed_pending()
    import threading
    threading.Thread(target=run, daemon=True).start()
    return {"started": True}

@api.get("/files")
def files(request: Request, q: str = "", status: str = "", ext: str = "", folder_id: int = 0, sort: str = "name"):
    where, params = [], []
    if q: where.append("LOWER(name) LIKE ?"); params.append(f"%{q.lower()}%")
    if status: where.append("status=?"); params.append(status)
    if ext: where.append("ext=?"); params.append(ext)
    if folder_id: where.append("folder_id=?"); params.append(folder_id)
    order = {"name": "LOWER(name)", "date": "mtime DESC", "size": "size DESC"}.get(sort, "LOWER(name)")
    sql = "SELECT * FROM files" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {order} LIMIT 500"
    return S(request).db.query(sql, params)

@api.get("/files/{fid}/preview")
def file_preview(fid: int, request: Request, q: str | None = None):
    s = S(request)
    p = search.preview(s.db, fid, q)
    if not p:
        raise HTTPException(404, "File not in index.")
    s.db.execute("INSERT OR REPLACE INTO recent_files(file_id,ts) VALUES(?,?)", (fid, now()))
    return p

@api.post("/files/{fid}/bookmark")
def bookmark(fid: int, request: Request):
    s = S(request)
    if s.db.one("SELECT 1 FROM bookmarks WHERE file_id=?", (fid,)):
        s.db.execute("DELETE FROM bookmarks WHERE file_id=?", (fid,)); return {"bookmarked": False}
    s.db.execute("INSERT INTO bookmarks(file_id,ts) VALUES(?,?)", (fid, now())); return {"bookmarked": True}

@api.get("/recent")
def recent(request: Request):
    s = S(request)
    return {"files": s.db.query("SELECT f.* FROM recent_files r JOIN files f ON f.id=r.file_id ORDER BY r.ts DESC LIMIT 10"),
            "bookmarks": s.db.query("SELECT f.* FROM bookmarks b JOIN files f ON f.id=b.file_id ORDER BY b.ts DESC"),
            "questions": s.db.query("SELECT id,question,ts FROM history ORDER BY id DESC LIMIT 10")}

@api.post("/search")
def do_search(body: SearchIn, request: Request):
    s = S(request); s.refresh_embedder()
    flt = {k: v for k, v in body.model_dump().items() if k in ("exts", "folder_id", "modified_after", "modified_before") and v}
    res = search.search_files(s.db, body.query, flt, s.vectors, s.indexer.embedder, body.sort)
    return [{"file": r["file"], "score": round(r["score"], 1), "why": r["why"], "snippets": r["snippets"]} for r in res]

@api.post("/ask")
def ask(body: AskIn, request: Request):
    if not body.question.strip():
        raise HTTPException(400, "Type a question first.")
    try:
        return _ask(body, request)
    except HTTPException:
        raise
    except Exception:
        logging.getLogger("kh.api").exception("ask failed")
        raise HTTPException(500, "Something went wrong while answering. Please try again.")

def _ask(body: AskIn, request: Request):
    s = S(request); s.refresh_embedder()
    hist = [{"question": h["question"], "answer": h["answer"], "file_ids": json.loads(h["file_ids"] or "[]")}
            for h in reversed(s.db.query("SELECT * FROM history ORDER BY id DESC LIMIT 3"))]
    out = answer.ask(s.db, s.llm, body.question, hist, s.vectors, s.indexer.embedder, "document", body.file_ids,
                     mode=s.db.get_setting("answer_mode", "llm"))
    out["model"] = s.llm.chat_model
    s.db.execute("INSERT INTO history(ts,question,answer,agent,sources,file_ids) VALUES(?,?,?,?,?,?)",
                 (now(), body.question, out["answer"], "document", json.dumps(out["sources"]), json.dumps(out.get("history_file_ids") or [])))
    return out

@api.get("/history")
def history(request: Request):
    return list(reversed(S(request).db.query("SELECT * FROM history ORDER BY id DESC LIMIT 50")))

@api.delete("/history")
def clear_history(request: Request):
    cur = S(request).db.execute("DELETE FROM history"); return {"ok": True, "deleted": cur.rowcount}


# ---- Meeting transcription (local Whisper model only; never downloads a model)
@api.post("/meetings/transcribe")
def transcribe_meeting(request: Request, file: UploadFile = File(...), language: str = Form("auto")):
    s = S(request)
    name = Path(file.filename or "meeting").name
    ext = Path(name).suffix.lower()
    if ext not in VIDEO_EXT | AUDIO_EXT:
        raise HTTPException(400, "Choose an audio/video file (MP4, MKV, MOV, AVI, WEBM, WAV, MP3, M4A, AAC, FLAC or OGG).")
    model_path = os.environ.get("KH_WHISPER_MODEL_PATH", "").strip()
    if not model_path or not os.path.isdir(model_path):
        raise HTTPException(409, "Local speech model not configured. Set KH_WHISPER_MODEL_PATH to a downloaded faster-whisper model folder; the app will not download models.")
    meeting_dir = data_dir() / "meetings"
    meeting_dir.mkdir(parents=True, exist_ok=True)
    safe_stem = Path(name).stem[:70]
    import uuid
    target = meeting_dir / f"{safe_stem}_{uuid.uuid4().hex[:8]}{ext}"
    try:
        total = 0
        with target.open("wb") as out:
            while True:
                block = file.file.read(1024 * 1024)
                if not block: break
                total += len(block)
                if total > 500 * 1024 * 1024:
                    raise HTTPException(413, "Meeting file exceeds 500 MB.")
                out.write(block)
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            raise HTTPException(501, "Speech transcription dependency is missing. Install backend requirements.")
        model = WhisperModel(model_path, device="cpu", compute_type="int8", local_files_only=True)
        kwargs = {} if language == "auto" else {"language": language}
        segments, info = model.transcribe(str(target), vad_filter=True, **kwargs)
        lines = []
        for seg in segments:
            stamp = f"[{int(seg.start//60):02d}:{int(seg.start%60):02d}]"
            lines.append(f"{stamp} {seg.text.strip()}")
        transcript = "\n".join(lines).strip()
        if not transcript:
            raise HTTPException(422, "No speech detected in this recording.")
        txt_path = meeting_dir / f"{safe_stem}_{uuid.uuid4().hex[:8]}.txt"
        txt_path.write_text(f"Meeting: {name}\nLanguage: {getattr(info, 'language', 'unknown')}\n\n{transcript}\n", encoding="utf-8")
        row = s.db.one("SELECT id FROM folders WHERE path=?", (str(meeting_dir),))
        if row:
            fid = row["id"]
        else:
            fid = s.db.execute("INSERT INTO folders(path,added_at,watching) VALUES(?,?,0)", (str(meeting_dir), now())).lastrowid
        s.scan_async(fid, force=True)
        return {"transcript": transcript, "language": getattr(info, "language", "unknown"),
                "duration": getattr(info, "duration", None), "saved_as": str(txt_path),
                "message": "Transcript saved as a searchable TXT document. It will appear in Documents after indexing."}
    except HTTPException:
        raise
    except Exception as e:
        logging.getLogger("kh.meetings").exception("transcription failed")
        raise HTTPException(500, f"Transcription failed: {type(e).__name__}: {e}")
    finally:
        try: target.unlink(missing_ok=True)
        except Exception: pass

# ---- expert system
class FactIn(BaseModel):
    key: str
    value: str | int | float | bool
    source: str = "user"

class GoalIn(BaseModel):
    fact: str
    value: str | int | float | bool

def _rules(s):
    return [dict(json.loads(r["body"]), id=r["id"], enabled=bool(r["enabled"])) for r in s.db.query("SELECT * FROM rules")]

def _facts(s):
    return {r["key"]: json.loads(r["value"]) for r in s.db.query("SELECT key,value FROM facts")}

@api.get("/expert")
def expert_state(request: Request):
    s = S(request)
    return {"facts": s.db.query("SELECT key,value,source FROM facts"), "rules": _rules(s)}

@api.put("/expert/rules")
async def put_rule(request: Request):
    s, rule = S(request), await request.json()
    try:
        expert.validate_rule(rule)
    except ValueError as e:
        raise HTTPException(400, str(e))
    body = {k: v for k, v in rule.items() if k not in ("id", "enabled")}
    s.db.execute("INSERT INTO rules(id,name,body,source,enabled) VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                 "name=excluded.name,body=excluded.body,source=excluded.source,enabled=excluded.enabled",
                 (rule["id"], rule.get("name", ""), json.dumps(body), rule.get("source", ""), int(rule.get("enabled", True))))
    return {"ok": True}

@api.delete("/expert/rules/{rid}")
def del_rule(rid: str, request: Request):
    S(request).db.execute("DELETE FROM rules WHERE id=?", (rid,)); return {"ok": True}

@api.put("/expert/facts")
def put_fact(f: FactIn, request: Request):
    S(request).db.execute("INSERT INTO facts(key,value,source,updated) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                          "value=excluded.value,source=excluded.source,updated=excluded.updated",
                          (f.key, json.dumps(f.value), f.source, now()))
    return {"ok": True}

@api.delete("/expert/facts/{key}")
def del_fact(key: str, request: Request):
    S(request).db.execute("DELETE FROM facts WHERE key=?", (key,)); return {"ok": True}

@api.post("/expert/forward")
def forward(request: Request):
    s = S(request); return expert.forward_chain(_facts(s), _rules(s))

@api.post("/expert/backward")
def backward(goal: GoalIn, request: Request):
    s = S(request); return expert.backward_chain(goal.model_dump(), _facts(s), _rules(s))

# ---- settings / diagnostics
class SettingsIn(BaseModel):
    excludes: list[str] | None = None
    answer_mode: str | None = None

@api.get("/settings")
def get_settings(request: Request):
    s = S(request)
    c = lambda sql: s.db.one(sql)["n"]  # noqa: E731
    return {"answer_mode": s.db.get_setting("answer_mode", "llm"), "excludes": s.db.excludes(), "default_excludes": DEFAULT_EXCLUDES,
            "paths": {"data": str(data_dir()), "database": str(db_path()), "logs": str(log_dir()), "backups": str(backups_dir())},
            "counts": {"folders": c("SELECT COUNT(*) n FROM folders"), "files": c("SELECT COUNT(*) n FROM files"),
                       "chunks": c("SELECT COUNT(*) n FROM chunks")}}

@api.put("/settings")
def put_settings(b: SettingsIn, request: Request):
    s = S(request)
    if b.answer_mode is not None:
        if b.answer_mode not in ("extractive", "llm"):
            raise HTTPException(400, "answer_mode must be 'extractive' or 'llm'.")
        s.db.set_setting("answer_mode", b.answer_mode)
    if b.excludes is not None:
        s.db.set_setting("excludes", [x.strip() for x in b.excludes if x.strip()])
    return get_settings(request)

@api.get("/logs")
def logs(request: Request, lines: int = 200):
    p = log_dir() / "app.log"
    return {"path": str(p), "text": "\n".join(p.read_text(errors="replace").splitlines()[-lines:]) if p.exists() else ""}

class RestoreIn(BaseModel):
    path: str

class WipeIn(BaseModel):
    confirm: str

@api.post("/backup")
def make_backup(request: Request):
    s = S(request)
    return backup.create_backup(s.db, backups_dir())

@api.post("/backup/restore")
def restore_backup(body: RestoreIn, request: Request):
    s = S(request)
    try:
        return backup.restore_backup(s.db, body.path)
    except backup.BackupError as e:
        raise HTTPException(400, str(e))

@api.post("/data/wipe")
def wipe_data(body: WipeIn, request: Request):
    """Deletes app data only (index, history, rules, settings). Never touches original user files."""
    if body.confirm != "DELETE":
        raise HTTPException(400, "Type DELETE to confirm. Your original files are never deleted.")
    backup.wipe_local_data(S(request).db)
    return {"ok": True}


# ---- Ollama (local runtime; loopback only, never auto-downloads)
RECOMMENDED = [{"model": "qwen3:4b", "note": "Default. About 2 GB download, 8 GB RAM recommended."},
               {"model": "qwen2.5:7b", "note": "Optional, higher quality. Requires more RAM."}]

def _ollama_report(s):
    st = s.llm.status(max_age=0)
    return {"host": s.llm.host, "running": st["running"], "installed": st["installed"], "error": st["error"], "diagnosis": ("Ollama service is not reachable at 127.0.0.1:11434." if not st["running"] else ("Chat model is missing: " + s.llm.chat_model if not st["chat_ready"] else None)),
             "chat_model": s.llm.chat_model, "chat_ready": st["chat_ready"],
            "chat_candidates": [m for m in st["installed"] if not is_embedding_model(m)],
            "embed_model": s.llm.embed_model,
            "embed_ready": st["embed_ready"], "answer_mode": s.db.get_setting("answer_mode", "llm"), "recommended": RECOMMENDED,
            "setup": ["1. Install Ollama from https://ollama.com (one-time, needs internet once).",
                      "2. Start Ollama (it runs in the system tray).",
                      f"3. In a terminal run: ollama pull {s.llm.chat_model}  (one-time download; this app never downloads models itself).",
                      "4. Optional for semantic search: ollama pull bge-m3",
                      "5. Come back here and press Check Ollama."]}

@api.get("/ollama/status")
def ollama_status(request: Request):
    return _ollama_report(S(request))

class ModelIn(BaseModel):
    model: str

@api.put("/ollama/model")
def ollama_set_model(body: ModelIn, request: Request):
    s = S(request)
    st = s.llm.status(max_age=0)
    if not st["running"]:
        raise HTTPException(400, "Ollama is not running, so the model list cannot be checked.")
    if body.model not in st["installed"]:
        raise HTTPException(400, f"Model '{body.model}' is not installed locally. Install it with: ollama pull {body.model}")
    if is_embedding_model(body.model) or body.model == s.llm.embed_model:
        raise HTTPException(400, f"'{body.model}' is an embedding model and cannot answer chat requests. Choose a chat model such as qwen3:4b.")
    s.db.set_setting("chat_model", body.model)
    s.rebuild_llm()
    return _ollama_report(s)
