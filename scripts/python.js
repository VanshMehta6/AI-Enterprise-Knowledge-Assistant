const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..");
const win = process.platform === "win32";
const venv = win ? path.join(root, ".venv", "Scripts", "python.exe") : path.join(root, ".venv", "bin", "python");
module.exports = { root, python: fs.existsSync(venv) ? venv : (win ? "python" : "python3") };
