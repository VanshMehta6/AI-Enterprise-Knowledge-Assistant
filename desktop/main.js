const { app, BrowserWindow, dialog, ipcMain, session, shell } = require("electron");
const { spawn } = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

const isDev = !app.isPackaged;
const TOKEN = crypto.randomBytes(24).toString("hex");
const repoRoot = path.join(__dirname, "..");
let port = 0;
let backend = null;
let win = null;
let backendLog = "";

// Files whose default handler may execute code are revealed, never opened.
const NEVER_OPEN = new Set([".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".scr", ".vbs", ".js", ".jse", ".wsf",
  ".sh", ".command", ".app", ".py", ".jar", ".lnk", ".reg", ".html", ".htm", ".xml"]);

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => resolve(p)); });
    s.on("error", reject);
  });
}

function backendCommand() {
  if (!isDev) {
    const exe = process.platform === "win32" ? "kh-server.exe" : "kh-server";
    return { cmd: path.join(process.resourcesPath, "backend", "kh-server", exe), args: ["--port", String(port)], cwd: process.resourcesPath };
  }
  const win = process.platform === "win32";
  const rel = win ? ["Scripts", "python.exe"] : ["bin", "python"];
  
  // Look for .venv in the root, or in the backend folder
  const candidates = [
    path.join(repoRoot, ".venv", ...rel), 
    path.join(repoRoot, "backend", "venv", ...rel),
    path.join(repoRoot, "backend", ".venv", ...rel)
  ];
  
  const py = candidates.find((c) => fs.existsSync(c)) || (win ? "python" : "python3");
  return { cmd: py, args: ["run_server.py", "--port", String(port)], cwd: path.join(repoRoot, "backend") };
}

function ping() {
  return new Promise((resolve) => {
    http.get({ host: "127.0.0.1", port, path: "/api/ping", timeout: 1000 }, (r) => { r.resume(); resolve(r.statusCode === 200); })
      .on("error", () => resolve(false)).on("timeout", function () { this.destroy(); resolve(false); });
  });
}

async function startBackend() {
  port = await freePort();
  const { cmd, args, cwd } = backendCommand();
  const env = { ...process.env, KH_TOKEN: TOKEN, KH_PORT: String(port) };
  if (!isDev) env.KH_FRONTEND_DIR = path.join(process.resourcesPath, "frontend");
  
  console.log(`Starting backend: ${cmd} ${args.join(' ')}`);
  backend = spawn(cmd, args, { cwd, env, windowsHide: true });
  
  // Pipe the python output directly to the terminal so we can see crashes!
  backend.stdout.on("data", (d) => { 
      const text = d.toString(); 
      backendLog = (backendLog + text).slice(-4000); 
      if (isDev) process.stdout.write(`[Python] ${text}`);
  });
  backend.stderr.on("data", (d) => { 
      const text = d.toString(); 
      backendLog = (backendLog + text).slice(-4000); 
      if (isDev) process.stderr.write(`[Python Error] ${text}`);
  });
  
  let exited = false;
  backend.on("exit", () => { exited = true; });
  backend.on("error", (e) => { backendLog += String(e); exited = true; });
  
  for (let i = 0; i < 240 && !exited; i++) {
    if (await ping()) return true;
    await new Promise((r) => setTimeout(r, 500));
  }
  return false;
}


// OFFLINE ENFORCEMENT: the renderer may only talk to this app's own loopback origins. Everything else is cancelled.
function allowedOrigins() {
  const o = [`http://127.0.0.1:${port}`];
  if (isDev) o.push("http://127.0.0.1:5173", "http://localhost:5173", "ws://127.0.0.1:5173", "ws://localhost:5173");
  return o;
}
function isAllowedUrl(u) {
  try { const x = new URL(u); return allowedOrigins().includes(x.origin); } catch (_) { return false; }
}
function lockDownSession() {
  const ses = session.defaultSession;
  ses.webRequest.onBeforeRequest({ urls: ["http://*/*", "https://*/*", "ws://*/*", "wss://*/*"] }, (d, cb) => cb({ cancel: !isAllowedUrl(d.url) }));
  ses.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  if (!isDev) {
    ses.webRequest.onHeadersReceived((d, cb) => cb({ responseHeaders: { ...d.responseHeaders,
      "Content-Security-Policy": ["default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'"] } }));
  }
}

function stopBackend() { if (backend && !backend.killed) { try { backend.kill(); } catch (_) {} } }

async function createWindow() {
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 1000, minHeight: 650, title: "AI Knowledge Assistant",
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true },
  });
  win.removeMenu?.();
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (e, url) => {
    if (!isAllowedUrl(url)) e.preventDefault();
  });
  const url = isDev ? "http://127.0.0.1:5173" : `http://127.0.0.1:${port}/`;
  for (let i = 0; i < 20; i++) {  // dev: the Vite server may still be starting
    try { await win.loadURL(url); return; } catch (e) { if (!isDev || i === 19) throw e; await new Promise((r) => setTimeout(r, 1000)); }
  }
}

ipcMain.on("kh-config", (e) => { e.returnValue = { token: TOKEN, apiBase: `http://127.0.0.1:${port}`, platform: process.platform }; });
ipcMain.handle("pick-folder", async () => {
  const r = await dialog.showOpenDialog(win, { properties: ["openDirectory"], title: "Select a folder to index" });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle("open-path", async (_e, p) => {
  if (typeof p !== "string" || !fs.existsSync(p)) return "File not found";
  if (NEVER_OPEN.has(path.extname(p).toLowerCase())) { shell.showItemInFolder(p); return "revealed"; }
  return shell.openPath(p);
});
ipcMain.handle("reveal", (_e, p) => { if (typeof p === "string" && fs.existsSync(p)) shell.showItemInFolder(p); });

if (!app.requestSingleInstanceLock()) { app.quit(); }
else {
  app.whenReady().then(async () => {
    const ok = await startBackend();
    if (!ok) {
      dialog.showErrorBox("Local backend did not start",
        "The app's local service failed to start.\n\n" + (backendLog || "No output.") +
        "\n\nChecks: another program using the port, antivirus blocking kh-server, or (dev) a missing .venv. See README > Troubleshooting.");
      app.quit(); return;
    }
    lockDownSession();
    await createWindow();
    app.on("activate", () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
  });
  app.on("before-quit", stopBackend);
  app.on("window-all-closed", () => { stopBackend(); app.quit(); });
}