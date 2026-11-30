/**
 * The desktop app (desktop/ folder, Electron) exposes `window.classroomguard` from its preload
 * script. In a normal browser it is undefined and every helper here is a no-op, so the same
 * React build runs unchanged in both.
 */

export interface DesktopAlertNotice {
  id: string;
  title: string;
  body: string;
  severity?: string;
}

export interface DesktopUpdateState {
  status: 'idle' | 'available' | 'downloading' | 'installing' | 'error';
  currentVersion?: string;
  /** The new version, when one is available */
  version?: string;
  /** Download progress, 0-100 */
  percent?: number;
  message?: string;
}

export interface DesktopBridge {
  isDesktop: true;
  platform: string;
  /** Version of the installed desktop app (updates itself from GitHub Releases) */
  appVersion: string;
  /** e.g. "https://classroomguard.college.edu" (no trailing slash) */
  serverUrl: string;
  secureStorage: {
    get(key: string): string | null;
    set(key: string, value: string): void;
    remove(key: string): void;
  };
  notifyAlert(notice: DesktopAlertNotice): void;
  setUnreadCount(count: number): void;
  /** Called with an app path such as "/alerts" when a notification or tray item is clicked */
  onNavigate(callback: (path: string) => void): () => void;
  openServerSettings(): void;
  /** Updates from GitHub Releases: download() installs the new version and restarts the app */
  update?: {
    getState(): DesktopUpdateState;
    download(): void;
    onChange(callback: (state: DesktopUpdateState) => void): () => void;
  };
}

declare global {
  interface Window {
    classroomguard?: DesktopBridge;
  }
}

export const desktop: DesktopBridge | undefined =
  typeof window !== 'undefined' && window.classroomguard?.isDesktop ? window.classroomguard : undefined;

export const isDesktop = desktop !== undefined;

/** WebSocket URL for live alerts: the page's own host in a browser, the chosen server on desktop. */
export function liveSocketUrl(token: string): string {
  const query = `?token=${encodeURIComponent(token)}`;
  if (desktop) {
    return `${desktop.serverUrl.replace(/^http/, 'ws')}/ws${query}`;
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws${query}`;
}
