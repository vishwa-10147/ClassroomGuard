// ClassroomGuard desktop app (Electron main process).
//
// The window shows the same React app as the website, served from the app's own app:// origin.
// Calls to /api/* are forwarded to the ClassroomGuard server the user chose, so the desktop app
// and the website use the same accounts, the same login and the same data. Live alerts arrive
// over the same WebSocket and are also shown as native notifications and in the system tray.
const fs = require('node:fs');
const path = require('node:path');
const {
  app,
  BrowserWindow,
  Menu,
  Notification,
  Tray,
  ipcMain,
  nativeImage,
  net,
  protocol,
  safeStorage,
  session,
  shell,
} = require('electron');
const { createConfigStore, createSecureStore } = require('./storage');
const { createUpdater } = require('./updater');
const {
  APP_HOST,
  APP_ORIGIN,
  apiTarget,
  contentSecurityPolicy,
  forwardHeaders,
  isApiPath,
  mimeType,
  normaliseServerUrl,
  staticFile,
} = require('./proxy');

const APP_ID = 'dev.classroomguard.desktop';
const WEB_ROOT = path.join(__dirname, '..', 'web');
const ASSETS = path.join(__dirname, '..', 'assets');
const TOKEN_KEYS = new Set(['token', 'refresh_token']);
const startHidden = process.argv.includes('--hidden');

protocol.registerSchemesAsPrivileged([
  {
    scheme: 'app',
    privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true, corsEnabled: true, codeCache: true },
  },
]);

if (!app.requestSingleInstanceLock()) {
  app.quit();
}

let config;
let secure;
let mainWindow = null;
let setupWindow = null;
let tray = null;
let quitting = false;
let unreadCount = 0;
let toldAboutTray = false;
let updateState = { status: 'idle' };
let updater = { getState: () => updateState, download: () => undefined, check: () => undefined };
const liveNotifications = new Set(); // keep references so Windows does not drop click handlers

const serverUrl = () => config.get('serverUrl');

// ---------------------------------------------------------------- app:// protocol

async function handleAppRequest(request) {
  const url = new URL(request.url);
  if (url.host !== APP_HOST) return new Response('Not found', { status: 404 });

  if (isApiPath(url.pathname)) {
    const server = serverUrl();
    if (!server) return new Response('No server configured', { status: 503 });
    const method = request.method.toUpperCase();
    try {
      return await net.fetch(apiTarget(server, request.url), {
        method,
        headers: forwardHeaders(request.headers),
        body: method === 'GET' || method === 'HEAD' ? undefined : request.body,
        duplex: 'half',
      });
    } catch {
      return new Response(JSON.stringify({ detail: 'Cannot reach the ClassroomGuard server' }), {
        status: 502,
        headers: { 'content-type': 'application/json' },
      });
    }
  }

  const file = staticFile(WEB_ROOT, url.pathname, (p) => fs.existsSync(p) && fs.statSync(p).isFile());
  let body;
  try {
    body = await fs.promises.readFile(file);
  } catch {
    return new Response('The app files are missing. Run "npm run build:web" in the desktop folder.', { status: 500 });
  }
  const headers = {
    'content-type': mimeType(file),
    'x-content-type-options': 'nosniff',
    'referrer-policy': 'no-referrer',
  };
  if (file.endsWith('.html')) {
    headers['content-security-policy'] = contentSecurityPolicy(serverUrl() || 'https://invalid.local');
    headers['cache-control'] = 'no-cache';
  }
  return new Response(body, { status: 200, headers });
}

// ---------------------------------------------------------------- windows

function lockDown(contents, allowedPrefix) {
  // Only our own pages may load in our windows; web links open in the normal browser
  contents.on('will-navigate', (event, target) => {
    if (target.startsWith(allowedPrefix)) return;
    event.preventDefault();
    if (/^https?:\/\//i.test(target)) shell.openExternal(target);
  });
  contents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
}

function windowIcon() {
  return nativeImage.createFromPath(path.join(ASSETS, 'icon.png'));
}

function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 680,
    show: false,
    title: 'ClassroomGuard',
    backgroundColor: '#0A0E14',
    autoHideMenuBar: true,
    icon: windowIcon(),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
    },
  });
  lockDown(mainWindow.webContents, `${APP_ORIGIN}/`);
  mainWindow.once('ready-to-show', () => {
    if (!startHidden) mainWindow.show();
  });
  mainWindow.on('close', (event) => {
    if (quitting) return;
    // Keep running in the tray so alerts still arrive
    event.preventDefault();
    mainWindow.hide();
    if (!toldAboutTray && Notification.isSupported()) {
      toldAboutTray = true;
      new Notification({
        title: 'ClassroomGuard is still running',
        body: 'Alerts will keep arriving. Use the tray icon to open the app or quit.',
        icon: windowIcon(),
      }).show();
    }
  });
  mainWindow.on('closed', () => {
    mainWindow = null;
  });
  mainWindow.loadURL(`${APP_ORIGIN}/`);
}

function showMain(pathToOpen) {
  if (!serverUrl()) return openSetup();
  if (!mainWindow) createMainWindow();
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
  if (pathToOpen) mainWindow.webContents.send('cg:navigate', pathToOpen);
}

