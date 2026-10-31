"""Entry point for dev and for the PyInstaller-bundled backend. Binds to loopback only."""
import argparse
import os
import uvicorn

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("KH_PORT", "8765")))
    a = ap.parse_args()
    
    print(f"--> Starting Python Backend on http://127.0.0.1:{a.port}")
    
    try:
        from app.main import app
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="info")
    except Exception as e:
        print(f"--> CRITICAL ERROR STARTING BACKEND: {e}")
        import traceback
        traceback.print_exc()