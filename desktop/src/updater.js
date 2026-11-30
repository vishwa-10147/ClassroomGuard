// Updates from the repository's GitHub Releases, installed when the user asks.
//
// The app checks for a new version at start and every 4 hours. When one is found it shows a
// download icon in the top bar (and an item in the tray menu). Clicking it downloads the update,
// installs it silently and restarts the app on the new version. Nothing is downloaded or
// installed without that click, so an exam in progress is never interrupted.
const { app } = require('electron');

const CHECK_EVERY_MS = 4 * 60 * 60 * 1000;

/** States sent to the window: idle | available | downloading | installing | error */
function createUpdater({ onStateChange }) {
  let state = { status: 'idle', currentVersion: app.getVersion() };
  const set = (next) => {
    state = { currentVersion: app.getVersion(), ...next };
    onStateChange(state);
  };

  // `npm start` from source cannot update itself
  if (!app.isPackaged) {
    return { getState: () => state, download: () => undefined, check: () => undefined };
  }

  let autoUpdater;
  try {
    ({ autoUpdater } = require('electron-updater'));
  } catch {
    return { getState: () => state, download: () => undefined, check: () => undefined };
  }

  autoUpdater.autoDownload = false;          // wait for the click
  autoUpdater.autoInstallOnAppQuit = false;  // install only when asked
  autoUpdater.logger = null;

  autoUpdater.on('update-available', (info) => {
    if (state.status === 'downloading' || state.status === 'installing') return;
    set({ status: 'available', version: info.version });
  });
  autoUpdater.on('update-not-available', () => {
    if (state.status === 'available' || state.status === 'error') set({ status: 'idle' });
  });
  autoUpdater.on('download-progress', (progress) => {
    set({ status: 'downloading', version: state.version, percent: Math.round(progress.percent || 0) });
  });
  autoUpdater.on('update-downloaded', (info) => {
    set({ status: 'installing', version: info.version });
    // Let the window show "Installing…" for a moment, then install silently and reopen the app
    setTimeout(() => autoUpdater.quitAndInstall(true, true), 1500);
  });
  autoUpdater.on('error', () => {
    // Offline, GitHub rate limit, no release yet: only an interrupted download is worth showing
    if (state.status === 'downloading') {
      set({ status: 'error', version: state.version, message: 'The download failed. Check the internet connection and try again.' });
    }
  });

  const check = () => autoUpdater.checkForUpdates().catch(() => undefined);
  setTimeout(check, 10 * 1000);
  setInterval(check, CHECK_EVERY_MS);

  return {
    getState: () => state,
    check,
    download() {
      if (state.status !== 'available' && state.status !== 'error') return;
      set({ status: 'downloading', version: state.version, percent: 0 });
      autoUpdater.downloadUpdate().catch(() => {
        set({ status: 'error', version: state.version, message: 'The download failed. Check the internet connection and try again.' });
      });
    },
  };
}

module.exports = { createUpdater };
