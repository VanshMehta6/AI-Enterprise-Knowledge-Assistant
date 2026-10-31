"""Read-only document extraction with optional local OCR. Never executes embedded scripts."""
import csv
import io
import json
import re
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

class ExtractionError(Exception):
    pass

@dataclass
class Segment:
    text: str
    page: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    section: str | None = None

DOC_EXT = {
    ".pdf", ".docx", ".txt", ".text", ".md", ".markdown", ".rst", ".log",
    ".html", ".htm", ".csv", ".tsv", ".pptx", ".xlsx", ".xlsm",
    ".json", ".jsonl", ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".rtf",
    ".odt", ".ods", ".odp", ".eml", ".sql"
}
CODE_EXT = {".py", ".java", ".js", ".jsx", ".ts", ".tsx", ".c", ".h", ".cpp", ".hpp",
            ".cc", ".cs", ".go", ".rs", ".sh", ".env.example"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".wma"}
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".mpeg", ".mpg", ".m4v"}
SUPPORTED = DOC_EXT | CODE_EXT | IMAGE_EXT

def is_supported_file(path):
    path = Path(path)
    if path.suffix.lower() in SUPPORTED: return True
    if path.suffix.lower() in AUDIO_EXT | VIDEO_EXT: return False
    try:
        with path.open("rb") as stream: raw = stream.read(8192)
        if b"\\x00" in raw: return False
        decode_bytes(raw)
        return True
    except Exception:
        return False

def decode_bytes(raw: bytes) -> str:
    if b"\x00" in raw[:4096] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ExtractionError("File looks binary, not text.")
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("latin-1", errors="replace")

def _line_groups(text, max_chars=800):
    segs, buf, start, size = [], [], 1, 0
    for n, line in enumerate(text.splitlines(), 1):
        if not buf: start = n
        buf.append(line); size += len(line) + 1
        if size >= max_chars:
            segs.append(Segment("\n".join(buf), line_start=start, line_end=n)); buf, size = [], 0
    if buf: segs.append(Segment("\n".join(buf), line_start=start, line_end=start + len(buf) - 1))
    return [s for s in segs if s.text.strip()]

def _plain(path):
    return _line_groups(decode_bytes(path.read_bytes()))

def _ocr_image(image):
    try:
        import pytesseract
        return pytesseract.image_to_string(image).strip()
    except ImportError as e:
        raise ExtractionError("Image contains no readable text layer. Install Tesseract OCR and pytesseract to extract image text.") from e
    except Exception as e:
        raise ExtractionError(f"OCR failed. Check local Tesseract installation: {e}") from e

def _pdf(path):
    from pypdf import PdfReader
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("PDF is password-protected.")
        segs = []
        for i, page in enumerate(reader.pages, 1):
            t = (page.extract_text() or "").strip()
            if t: segs.append(Segment(t, page=i))
        if not segs:
            # Scanned PDF fallback. PyMuPDF renders locally; Tesseract performs OCR locally.
            try:
                import fitz
                from PIL import Image
                import pytesseract
                doc = fitz.open(str(path))
                for i, page in enumerate(doc, 1):
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    image = Image.open(io.BytesIO(pix.tobytes("png")))
                    text = pytesseract.image_to_string(image).strip()
                    if text: segs.append(Segment(text, page=i, section="OCR"))
            except ImportError:
                raise ExtractionError("No selectable PDF text found. Install PyMuPDF, Pillow, pytesseract and the Tesseract OCR engine for scanned PDFs.")
            except Exception as e:
                raise ExtractionError(f"Scanned PDF OCR failed. Check Tesseract installation: {e}") from e
        return segs
    except ExtractionError: raise
    except Exception as e: raise ExtractionError(f"Corrupt or unreadable PDF: {e}") from e

def _docx(path):
    from docx import Document
    try: doc = Document(str(path))
    except Exception as e: raise ExtractionError(f"Corrupt or unreadable DOCX: {e}") from e
    segs, section = [], None
    for para in doc.paragraphs:
        t = para.text.strip()
        if t:
            if para.style is not None and para.style.name.lower().startswith("heading"): section = t
            segs.append(Segment(t, section=section))
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells): segs.append(Segment(" | ".join(cells), section=section))
    return segs

