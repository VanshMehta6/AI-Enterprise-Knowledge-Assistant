// Starts the Vite dev server, then Electron (which itself starts the FastAPI backend on 127.0.0.1).
const { spawn } = require("child_process");
const path = require("path");
const root = path.join(__dirname, "..");
const vite = spawn(process.execPath, [path.join(root, "frontend", "node_modules", "vite", "bin", "vite.js")],
  { cwd: path.join(root, "frontend"), stdio: "inherit" });
const electronExe = require(path.join(root, "desktop", "node_modules", "electron"));
setTimeout(() => {
  const el = spawn(electronExe, ["."], { cwd: path.join(root, "desktop"), stdio: "inherit" });
  el.on("exit", () => { vite.kill(); process.exit(0); });
}, 3000);
process.on("SIGINT", () => { vite.kill(); process.exit(0); });
