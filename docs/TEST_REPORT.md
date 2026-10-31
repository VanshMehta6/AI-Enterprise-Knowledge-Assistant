# Test report (updated local document + meetings build)

Environment: Linux sandbox, Python 3.13, Node 22. No Windows desktop, no live Ollama server, no faster-whisper model, no Tesseract engine, and no network access to npm registry.

## Executed checks

| Check | Result | Notes |
|---|---|---|
| Backend unit suite | **PASS** 63 tests | `python -m unittest discover -s tests -p "test_*.py"` |
| FastAPI integration suite | **PASS** 6 tests | Includes token checks, indexing/search/ask, settings and meeting endpoint local-model guard |
| Frontend navigation/security tests | **PASS** 3/3 | `node --test frontend/tests/*.test.mjs` |
| Python source compilation | **PASS** | `compileall` on backend app |
| Real Ollama connection / model inference | **NOT VERIFIED** | No Ollama process available in this environment |
| Ollama model routing regression | **PASS (unit/mock)** | Embedding-only models are filtered from chat model choices; legacy `bge-m3` chat setting resets to `qwen3:4b` |
| Real OCR quality | **NOT VERIFIED** | Python wrappers are present in requirements; Tesseract desktop engine is external |
| Real audio/video transcription | **NOT VERIFIED** | faster-whisper package/model not installed here; endpoint and configuration guard tested |
| Frontend production build | **NOT VERIFIED** | npm package cache incomplete and network disabled |
| Electron launch / Windows installer | **NOT VERIFIED** | Requires Windows build environment and installed packages |

## Important setup

- Ollama: install/start Ollama, then `ollama pull qwen3:4b`. Optional embeddings: `ollama pull bge-m3`.
- OCR: install Tesseract OCR separately and ensure `tesseract.exe` is on PATH.
- Meetings: download a faster-whisper model separately and set `KH_WHISPER_MODEL_PATH` to its local model directory. No model is downloaded by the app.
- Build UI and desktop package after installing npm dependencies: `npm run setup`, `npm run build:frontend`, then `npm run dist:win`.

The app uses only local runtimes. Do not interpret the mock Ollama tests as proof that a real Ollama installation works on the target PC.
