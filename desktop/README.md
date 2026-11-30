# ClassroomGuard desktop app

The desktop app shows the **same React app as the website** and talks to the **same server**, so
people sign in with the same account and see the same data in both. You can run the website and
the desktop app at the same time.

What the desktop app adds:

- **Native pop-up alerts** (with sound) when the AI raises an alert, even when the window is
  minimised or closed.
- **Tray icon** with the number of unread alerts; it turns red when something needs attention.
- **Keeps running in the tray** when the window is closed, and can **start when you log in**
  (tray menu → *Start when I log in*; Windows and macOS).
- **Sign-in tokens are stored encrypted** by the operating system (DPAPI on Windows, Keychain on
  macOS, libsecret on Linux) instead of browser storage.

## How it works

- The web app is bundled into the desktop app and served from its own `app://classroomguard`
  origin. Requests to `/api/...` are forwarded by the app to the server chosen on first run.
- Live alerts use the same WebSocket as the website. The server accepts the desktop app's origin
  through `DESKTOP_APP_ORIGIN` (default `app://classroomguard`; set it empty to refuse the app).
- The page has no Node.js access. It may only load the bundled app; links to other sites open in
  the normal browser.

## Build and run (on the machine you build for)

```bash
cd desktop
npm install
npm start           # builds the web app (repository root) and opens the desktop app
npm run dist:win    # Windows installer  -> desktop/release/ClassroomGuard-Setup-<version>.exe
npm run dist:mac    # macOS universal .dmg, Apple silicon and Intel (must be built on a Mac)
npm run dist:linux  # Linux AppImage and .deb
npm run check       # syntax checks and unit tests
```

On first run the app asks for the server address, the same one you type into the browser
(for example `https://classroomguard.college.edu`). Change it later from the tray menu →
*Change server…*; changing the server signs you out.

## Automatic updates

Installed apps check this repository's GitHub Releases at start and every 4 hours. When a new
version is out, a download icon appears in the top bar (and *Download and install update* in the
tray menu). One click downloads it with a progress indicator, installs it silently and restarts
the app on the new version. Nothing is downloaded or installed before that click, so an exam in
progress is never interrupted. The logic is in `src/updater.js` (tested in `test/updater.test.js`),
the button in `src/components/ui/UpdateButton.tsx` of the web app. Releases are built and published by
`.github/workflows/desktop-release.yml` when a `v*` tag is pushed; the tag must match the
`version` in this folder's `package.json`. See [INSTALL.md §5](../INSTALL.md#5-releasing-a-new-version-auto-update).

Auto-update works for the Windows installer and the Linux AppImage. macOS needs the app signed
with an Apple Developer ID first; the `.deb` is updated by installing the new file.

## Before giving it to a college

- **Code signing.** Unsigned builds show a Windows SmartScreen / macOS Gatekeeper warning. Add a
  code-signing certificate to electron-builder (`win.certificateFile` or the `CSC_LINK` setting;
  for macOS an Apple Developer ID and notarisation).
- **Use https://** for the server. The app warns when the address is plain http://.