def _shape_text(shape, out):
    # Walk grouped PowerPoint shapes as well as ordinary text, tables and charts.
    if getattr(shape, "shape_type", None) == 6 and hasattr(shape, "shapes"):
        for child in shape.shapes: _shape_text(child, out)
    if getattr(shape, "has_text_frame", False):
        t = shape.text_frame.text.strip()
        if t: out.append(t)
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells): out.append(" | ".join(cells))
    if getattr(shape, "has_chart", False):
        try:
            chart = shape.chart
            for series in chart.series:
                out.append(str(series.name))
                for cat, val in zip(chart.plots[0].categories, series.values):
                    out.append(f"{cat.label}: {val}")
        except Exception: pass

def _pptx(path):
    from pptx import Presentation
    try: prs = Presentation(str(path))
    except Exception as e: raise ExtractionError(f"Corrupt or unreadable PPTX: {e}") from e
    segs = []
    for i, slide in enumerate(prs.slides, 1):
        parts = []
        for shape in slide.shapes:
            _shape_text(shape, parts)
            # OCR embedded screenshots/scans when local Tesseract is installed.
            if getattr(shape, "shape_type", None) == 13:
                try:
                    from PIL import Image
                    image_text = _ocr_image(Image.open(io.BytesIO(shape.image.blob)))
                    if image_text: parts.append("Image text (OCR): " + image_text)
                except Exception:
                    pass
        # SmartArt and some imported diagrams store text in package XML, outside the shape text API.
        try:
            with zipfile.ZipFile(path) as archive:
                xml_name = f"ppt/slides/slide{i}.xml"
                if xml_name in archive.namelist():
                    root = ET.fromstring(archive.read(xml_name))
                    xml_text = [node.text.strip() for node in root.iter()
                                if node.tag.rsplit("}", 1)[-1] == "t" and node.text and node.text.strip()]
                    for value in xml_text:
                        if value not in parts: parts.append(value)
                # Diagram data is shared package-level XML; include it when it contains text.
                for diagram in [n for n in archive.namelist() if n.startswith("ppt/diagrams/data") and n.endswith(".xml")]:
                    root = ET.fromstring(archive.read(diagram))
                    values = [node.text.strip() for node in root.iter()
                              if node.tag.rsplit("}", 1)[-1] == "t" and node.text and node.text.strip()]
                    for value in values:
                        if value not in parts: parts.append(value)
        except Exception:
            pass
        try:
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes: parts.append("Speaker notes: " + notes)
        except Exception: pass
        if parts: segs.append(Segment("\n".join(parts), page=i))
    return segs

def _xlsx(path):
    try:
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
    except ImportError as e: raise ExtractionError("Install openpyxl to read Excel workbooks.") from e
    except Exception as e: raise ExtractionError(f"Corrupt or unreadable Excel file: {e}") from e
    segs = []
    for ws in wb.worksheets:
        rows = []
        for row in ws.iter_rows(values_only=True):
            vals = [str(v).strip() if v is not None else "" for v in row]
            if any(vals): rows.append(" | ".join(vals))
        if rows: segs.append(Segment("Sheet: " + ws.title + "\n" + "\n".join(rows), section=ws.title))
    return segs

def _csv(path):
    text = decode_bytes(path.read_bytes())
    dialect = csv.excel_tab if path.suffix.lower() == ".tsv" else csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect=dialect))
    if not rows: return []
    header = " | ".join(rows[0]); segs = []
    for i in range(1, len(rows), 25):
        body = [" | ".join(r) for r in rows[i:i+25]]
        segs.append(Segment(header + "\n" + "\n".join(body), line_start=i+1, line_end=min(i+25, len(rows))))
    return segs or [Segment(header, line_start=1, line_end=1)]

