# AI Knowledge Assistant (Windows desktop, local Ollama)

Ask questions about your own documents. Everything runs on your computer: an Electron desktop app, a local Python service it starts and stops itself, and a local [Ollama](https://ollama.com) model. No account, no cloud AI, no API keys, no web app to start.

## Features
- **Documents** — indexes PDF, DOCX, PPTX, TXT, Markdown, CSV/TSV, XLSX/XLSM, HTML, RTF, OpenDocument, JSON, email, images (OCR) and readable text/code files, including text files with uncommon extensions. PPTX extraction includes slide text, tables, notes, grouped shapes, diagrams and OCR of embedded images. Original files are never changed.
- **OCR** — local Tesseract OCR for image files and scanned PDF pages. Install the Tesseract desktop engine separately; PyMuPDF/Pillow render scanned PDF pages locally.
- **Meetings** — upload an audio/video recording and create a timestamped transcript saved as a searchable TXT document. Uses a local faster-whisper model folder only; the app does not download speech models.
- **Ask Assistant** — retrieves passages first, then asks the Ollama model to answer only from them, with `[S#]` source citations (file, page/lines). Says so when evidence is insufficient. Summaries: "Summarize <file>".
- **Search** — keyword (SQLite FTS5) search with excerpts and locations; optional semantic search if `bge-m3` is installed in Ollama. Works without Ollama.
- **Knowledge Rules** — small IF–THEN expert system: facts, rules, forward chaining, backward chaining, explanation trace.
- **Settings** — Ollama status check, installed-model picker, answer mode, storage locations, backup/restore, clear index, delete app data (typed confirmation).
- **Without Ollama or model:** answers fall back to a basic *extractive* mode (sentences copied word-for-word from your documents, clearly labelled). Never a cloud fallback.

## First-run setup (one time, needs internet once)
1. Install Windows app from `desktop/release/*.exe` (build below) → Desktop and Start Menu shortcuts.
2. Install Ollama (https://ollama.com), make sure it is running.
3. `ollama pull qwen3:4b` (about 2 GB; default model, ~8 GB RAM recommended). Optional higher quality: `ollama pull qwen2.5:7b` (~4.7 GB, ~16 GB RAM). Optional semantic search: `ollama pull bge-m3`.
4. Open the app → Settings → *Check Ollama / refresh models* → choose a chat model. Embedding-only models such as `bge-m3` are excluded from the chat-model picker to prevent `/api/chat` HTTP 400 errors.
5. Optional OCR: install Tesseract OCR for Windows and ensure `tesseract.exe` is on PATH. OCR Python packages are included in backend requirements.
6. Optional Meetings: download a faster-whisper model separately and set `KH_WHISPER_MODEL_PATH` to its local folder before starting the backend. No model is auto-downloaded.
After that, no internet is needed.

## Architecture
```
Electron window (React UI, sandboxed, CSP, only loopback requests allowed)
   │ IPC: folder picker, reveal file          │ HTTP 127.0.0.1:<free port> + per-launch token
   ▼                                          ▼
Electron main.js ── spawns/stops ──▶ Python backend (FastAPI)
                                       ├─ extract → chunk → SQLite (+FTS5)   %APPDATA%\AIKnowledgeHub
                                       ├─ retrieval → Ollama (127.0.0.1:11434 only) | extractive fallback
                                       └─ expert system (rules/facts in SQLite)
```
Code: `desktop/` Electron · `frontend/` React · `backend/app/kh/` ingestion, retrieval, answering, Ollama client, expert, backup · `backend/app/api/hub.py` API.

## Develop and build (Windows)
```
npm run setup                      # npm deps (frontend, desktop)
python -m venv .venv && .venv\Scripts\pip install -r backend\requirements-dev.txt
npm run dev                        # Vite + Electron (starts backend itself)
npm run dist:win                   # frontend build + PyInstaller backend + NSIS installer
```
Real end-to-end check (needs Ollama + model): `python backend/tests/e2e_real.py`
Tests: `cd backend && python -m unittest discover -s tests -p "test_*.py"` · `node --test frontend/tests/*.test.mjs`

## Supported extraction notes
- Legacy binary `.doc`, `.ppt` and `.xls` are not supported directly; save them as DOCX, PPTX or XLSX first.
- Image/scanned-PDF OCR requires the Tesseract engine installed on the computer. Without it, normal selectable PDF text and office text still extract.
- Meeting transcription requires a local faster-whisper model directory configured with `KH_WHISPER_MODEL_PATH`; this project does not download or bundle model weights.
- Audio/video is processed from the Meetings screen, not as a normal folder-index file.

## Known limitations
See `docs/TEST_REPORT.md` for exactly what was and was not verified. Real Ollama, Tesseract, faster-whisper, Windows installer and offline end-to-end runs still require verification on a Windows machine.
