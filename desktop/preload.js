const { contextBridge, ipcRenderer } = require("electron");
const cfg = ipcRenderer.sendSync("kh-config");
contextBridge.exposeInMainWorld("desktopApp", {
  isDesktop: true,
  platform: cfg.platform,
  token: cfg.token,
  apiBase: cfg.apiBase,
  pickFolder: () => ipcRenderer.invoke("pick-folder"),
  openPath: (p) => ipcRenderer.invoke("open-path", p),
  reveal: (p) => ipcRenderer.invoke("reveal", p),
});
