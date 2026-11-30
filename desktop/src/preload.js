// Exposes a small, fixed API to the web app as window.classroomguard (see
// src/services/desktop/bridge.ts). The page gets no Node.js or Electron access beyond this.
const { contextBridge, ipcRenderer } = require('electron');

const config = ipcRenderer.sendSync('cg:config') || { serverUrl: '', platform: '' };

contextBridge.exposeInMainWorld('classroomguard', {
  isDesktop: true,
  platform: config.platform,
  appVersion: config.appVersion || '',
  serverUrl: config.serverUrl,
  secureStorage: {
    get: (key) => ipcRenderer.sendSync('cg:secure-get', String(key)),
    set: (key, value) => {
      ipcRenderer.sendSync('cg:secure-set', String(key), String(value));
    },
    remove: (key) => {
      ipcRenderer.sendSync('cg:secure-remove', String(key));
    },
  },
  notifyAlert: (notice) => {
    ipcRenderer.send('cg:notify', {
      id: String(notice?.id ?? ''),
      title: String(notice?.title ?? ''),
      body: String(notice?.body ?? ''),
      severity: String(notice?.severity ?? ''),
    });
  },
  setUnreadCount: (count) => ipcRenderer.send('cg:unread', Number(count) || 0),
  onNavigate: (callback) => {
    const listener = (_event, path) => {
      if (typeof path === 'string' && path.startsWith('/')) callback(path);
    };
    ipcRenderer.on('cg:navigate', listener);
    return () => ipcRenderer.removeListener('cg:navigate', listener);
  },
  openServerSettings: () => ipcRenderer.send('cg:open-server-settings'),
  update: {
    getState: () => ipcRenderer.sendSync('cg:update-get') || { status: 'idle' },
    download: () => ipcRenderer.send('cg:update-download'),
    onChange: (callback) => {
      const listener = (_event, state) => {
        if (state && typeof state === 'object') callback(state);
      };
      ipcRenderer.on('cg:update-state', listener);
      return () => ipcRenderer.removeListener('cg:update-state', listener);
    },
  },
});
