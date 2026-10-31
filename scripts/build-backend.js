// Bundles the FastAPI backend with PyInstaller into desktop/backend-dist/kh-server.
// Must run on the target OS (Windows build on Windows, macOS build on macOS).
const { spawnSync } = require("child_process");
const path = require("path");
const { python, root } = require("./python");
const args = ["-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "kh-server",
  "--distpath", path.join(root, "desktop", "backend-dist"), "--workpath", path.join(root, "backend", "build"),
  "--specpath", path.join(root, "backend", "build"), "--paths", path.join(root, "backend"),
  "--collect-all", "chromadb", "--collect-all", "faster_whisper", "--collect-all", "ctranslate2", "--collect-all", "av", "--collect-all", "pytesseract", "--collect-all", "fitz", "--collect-all", "PIL", "--collect-all", "openpyxl", "--collect-all", "odf", "--collect-all", "striprtf", "--collect-all", "multipart", "--collect-submodules", "uvicorn", "--collect-submodules", "watchdog", "--collect-submodules", "app",
  "--hidden-import", "app.main", path.join(root, "backend", "run_server.py")];
const r = spawnSync(python, args, { cwd: path.join(root, "backend"), stdio: "inherit" });
process.exit(r.status === null ? 1 : r.status);
