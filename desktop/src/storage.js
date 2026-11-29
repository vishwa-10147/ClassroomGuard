// Settings and session storage for the desktop app, kept in the per-user app data folder.
const fs = require('node:fs');
const path = require('node:path');

function readJson(file, fallback) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    return fallback;
  }
}

function writeJson(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value, null, 2), { mode: 0o600 });
  fs.renameSync(tmp, file);
}

/** Non-secret settings: which server to use, start at login. */
function createConfigStore(dir) {
  const file = path.join(dir, 'config.json');
  let data = readJson(file, {});
  return {
    get: (key) => data[key],
    set(key, value) {
      data = { ...data, [key]: value };
      writeJson(file, data);
    },
  };
}

/**
 * Session tokens, encrypted by the operating system (Keychain / DPAPI / libsecret) through
 * Electron's safeStorage. If the OS offers no encryption (some Linux desktops without a keyring),
 * tokens are kept in memory only: the user signs in again after restarting the app rather than
 * having tokens written to disk in the clear.
 */
function createSecureStore(dir, safeStorage) {
  const file = path.join(dir, 'session.json');
  const memory = new Map();
  const encrypted = () => safeStorage.isEncryptionAvailable();

  return {
    persistent: encrypted,
    get(key) {
      if (!encrypted()) return memory.get(key) ?? null;
      const value = readJson(file, {})[key];
      if (typeof value !== 'string') return null;
      try {
        return safeStorage.decryptString(Buffer.from(value, 'base64'));
      } catch {
        return null;
      }
    },
    set(key, value) {
      if (!encrypted()) {
        memory.set(key, value);
        return;
      }
      const data = readJson(file, {});
      data[key] = safeStorage.encryptString(String(value)).toString('base64');
      writeJson(file, data);
    },
    remove(key) {
      memory.delete(key);
      const data = readJson(file, {});
      if (key in data) {
        delete data[key];
        writeJson(file, data);
      }
    },
    clear() {
      memory.clear();
      writeJson(file, {});
    },
  };
}

module.exports = { createConfigStore, createSecureStore };
