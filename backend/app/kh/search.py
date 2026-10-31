import os
import re
from pathlib import Path

STOP = set("a an the of in on at to for is are was were be been and or but what whats who when where which how "
           "tell me about written write wrote says say said does do did can could would should please explain "
           "summarize summary describe this that these those it its with from by as into my our your their".split())


def tokens(q):
    return [t for t in re.findall(r"\w+", q.lower()) if t not in STOP and len(t) > 1]


def fts_query(q):
    toks = tokens(q)
    return " OR ".join(f'"{t}"' for t in toks) if toks else None


def _filters_sql(filters):
    where, params = [], []
    f = filters or {}
    if f.get("folder_id"):
        where.append("f.folder_id=?"); params.append(f["folder_id"])
    if f.get("exts"):
        where.append("f.ext IN (%s)" % ",".join("?" * len(f["exts"]))); params += [e.lower() for e in f["exts"]]
    if f.get("modified_after"):
        where.append("f.mtime>=?"); params.append(f["modified_after"])
    if f.get("modified_before"):
        where.append("f.mtime<=?"); params.append(f["modified_before"])
    if f.get("name_contains"):
        where.append("LOWER(f.name) LIKE ?"); params.append("%" + f["name_contains"].lower() + "%")
    if f.get("file_ids"):
        where.append("f.id IN (%s)" % ",".join("?" * len(f["file_ids"]))); params += list(f["file_ids"])
    return where, params


def keyword_chunks(db, query, filters=None, limit=20):
    fq = fts_query(query)
    if not fq:
        return []
    where, params = _filters_sql(filters)
    sql = ("SELECT c.id chunk_id, c.text, c.page, c.line_start, c.line_end, c.section, f.id file_id, f.name, f.path, "
           "bm25(chunks_fts) score FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid "
           "JOIN files f ON f.id=c.file_id WHERE chunks_fts MATCH ? AND f.status='indexed'")
    if where:
        sql += " AND " + " AND ".join(where)
    sql += " ORDER BY score LIMIT ?"
    return db.query(sql, [fq] + params + [limit])


def semantic_chunks(db, vectors, embedder, query, filters=None, limit=20):
    if not (vectors and embedder):
        return []
    try:
        vec = embedder.embed([query])[0]
        file_ids = None
        if filters:
            where, params = _filters_sql(filters)
            if where:
                file_ids = [r["id"] for r in db.query("SELECT f.id FROM files f WHERE " + " AND ".join(where), params)]
                if not file_ids:
                    return []
        hits = vectors.query(vec, n=limit, file_ids=file_ids)
    except Exception:
        return []
    out = []
    for cid, dist in hits:
        r = db.one("SELECT c.id chunk_id,c.text,c.page,c.line_start,c.line_end,c.section,f.id file_id,f.name,f.path "
                   "FROM chunks c JOIN files f ON f.id=c.file_id WHERE c.id=?", (cid,))
        if r:
            r["distance"] = dist
            out.append(r)
    return out


def hybrid_chunks(db, query, vectors=None, embedder=None, filters=None, limit=8):
    kw = keyword_chunks(db, query, filters, limit * 2)
    sem = semantic_chunks(db, vectors, embedder, query, filters, limit * 2)
    scores, by_id = {}, {}
    for lst in (kw, sem):
        for rank, r in enumerate(lst):
            scores[r["chunk_id"]] = scores.get(r["chunk_id"], 0) + 1.0 / (60 + rank)
            by_id.setdefault(r["chunk_id"], r)
    ranked = sorted(by_id.values(), key=lambda r: -scores[r["chunk_id"]])[:limit]
    qt = set(tokens(query))
    kw_ids = {r["chunk_id"] for r in kw}
    sem_ids = {r["chunk_id"] for r in sem}
    for r in ranked:
        words = set(re.findall(r"\w+", r["text"].lower()))
        r["coverage"] = round(len(qt & words) / len(qt), 2) if qt else 0.0
        r["via"] = [m for m, s in (("keyword", kw_ids), ("semantic", sem_ids)) if r["chunk_id"] in s]
    return ranked