class _Html(HTMLParser):
    SKIP = {"script", "style", "noscript", "template"}
    def __init__(self): super().__init__(); self.out=[]; self.skip=0
    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP: self.skip += 1
        elif tag in {"p","div","br","li","tr","h1","h2","h3","h4","section"}: self.out.append("\n")
    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip: self.skip -= 1
    def handle_data(self, data):
        if not self.skip: self.out.append(data)

def _html(path):
    parser = _Html(); parser.feed(decode_bytes(path.read_bytes()))
    return _line_groups(re.sub(r"\n\s*\n+", "\n", "".join(parser.out)))

def _image(path):
    try:
        from PIL import Image
        img = Image.open(path)
        text = _ocr_image(img)
        return [Segment(text, section="OCR")] if text else []
    except ImportError as e: raise ExtractionError("Install Pillow, pytesseract and Tesseract OCR to read image files.") from e

def _rtf(path):
    try:
        from striprtf.striprtf import rtf_to_text
        return _line_groups(rtf_to_text(decode_bytes(path.read_bytes())))
    except ImportError as e: raise ExtractionError("Install striprtf to read RTF files.") from e

def _odf(path):
    try:
        from odf.opendocument import load
        from odf import text as odf_text, table as odf_table
        doc = load(str(path)); parts=[]
        for node in doc.getElementsByType(odf_text.P):
            val = "".join(str(x) for x in node.childNodes if getattr(x, "nodeType", None) == 3).strip()
            if val: parts.append(val)
        for node in doc.getElementsByType(odf_table.TableRow):
            cells = []
            for cell in node.getElementsByType(odf_table.TableCell):
                cells.append(" ".join(str(x.data) for x in cell.getElementsByType(odf_text.P)))
            if any(cells): parts.append(" | ".join(cells))
        return _line_groups("\n".join(parts))
    except ImportError as e: raise ExtractionError("Install odfpy to read OpenDocument files.") from e
    except Exception as e: raise ExtractionError(f"Could not read OpenDocument file: {e}") from e

def _json(path):
    raw = decode_bytes(path.read_bytes())
    if path.suffix.lower() == ".jsonl":
        vals = [json.loads(line) for line in raw.splitlines() if line.strip()]
    else: vals = json.loads(raw)
    return _line_groups(json.dumps(vals, ensure_ascii=False, indent=2))

def _eml(path):
    from email import policy
    from email.parser import BytesParser
    msg = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    parts = [f"Subject: {msg.get('subject','')}", f"From: {msg.get('from','')}", f"To: {msg.get('to','')}"]
    body = msg.get_body(preferencelist=("plain",))
    if body:
        try: parts.append(body.get_content())
        except Exception: pass
    return _line_groups("\n".join(parts))

HANDLERS = {
    ".pdf": _pdf, ".docx": _docx, ".pptx": _pptx,
    ".html": _html, ".htm": _html, ".csv": _csv, ".tsv": _csv,
    ".xlsx": _xlsx, ".xlsm": _xlsx, ".rtf": _rtf,
    ".odt": _odf, ".ods": _odf, ".odp": _odf, ".json": _json, ".jsonl": _json,
    ".eml": _eml
}

def extract(path) -> list[Segment]:
    path = Path(path); ext = path.suffix.lower()
    if ext not in SUPPORTED and not is_supported_file(path):
        raise ExtractionError(f"Unsupported binary file type '{ext}'.")
    if ext in IMAGE_EXT: segs = _image(path)
    elif ext in AUDIO_EXT | VIDEO_EXT:
        raise ExtractionError("Audio/video files are handled by the Meetings transcription screen.")
    else:
        try: segs = HANDLERS.get(ext, _plain)(path)
        except ExtractionError: raise
        except OSError as e: raise ExtractionError(f"Cannot read file: {e.strerror or e}") from e
        except Exception as e: raise ExtractionError(f"Extraction failed: {type(e).__name__}: {e}") from e
    segs = [s for s in segs if s.text and s.text.strip()]
    if not segs: raise ExtractionError("File is empty or has no readable text. For scanned documents/images, check local OCR setup.")
    return segs
