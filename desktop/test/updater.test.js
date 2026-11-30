// The updater with Electron and electron-updater replaced by fakes, so the whole flow
// (update found -> click -> download progress -> install and restart) runs without a release.
const test = require('node:test');
const assert = require('node:assert/strict');
const Module = require('node:module');
const { EventEmitter } = require('node:events');

function loadUpdater(t, { packaged = true } = {}) {
  const fakeUpdater = new EventEmitter();
  fakeUpdater.checks = 0;
  fakeUpdater.downloads = 0;
  fakeUpdater.installs = [];
  fakeUpdater.checkForUpdates = () => { fakeUpdater.checks += 1; return Promise.resolve(); };
  fakeUpdater.downloadUpdate = () => { fakeUpdater.downloads += 1; return Promise.resolve(); };
  fakeUpdater.quitAndInstall = (silent, runAfter) => fakeUpdater.installs.push({ silent, runAfter });
  const fakes = {
    electron: { app: { isPackaged: packaged, getVersion: () => '1.2.0' } },
    'electron-updater': { autoUpdater: fakeUpdater },
  };
  const originalLoad = Module._load;
  Module._load = function load(request, ...rest) {
    return request in fakes ? fakes[request] : originalLoad.call(this, request, ...rest);
  };
  // electron-updater is required lazily, so keep the fakes in place until the test ends
  t.after(() => { Module._load = originalLoad; });
  const path = require.resolve('../src/updater');
  delete require.cache[path];
  return { ...require('../src/updater'), fakeUpdater };
}

test('nothing is downloaded until the user clicks; the click installs and restarts', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  const { createUpdater, fakeUpdater } = loadUpdater(t);
  const states = [];
  const updater = createUpdater({ onStateChange: (s) => states.push(s) });

  assert.equal(fakeUpdater.autoDownload, false);
  assert.equal(fakeUpdater.autoInstallOnAppQuit, false);
  t.mock.timers.tick(10 * 1000);
  assert.equal(fakeUpdater.checks, 1, 'checks shortly after start');

  fakeUpdater.emit('update-available', { version: '1.2.1' });
  assert.deepEqual(updater.getState(), { currentVersion: '1.2.0', status: 'available', version: '1.2.1' });
  assert.equal(fakeUpdater.downloads, 0, 'no download before the click');

  updater.download();
  assert.equal(fakeUpdater.downloads, 1);
  assert.equal(updater.getState().status, 'downloading');
  fakeUpdater.emit('download-progress', { percent: 42.4 });
  assert.equal(updater.getState().percent, 42);

  fakeUpdater.emit('update-downloaded', { version: '1.2.1' });
  assert.equal(updater.getState().status, 'installing');
  assert.deepEqual(fakeUpdater.installs, [], 'waits a moment so the window can show "Installing"');
  t.mock.timers.tick(1500);
  assert.deepEqual(fakeUpdater.installs, [{ silent: true, runAfter: true }], 'silent install, then reopen the app');
  assert.deepEqual(states.map((s) => s.status), ['available', 'downloading', 'downloading', 'installing']);

  t.mock.timers.tick(4 * 60 * 60 * 1000);
  assert.equal(fakeUpdater.checks, 2, 'checks again every 4 hours');
});

test('a failed download can be retried', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  const { createUpdater, fakeUpdater } = loadUpdater(t);
  const updater = createUpdater({ onStateChange: () => undefined });
  fakeUpdater.emit('update-available', { version: '1.2.1' });
  updater.download();
  fakeUpdater.emit('error', new Error('network'));
  assert.equal(updater.getState().status, 'error');
  updater.download();
  assert.equal(fakeUpdater.downloads, 2);
  assert.equal(updater.getState().status, 'downloading');
});

test('errors while merely checking (offline, no release yet) are not shown', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  const { createUpdater, fakeUpdater } = loadUpdater(t);
  const updater = createUpdater({ onStateChange: () => undefined });
  fakeUpdater.emit('error', new Error('offline'));
  assert.equal(updater.getState().status, 'idle');
});

test('a second click while downloading does nothing', (t) => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  const { createUpdater, fakeUpdater } = loadUpdater(t);
  const updater = createUpdater({ onStateChange: () => undefined });
  fakeUpdater.emit('update-available', { version: '1.2.1' });
  updater.download();
  updater.download();
  assert.equal(fakeUpdater.downloads, 1);
});

test('running from source (npm start) never updates', (t) => {
  const { createUpdater, fakeUpdater } = loadUpdater(t, { packaged: false });
  const updater = createUpdater({ onStateChange: () => undefined });
  updater.download();
  assert.equal(fakeUpdater.downloads, 0);
  assert.equal(updater.getState().status, 'idle');
});
