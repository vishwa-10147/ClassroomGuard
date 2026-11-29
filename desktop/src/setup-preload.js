const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('setup', {
  current: () => ipcRenderer.invoke('cg-setup:current'),
  test: (url) => ipcRenderer.invoke('cg-setup:test', String(url)),
  save: (url) => ipcRenderer.invoke('cg-setup:save', String(url)),
});
