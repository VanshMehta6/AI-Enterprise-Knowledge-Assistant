import re
from dataclasses import dataclass


@dataclass
class Chunk:
    text: str
    page: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    section: str | None = None


def _split_long(text: str, size: int, overlap: int):
    if len(text) <= size:
        return [text]
    parts, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = max(text.rfind(". ", start, end), text.rfind("\n", start, end))
            if cut > start + size // 2:
                end = cut + 1
        parts.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return [p for p in parts if p]


def chunk_segments(segments, size=1000, overlap=150):
    chunks, buf = [], None

    def flush():
        nonlocal buf
        if buf and buf.text.strip():
            chunks.append(buf)
        buf = None

    for seg in segments:
        text = re.sub(r"[ \t]+", " ", seg.text).strip()
        if not text:
            continue
        if len(text) > size:
            flush()
            n = len(text)
            for part in _split_long(text, size, overlap):
                chunks.append(Chunk(part, seg.page, seg.line_start, seg.line_end, seg.section))
            continue
        if buf and (buf.page != seg.page or len(buf.text) + len(text) + 1 > size):
            flush()
        if buf is None:
            buf = Chunk(text, seg.page, seg.line_start, seg.line_end, seg.section)
        else:
            buf.text += "\n" + text
            if seg.line_end is not None:
                buf.line_end = seg.line_end
    flush()
    return chunks
