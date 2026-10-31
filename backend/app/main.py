import os
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.hub import api
from app.core.state import State

from faster_whisper import WhisperModel

TOKEN = os.environ.get("KH_TOKEN") or secrets.token_urlsafe(32)


@asynccontextmanager
async def lifespan(app):
    app.state.kh = State()
    
    # --- ADDED: Load the Whisper model on startup ---
    model_path = os.environ.get("KH_WHISPER_MODEL_PATH")
    if model_path and os.path.isdir(model_path):
        try:
            print(f"Loading faster-whisper model from: {model_path}")
            # Using CPU and int8 is safe for most systems. 
            # If you have an NVIDIA GPU, you can change device="cuda" and compute_type="float16"
            app.state.whisper_model = WhisperModel(model_path, device="cpu", compute_type="int8")
            print("Whisper model loaded successfully.")
        except Exception as e:
            print(f"ERROR: Failed to load Whisper model: {e}")
            app.state.whisper_model = None
    else:
        print("WARNING: KH_WHISPER_MODEL_PATH is not set or points to an invalid directory.")
        print("Speech transcription will be disabled.")
        app.state.whisper_model = None
    # ------------------------------------------------

    yield
    
    app.state.kh.close()


app = FastAPI(title="AI Enterprise Knowledge & Decision Hub", version="3.0.0", lifespan=lifespan)

# Dev-only origin for the Vite server. Packaged app is served same-origin by this backend.
app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def internal_token(request: Request, call_next):
    """App-to-backend protection (not a user login): every /api call must carry the per-launch token."""
    p = request.url.path
    if p.startswith("/api") and request.method != "OPTIONS" and p != "/api/ping":
        if request.headers.get("x-kh-token") != TOKEN:
            return JSONResponse({"detail": "Missing or invalid internal token."}, status_code=401)
    return await call_next(request)


@app.get("/api/ping")
def ping():
    return {"ok": True}


app.include_router(api)

_fe = os.environ.get("KH_FRONTEND_DIR")
if _fe and os.path.isdir(_fe):
    app.mount("/", StaticFiles(directory=_fe, html=True), name="ui")