"""Offline Extractive Assistant: builds an answer ONLY from sentences copied verbatim from retrieved chunks.
Deterministic lexical scoring (query-term coverage). No model, no network. Not an LLM and never presented as one."""
import re

from . import search as S

_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
MIN_COVERAGE = 0.34


def _stem(t):
    return t[:-1] if len(t) > 3 and t.endswith("s") else t


def sentences(text):
    out = []
    for s in _SPLIT.split(text or ""):
        s = " ".join(s.split())
        if 25 <= len(s) <= 400:
            out.append(s)
    return out


def _norm(s):
    return re.sub(r"\W+", " ", s.lower()).strip()


def extract_answer(question, chunks, summary=False, max_sentences=4):
    """Return (markdown_answer, used_source_numbers) or None when evidence is insufficient.
    chunks must be the SAME ordered list used to build sources, so [S<n>] = chunks[n-1]."""
    qt = {_stem(t) for t in S.tokens(question)}
    picked, seen = [], set()
    if summary:
        for n, c in enumerate(chunks, 1):
            ss = sentences(c["text"])
            for s in ss[:1] + sorted(ss[1:], key=len, reverse=True)[:1]:
                k = _norm(s)
                if k not in seen:
                    seen.add(k)
                    picked.append((n, ss.index(s), s))
        picked = picked[:max(max_sentences * 2, 8)]
        head = "## Summary (extracted from your files)"
    else:
        if not qt:
            return None
        scored = []
        for n, c in enumerate(chunks, 1):
            for pos, s in enumerate(sentences(c["text"])):
                hit = len(qt & {_stem(t) for t in S.tokens(s)})
                cov = hit / len(qt)
                if hit and cov >= MIN_COVERAGE:
                    scored.append((cov, -n, -pos, n, pos, s))
        scored.sort(reverse=True)
        for cov, _a, _b, n, pos, s in scored:
            k = _norm(s)
            if k in seen:
                continue
            seen.add(k)
            picked.append((n, pos, s))
            if len(picked) >= max_sentences:
                break
        head = "## Answer (extracted from your files)"
    if not picked:
        return None
    picked.sort()
    body = "\n".join(f"- {s} [S{n}]" for n, _p, s in picked)
    note = ("\n\n_Extractive mode: these sentences are copied word-for-word from your documents and were selected by "
            "keyword overlap. Nothing was generated or paraphrased._")
    return f"{head}\n{body}{note}", sorted({n for n, _p, _s in picked})
