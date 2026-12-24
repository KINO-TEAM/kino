const { contextBridge, ipcRenderer } = require("electron");
const invoke = (op, data) => ipcRenderer.invoke("practice:" + op, data);
contextBridge.exposeInMainWorld("desk", {
  read: () => invoke("read"),
  open: (role) => invoke("open", role),
  edit: (id) => invoke("edit", id),
  save: (body) => invoke("save", body),
  dirty: () => invoke("dirty"),
  cancel: () => invoke("cancel"),
  subscribe(callback) {
    const listener = (_, change) => callback(change);
    ipcRenderer.on("changed", listener);
    return () => ipcRenderer.removeListener("changed", listener);
  },
});