def search_files(db, query, filters=None, vectors=None, embedder=None, sort="relevance", limit=30):
    """Filename (exact > substring > token) first, then content matches; each result says why it matched."""
    q = query.strip()
    results = {}
    where, params = _filters_sql(filters)
    base = "SELECT f.* FROM files f WHERE f.status IN ('indexed','duplicate')"
    if where:
        base += " AND " + " AND ".join(where)
    files = db.query(base, params)
    ql = q.lower()
    qtoks = set(tokens(q))
    for f in files:
        name = f["name"].lower()
        stem = Path(name).stem
        score, why = 0, None
        if name == ql or stem == ql:
            score, why = 100, "Exact filename match"
        elif ql and ql in name:
            score, why = 70, "Filename contains your text"
        elif qtoks and qtoks <= set(re.findall(r"\w+", name)):
            score, why = 50, "Filename contains all search words"
        if why:
            results[f["id"]] = {"file": f, "score": score, "why": [why], "snippets": []}
    for ch in hybrid_chunks(db, q, vectors, embedder, filters, limit=limit):
        e = results.setdefault(ch["file_id"], {"file": db.one("SELECT * FROM files WHERE id=?", (ch["file_id"],)),
                                                "score": 0, "why": [], "snippets": []})
        e["score"] += 10 * ch["coverage"] + 5
        via = "+".join(ch["via"]) or "content"
        if f"Content match ({via})" not in e["why"]:
            e["why"].append(f"Content match ({via})")
        if len(e["snippets"]) < 2:
            e["snippets"].append({k: ch[k] for k in ("text", "page", "line_start", "line_end", "chunk_id")})
    out = list(results.values())
    keys = {"relevance": lambda r: -r["score"], "date": lambda r: -(r["file"]["mtime"] or 0),
            "name": lambda r: r["file"]["name"].lower()}
    out.sort(key=keys.get(sort, keys["relevance"]))
    return out[:limit]


FILE_RE = re.compile(r"([\w][\w \-().]*?\.[A-Za-z0-9]{1,5})\b")


def find_named_files(db, question):
    """Resolve filenames mentioned in a question. Exact filename first, then stem mentions."""
    ql = question.lower()
    files = db.query("SELECT * FROM files WHERE status IN ('indexed','duplicate')")
    exact = [f for f in files if f["name"].lower() in ql]
    if exact:
        longest = max(len(f["name"]) for f in exact)
        exact = [f for f in exact if len(f["name"]) == longest]
        return sorted(exact, key=lambda f: -(f["mtime"] or 0)), "exact"
    def _stem_hit(f):
        st = Path(f["name"]).stem.lower()
        return len(st) >= 5 and re.search(r"(?<![\w])" + re.escape(st) + r"(?![\w])", ql) is not None
    stem = [f for f in files if _stem_hit(f)]
    if stem:
        longest = max(len(Path(f["name"]).stem) for f in stem)
        stem = [f for f in stem if len(Path(f["name"]).stem) == longest]
        return sorted(stem, key=lambda f: -(f["mtime"] or 0)), "stem"
    return [], None


def file_chunks(db, file_id, limit=None):
    sql = "SELECT c.id chunk_id,c.text,c.page,c.line_start,c.line_end,c.section,f.id file_id,f.name,f.path " \
          "FROM chunks c JOIN files f ON f.id=c.file_id WHERE c.file_id=? ORDER BY c.idx"
    rows = db.query(sql + (" LIMIT %d" % limit if limit else ""), (file_id,))
    return rows


def preview(db, file_id, q=None, max_chunks=6):
    f = db.one("SELECT * FROM files WHERE id=?", (file_id,))
    if not f:
        return None
    if q:
        rows = keyword_chunks(db, q, {"file_ids": [file_id]}, max_chunks)
    else:
        rows = []
    if not rows:
        rows = file_chunks(db, file_id, max_chunks)
    return {"file": f, "exists_on_disk": os.path.exists(f["path"]), "chunks": rows}
