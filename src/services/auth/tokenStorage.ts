/**
 * Where the session tokens live.
 *
 * Browser: localStorage, as before. Desktop app: the operating system's encrypted store
 * (Electron safeStorage: Keychain on macOS, DPAPI on Windows, libsecret on Linux), so the tokens
 * are not sitting in a plain file in the app profile. Both use the same accounts and the same
 * /api/v1/auth endpoints; only the storage differs.
 */
import { desktop } from '@/services/desktop/bridge';

const ACCESS = 'token';
const REFRESH = 'refresh_token';

function read(key: string): string | null {
  try {
    return desktop ? desktop.secureStorage.get(key) : localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (desktop) {
      if (value === null) desktop.secureStorage.remove(key);
      else desktop.secureStorage.set(key, value);
    } else if (value === null) {
      localStorage.removeItem(key);
    } else {
      localStorage.setItem(key, value);
    }
  } catch {
    // Storage unavailable: the session simply does not survive a restart
  }
}

export const tokenStorage = {
  getAccessToken: (): string | null => read(ACCESS),
  getRefreshToken: (): string | null => read(REFRESH),
  setTokens(accessToken: string, refreshToken: string): void {
    write(ACCESS, accessToken);
    write(REFRESH, refreshToken);
  },
  clearAccessToken: (): void => write(ACCESS, null),
  clear(): void {
    write(ACCESS, null);
    write(REFRESH, null);
  },
};
