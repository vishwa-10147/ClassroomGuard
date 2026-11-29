// Automatic updates from the repository's GitHub Releases.
//
// When a new version is tagged and the "Desktop release" workflow publishes it, installed apps
// find it within a few hours (and at every start), download it in the background and install it
// the next time the app restarts. They never restart on their own: an exam may be running.
const { app, Notification } = require('electron');

const CHECK_EVERY_MS = 4 * 60 * 60 * 1000;

function setupAutoUpdates({ onStateChange, icon }) {
  // Only installed builds update; `npm start` from source does not
  if (!app.isPackaged) return { installNow: () => undefined };

  let autoUpdater;
  try {
    ({ autoUpdater } = require('electron-updater'));
  } catch {
    return { installNow: () => undefined };
  }

  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.logger = null;

  autoUpdater.on('update-downloaded', (info) => {
    onStateChange({ ready: true, version: info.version });
    if (Notification.isSupported()) {
      new Notification({
        title: `ClassroomGuard ${info.version} is ready`,
        body: 'It will be installed the next time the app restarts. Use the tray menu to restart now.',
        icon,
      }).show();
    }
  });
  // No release yet, no network, rate limit: try again at the next check
  autoUpdater.on('error', () => undefined);

  const check = () => autoUpdater.checkForUpdates().catch(() => undefined);
  setTimeout(check, 15 * 1000);
  setInterval(check, CHECK_EVERY_MS);

  return {
    installNow: () => autoUpdater.quitAndInstall(false, true),
  };
}

module.exports = { setupAutoUpdates };
