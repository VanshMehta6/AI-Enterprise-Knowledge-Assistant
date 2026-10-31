const { spawnSync } = require("child_process");
const path = require("path");
const { python, root } = require("./python");
const r = spawnSync(python, process.argv.slice(2), { cwd: root, stdio: "inherit" });
process.exit(r.status === null ? 1 : r.status);