function openSetup() {
  if (setupWindow) {
    setupWindow.focus();
    return;
  }
  setupWindow = new BrowserWindow({
    width: 520,
    height: 560,
    resizable: false,
    title: 'Connect to ClassroomGuard',
    backgroundColor: '#0A0E14',
    autoHideMenuBar: true,
    icon: windowIcon(),
    webPreferences: {
      preload: path.join(__dirname, 'setup-preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
    },
  });
  lockDown(setupWindow.webContents, 'file://');
  setupWindow.on('closed', () => {
    setupWindow = null;
    if (!serverUrl() && !mainWindow) app.quit();
  });
  setupWindow.loadFile(path.join(__dirname, 'setup.html'));
}

// ---------------------------------------------------------------- tray, badge, notifications

function trayImage() {
  const name = unreadCount > 0 ? 'tray-alert.png' : 'tray.png';
  return nativeImage.createFromPath(path.join(ASSETS, name));
}

function updateTray() {
  if (!tray) return;
  const label = unreadCount === 1 ? '1 unread alert' : `${unreadCount} unread alerts`;
  tray.setImage(trayImage());
  tray.setToolTip(`ClassroomGuard — ${label}`);
  const loginSupported = process.platform === 'win32' || process.platform === 'darwin';
  const template = [
    { label: `ClassroomGuard — ${label}`, enabled: false },
    { type: 'separator' },
    { label: 'Open ClassroomGuard', click: () => showMain() },
    { label: 'Open alerts', click: () => showMain('/alerts') },
    { type: 'separator' },
    ...(loginSupported
      ? [{
          label: 'Start when I log in',
          type: 'checkbox',
          checked: app.getLoginItemSettings().openAtLogin,
          click: (item) => {
            app.setLoginItemSettings({ openAtLogin: item.checked, args: ['--hidden'] });
            updateTray();
          },
        }]
      : []),
    { label: serverUrl() ? `Server: ${serverUrl()}` : 'No server set', enabled: false },
    { label: 'Change server…', click: () => openSetup() },
    { type: 'separator' },
    ...updateMenuItems(),
    { label: 'Quit ClassroomGuard', click: () => { quitting = true; app.quit(); } },
  ];
  tray.setContextMenu(Menu.buildFromTemplate(template));
  if (process.platform === 'darwin' || process.platform === 'linux') app.setBadgeCount(unreadCount);
}

function updateMenuItems() {
  const version = `Version ${app.getVersion()}`;
  switch (updateState.status) {
    case 'available':
    case 'error':
      return [
        { label: version, enabled: false },
        { label: `Download and install update ${updateState.version}`, click: () => startUpdate() },
        { type: 'separator' },
      ];
    case 'downloading':
      return [{ label: `Downloading update ${updateState.version}… ${updateState.percent || 0}%`, enabled: false }, { type: 'separator' }];
    case 'installing':
      return [{ label: `Installing update ${updateState.version}…`, enabled: false }, { type: 'separator' }];
    default:
      return [{ label: version, enabled: false }, { type: 'separator' }];
  }
}

function startUpdate() {
  updater.download();
}

function onUpdateState(state) {
  const previous = updateState.status;
  updateState = state;
  if (state.status === 'installing') quitting = true; // let the windows close for the installer
  if (mainWindow) mainWindow.webContents.send('cg:update-state', state);
  // Refresh the tray when the state changes, and every 10% while downloading
  if (previous !== state.status || state.status !== 'downloading' || (state.percent || 0) % 10 === 0) updateTray();
  if (state.status === 'available' && previous !== 'available' && Notification.isSupported()) {
    const notice = new Notification({
      title: `ClassroomGuard ${state.version} is available`,
      body: 'Click the download icon in the top bar (or the tray menu) to install it.',
      icon: windowIcon(),
    });
    notice.on('click', () => showMain());
    notice.show();
  }
}

const SEVERITY_LABELS = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low' };

function notifyAlert(notice) {
  if (!Notification.isSupported()) return;
  const severity = String(notice.severity || '').toLowerCase();
  const prefix = SEVERITY_LABELS[severity] ? `${SEVERITY_LABELS[severity]} alert` : 'Alert';
  const notification = new Notification({
    title: `${prefix}: ${String(notice.title || '').slice(0, 120)}`,
    body: String(notice.body || '').slice(0, 300),
    urgency: severity === 'critical' || severity === 'high' ? 'critical' : 'normal',
    timeoutType: severity === 'critical' ? 'never' : 'default',
    icon: windowIcon(),
  });
  liveNotifications.add(notification);
  const forget = () => liveNotifications.delete(notification);
  notification.on('click', () => {
    forget();
    showMain('/alerts');
  });
  notification.on('close', forget);
  notification.show();
  if (mainWindow && !mainWindow.isFocused()) mainWindow.flashFrame(true);
}

// ---------------------------------------------------------------- IPC

function fromApp(event) {
  return Boolean(event.senderFrame && event.senderFrame.url.startsWith(`${APP_ORIGIN}/`));
}

function fromSetup(event) {
  return Boolean(setupWindow && event.sender === setupWindow.webContents);
}

function registerIpc() {
  ipcMain.on('cg:config', (event) => {
    event.returnValue = fromApp(event)
      ? {
          serverUrl: serverUrl() || '',
          platform: process.platform,
          appVersion: app.getVersion(),
          persistentSession: secure.persistent(),
        }
      : null;
  });
  ipcMain.on('cg:secure-get', (event, key) => {
    event.returnValue = fromApp(event) && TOKEN_KEYS.has(key) ? secure.get(key) : null;
  });
  ipcMain.on('cg:secure-set', (event, key, value) => {
    if (fromApp(event) && TOKEN_KEYS.has(key) && typeof value === 'string' && value.length < 8192) {
      secure.set(key, value);
    }
    event.returnValue = true;
  });
  ipcMain.on('cg:secure-remove', (event, key) => {
    if (fromApp(event) && TOKEN_KEYS.has(key)) secure.remove(key);
    event.returnValue = true;
  });
  ipcMain.on('cg:notify', (event, notice) => {
    if (fromApp(event) && notice && typeof notice === 'object') notifyAlert(notice);
  });
  ipcMain.on('cg:unread', (event, count) => {
    if (!fromApp(event)) return;
    const next = Number.isFinite(count) ? Math.max(0, Math.floor(count)) : 0;
    if (next !== unreadCount) {
      unreadCount = next;
      updateTray();
    }
  });
  ipcMain.on('cg:open-server-settings', (event) => {
    if (fromApp(event)) openSetup();
  });
  ipcMain.on('cg:update-get', (event) => {
    event.returnValue = fromApp(event) ? updateState : null;
  });
  ipcMain.on('cg:update-download', (event) => {
    if (fromApp(event)) startUpdate();
  });

  // Setup window
  ipcMain.handle('cg-setup:current', (event) => (fromSetup(event) ? serverUrl() || '' : ''));
  ipcMain.handle('cg-setup:test', async (event, input) => {
    if (!fromSetup(event)) return { ok: false, message: 'Not allowed' };
    return testServer(input);
  });
  ipcMain.handle('cg-setup:save', async (event, input) => {
    if (!fromSetup(event)) return { ok: false, message: 'Not allowed' };
    const result = await testServer(input);
    if (!result.ok) return result;
    if (result.serverUrl !== serverUrl()) {
      // Tokens belong to the old server
      secure.clear();
      await session.defaultSession.clearStorageData({ storages: ['cachestorage', 'serviceworkers'] });
      config.set('serverUrl', result.serverUrl);
      if (mainWindow) mainWindow.loadURL(`${APP_ORIGIN}/login`);
    }
    updateTray();
    setupWindow?.close();
    showMain();
    return result;
  });
}

/** A ClassroomGuard server answers GET /api/v1/auth/me without a token with 401 and JSON. */
async function testServer(input) {
  let server;
  try {
    server = normaliseServerUrl(input);
  } catch (error) {
    return { ok: false, message: error.message };
  }
  try {
    const response = await net.fetch(`${server}/api/v1/auth/me`, {
      headers: { accept: 'application/json' },
      signal: AbortSignal.timeout(8000),
    });
    const isJson = (response.headers.get('content-type') || '').includes('application/json');
    if (response.status === 401 && isJson) {
      return {
        ok: true,
        serverUrl: server,
        warning: server.startsWith('http:')
          ? 'This server uses http://, so passwords and video travel unencrypted. Use https:// outside a trusted network.'
          : undefined,
      };
    }
    return { ok: false, message: `${server} answered, but it does not look like a ClassroomGuard server.` };
  } catch (error) {
    const reason = error && error.name === 'TimeoutError' ? 'it did not answer in time' : 'it could not be reached';
    return { ok: false, message: `Could not connect to ${server}: ${reason}. Check the address and your network.` };
  }
}

// ---------------------------------------------------------------- start-up

app.on('second-instance', () => showMain());
app.on('before-quit', () => {
  quitting = true;
});
app.on('window-all-closed', () => {
  // Stay in the tray; quitting is explicit
});
app.on('activate', () => showMain()); // macOS dock click

app.whenReady().then(() => {
  if (process.platform === 'win32') app.setAppUserModelId(APP_ID);
  const dir = app.getPath('userData');
  config = createConfigStore(dir);
  secure = createSecureStore(dir, safeStorage);

  // The app asks for no browser permissions (camera, microphone, location...)
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  session.defaultSession.setPermissionCheckHandler(() => false);

  protocol.handle('app', handleAppRequest);
  registerIpc();
  Menu.setApplicationMenu(process.platform === 'darwin' ? Menu.buildFromTemplate([
    { role: 'appMenu' }, { role: 'editMenu' }, { role: 'viewMenu' }, { role: 'windowMenu' },
  ]) : null);

  tray = new Tray(trayImage());
  tray.on('click', () => showMain());
  updateTray();

  updater = createUpdater({ onStateChange: onUpdateState });
  updateState = updater.getState();

  if (serverUrl()) {
    createMainWindow();
  } else {
    openSetup();
  }
});
