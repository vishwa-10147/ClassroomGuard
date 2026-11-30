import { desktop } from '@/services/desktop/bridge';

/** Version of this build, from package.json (injected by Vite). */
export const appVersion: string = typeof __APP_VERSION__ === 'string' ? __APP_VERSION__ : 'dev';

/** "v1.2.0" in a browser, "v1.2.0 · Desktop" in the desktop app. */
export function versionLabel(): string {
  return desktop ? `v${desktop.appVersion || appVersion} · Desktop` : `v${appVersion}`;
}
