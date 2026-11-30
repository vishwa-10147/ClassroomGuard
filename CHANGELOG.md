# Changelog

All notable changes to ClassroomGuard are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.2.7] - 2026-11-30

### Changed

- **Dependency updates** (Dependabot): Recharts 3, axios 1.21, Playwright 1.65 and other web
  packages; nginx 1.31 in the web image; GitHub Actions; minimum versions in
  `ai/requirements.txt` (SciPy 1.18.1, PyYAML 6.0.4, Flask 3.1.3, eventlet 0.41.3). Web lint,
  types, unit tests and build pass, and the browser end-to-end suite passes in CI.

### Fixed

- `/health`, `/health/ready` and `/health/detailed` reported version `1.0.0`; they now report
  the running version.
- **Web image back on Node 22.** A Dependabot update had moved the `Dockerfile` build to Node 26,
  a version the project does not support or test (`.nvmrc`, `package.json` and CI use 22).
- **Mobile app installs and matches Expo SDK 57 again.** Dependabot had moved `expo-router` to 58
  and React Native to 0.88 while Expo is SDK 57, and the lock file could not be installed at all
  (`react-dom` 19.3.1 against React 19.2.3, already the case in 1.2.6). All Expo packages are
  aligned with `npx expo install --fix`, `react-dom` and the Reanimated/Worklets versions are
  pinned to the SDK, the missing `expo-font` (needed by the icons) is added and the obsolete
  `newArchEnabled` setting is removed. `expo-doctor` passes all 21 checks.
- **Dependabot** no longer proposes Expo-managed mobile packages one by one (upgrade them with
  `npx expo install --fix`), major Node image updates, or minor/major Python image updates.

### Documentation

- `docs/` brought up to date with 1.2.4–1.2.6: DVR/NVR and VGA capture-card cameras
  (on-premise guide, troubleshooting), the new sign-in error messages, the release script,
  Dependabot and the dependency audit, and the universal macOS build (including the project
  report, `Documentation_ClassroomGuard.docx` and `.pdf`).
- Test results re-run at 1.2.6 and updated in the README and the project report: backend 180,
  AI rules 20, web unit 15, desktop 13, release script 5 and browser end-to-end 12, all passing.
- Every guide checked against the code. Corrected: AWS camera capacity, pose model size per
  configuration, `/docs` availability in staging, `TZ` and `POSTGRES_PORT` settings, webhook
  private-network option, the service-token variable for backend tests, the `/healthz`
  response, the `ai-recordings` service, the desktop installer name and stale version examples.

## [1.2.6] - 2026-11-30

### Documentation

- **Connecting VGA cameras** (`SETUP.md`, section 3.3): how to use cameras behind a DVR/NVR
  through its built-in RTSP streams (Hikvision, Dahua and CP Plus URLs), and how to bring a
  camera that only has a VGA output into ClassroomGuard with a USB capture card, MediaMTX and
  ffmpeg.

## [1.2.5] - 2026-11-30

### Security

- **Backend dependencies updated to fix known vulnerabilities:** FastAPI 0.165 with Starlette
  1.10 (request handling), python-multipart 0.0.34 (uploads), python-dotenv 1.2.4 and
  OpenTelemetry 1.45.2. `pip-audit` now reports no known vulnerabilities in
  `backend/requirements.txt`. All 180 backend tests pass on the new versions.
- **Sign-in tokens use PyJWT** instead of the unmaintained `python-jose`, which had unfixed
  advisories in its dependencies (`ecdsa`, `pyasn1`). Tokens keep the same format, so signed-in
  users stay signed in.
- **Web app:** `follow-redirects` (used by axios) updated to 1.16.3 for a high-severity advisory.

### Added

- **One-command releases:** `npm run release -- X.Y.Z --push` sets the version in every file,
  turns this "Unreleased" section into the release notes, commits, tags and pushes
  (`scripts/release.mjs`, with tests).
- **Dependabot** (`.github/dependabot.yml`) for npm, pip, Docker and GitHub Actions, and a CI
  `dependency-audit` job that fails on known high or critical vulnerabilities in shipped packages.
- **Intel Macs:** the macOS app is now a universal build that runs on Apple silicon and Intel.

### Changed

- GitHub Actions upgraded to their Node 24 versions (checkout, setup-node and setup-python v6,
  upload-artifact v6, download-artifact v7), which removes the Node 20 deprecation warnings.

### Known issues

- React Router 6 has two moderate advisories (open redirect via a backslash in links, and an
  SSR-only issue that does not apply here); the fix needs React Router 7 and is planned
  separately. The Vite development server (not used in production) has advisories fixed in
  Vite 8.

## [1.2.4] - 2026-11-30

### Fixed

- **Sign-in error messages:** the login screen said "Invalid email or password" for every failure,
  including when the server was not running. It now says when the server cannot be reached (and
  which address the desktop app is using), when an account is disabled and when there were too
  many attempts.
- **Desktop release workflow:** the Linux `.deb` needs a maintainer address (set in
  `desktop/package.json`), and the three platform builds no longer publish at the same time.
  Each platform builds, then one job creates the GitHub Release with every installer and update
  file, using this changelog section as the release notes. A failure on one platform no longer
  stops the others from being released.
- **CI:** the AI rules tests import `ai/recording_worker.py`, which needs `requests` and
  `PyYAML`; CI now installs them (the suite has 20 tests).

## [1.2.3] - 2026-11-30

### Changed

- **Desktop updates are installed on request.** When a new version is published, a download icon
  appears in the desktop app's top bar (and *Download and install update* in the tray menu). One
  click downloads the update with a progress indicator, installs it silently and restarts the
  app on the new version. Nothing is downloaded before that click, so an exam in progress is
  never interrupted.

### Fixed

- Releases v1.2.1 and v1.2.2 were tagged without changing the version in `package.json`,
  `desktop/package.json` and `backend/app/main.py`, so the release workflow refused them and the
  installer still said 1.2.0. This release sets the version in all three.

## [1.2.0] - 2026-11-29

### Security

- Organisations were not kept apart everywhere. Reports and exports, evidence images, audit logs,
  compliance records (data requests, consents, audit trail, data summary) and the organisation
  endpoints now return and change only the caller's own organisation. Admins can no longer
  change their organisation's plan, limits or active state; that is for super admins.
- Live-alert broadcasts (`POST /api/v1/ws/broadcast`) reach only the caller's organisation; the
  AI service must name one. A broadcast without an organisation is dropped.
- `POST /api/v1/ai/heartbeat` accepts only the AI service token.
- Camera stream URLs: usernames and passwords are masked in API responses and audit entries,
  and only `rtsp`, `rtsps`, `http` and `https` addresses that are not loopback, link-local
  (cloud metadata) or reserved are accepted and opened.
- `?token=` is accepted only on media routes (recording files, camera streams, uploaded videos);
  nginx no longer logs query strings.
- Login takes the same time for unknown and known emails; audit entries record the client
  address from the trusted proxy, not the client-supplied `X-Forwarded-For`, and now carry the
  organisation.

### Added

- **Desktop app** (`desktop/`, Electron) for Windows, macOS and Linux: the same web app and
  accounts, with native pop-up alerts, a tray icon with the unread count, start at login, and
  sign-in tokens stored encrypted by the operating system. The server accepts its live-alert
  connection through `DESKTOP_APP_ORIGIN` (default `app://classroomguard`).
- **Automatic desktop updates:** pushing a `v*` tag builds the installers on Windows, macOS and
  Linux (`.github/workflows/desktop-release.yml`) and publishes them as a GitHub Release;
  installed apps show a download icon in the top bar, and one click downloads the update,
  installs it and restarts the app on the new version.
- `INSTALL.md`: every installation on one page (college server, Windows, Ubuntu, desktop app,
  releases).
- `backend/tests/test_tenant_isolation.py`: checks that one organisation never sees or changes
  another's data.

### Changed

- `GET /api/v1/status` requires sign-in.
- `POST /api/v1/uploads/video` is retired (410); upload with `POST /api/v1/recordings`.
- Periodic AI frames are listed only on single-organisation installs (or to super admins), as
  they carry no organisation.
- Emails and camera IDs are checked for uniqueness across the install, matching the database;
  a clash is a 409 instead of a server error.

## [1.1.0] - 2026-10-19

### Security

- Incidents were not scoped to an organisation: staff of one organisation could list, read,
  change and delete another's. Every incident route now checks the organisation, as do
  recordings and uploaded video files.
- Incident notes are added with `POST /api/v1/incidents/{id}/notes`; the author and time come
  from the session. `PATCH` can no longer replace the notes.

### Added

- **Recording analysis:** `POST /api/v1/recordings` uploads footage for a camera and queues it.
  The new `ai-recordings` worker (`ai/recording_worker.py`, in both Compose files) analyses it
  with the live pipeline, timed by the video. Detections become events linked to the recording
  with their time in the video; they raise no live alert. Progress is shown live, and staff can
  cancel, re-run, download and delete recordings.
- **Seat and ignore zones** per camera, drawn on the Cameras page. Detections in a seat zone carry
  the seat; ignore zones (invigilator desk, aisles) are never flagged.
- **Incidents:** create from scratch or escalate an alert (`alertId` attaches its room, camera and
  detection); notes, reassignment (`GET /api/v1/incidents/assignees`), escalation, dismiss,
  reopen; search and filters. The evidence panel shows the attached detections.
- **Events:** search (`q`), `source=live|recording` and `recording_id` filters.
- `recordings:write` permission (admin, security) for uploading and running analysis. System
  roles are synced with the code on startup.
- `WEBHOOK_ALLOWED_NETWORKS` lets webhooks reach a receiver on the campus LAN.
- Mobile: `EAS_PROJECT_ID` sets the Expo project for push notifications at build time
  (`mobile/app.config.js`).

### Fixed

- Buttons that did nothing: Create Incident, incident Add Note / Resolve / Reassign / Escalate,
  incident and event search and filters, alert Investigate, recording Upload / Download / Delete,
  the camera settings icon on Live Monitoring and "View all" in notifications.
- The AI de-duplication windows treated "never alerted" as time 0, which would have suppressed
  every alert in the first minutes of a recording.
- The incident page showed a placeholder evidence image ("Seat D4") instead of real evidence.
- The Alerts tab count only counted the alerts on the current tab.
- `text-cg-text-muted`, used across the web app, was not defined.
- Incidents, Events, Alerts and the incident page now use the app's theme colours.
- Dashboard "today" figures count live-camera detections only.

### Migration

- `b7c1d2e3f4a5`: `detection_events.recording_id` and `cameras.zones`. Applied automatically
  when the API container starts (`python -m backend.scripts.migrate` outside Docker).

## [1.0.1] - 2026-10-19

### Added

- `GET /api/v1/dashboard/stats` (`alerts:read`): camera, classroom and alert counts for the
  caller's organisation.
- Optional error tracking and tracing: the API initialises Sentry when `SENTRY_DSN` is set and
  OpenTelemetry (OTLP export) when `ENABLE_TRACING=true`. Nothing changes when they are unset.

### Fixed

- Mobile Dashboard tab: it called `/api/v1/dashboard/stats`, which did not exist, so its
  counters never loaded. The Users counter is replaced by Alerts Today, so roles without
  `users:read` see no user counts.

## [1.0.0] - 2026-10-16

First production release, intended for a supervised pilot in college exam halls.

### Added

- **Exam-hall detector:** YOLO26s fine-tuned for mobile phones and calculators, with per-class
  thresholds chosen on validation data and evaluation on held-out and unseen CCTV footage.
- **Cheating rules:** each object is assigned to a tracked person, with in-hand (HIGH) and
  at-desk (MEDIUM) severity, time-based confirmation, a 2-minute de-duplication window and a
  switchable calculator rule.
- **Real-time alerts:** detections create alerts that appear at once in the web app over
  WebSocket, with mobile push notifications and webhooks (Slack, Microsoft Teams, custom).
- **Status reporting:** AI engine heartbeats with per-camera status and frame rate. Cameras are
  marked offline automatically.
- **Web app on live data:** dashboard, live monitoring, classrooms, cameras, detection events
  with evidence frames, alerts, incidents, reports (CSV and PDF), users, roles, audit log and
  system settings.
- **On-premise deployment:** one-command installer, HTTPS through Caddy (internal CA, college
  certificate or Let's Encrypt), backup, restore and update scripts.
- **AWS deployment:** EC2, RDS, ElastiCache, ECR and ALB, with a GitHub Actions deploy workflow.
- **Accounts:** email password reset with single-use links; rotating refresh tokens.
- **Compliance:** nightly evidence retention, consent records, personal-data export and erasure
  endpoints.
- **Real-time scaling:** WebSocket broadcasts over Redis pub/sub, scoped to the organisation.
- **Tooling:** ESLint for the web app; Node.js 22 and Python 3.12 pinned in `.nvmrc` and
  `.python-version`.
- **Tests:** backend API (122), AI rules (11), web unit (4) and Playwright end-to-end (7),
  including a live AI-detection test.
- **Documentation:** README, setup guide, architecture, configuration, API reference,
  deployment guides, troubleshooting, contributing and security policy.

### Security

- Public sign-up disabled by default (`ALLOW_SELF_REGISTRATION`).
- Removed a two-factor stub that accepted a fixed code.
- Push-token registration requires a signed-in user.
- Redis requires a password. Grafana requires an admin password.
- Production and staging refuse weak `JWT_SECRET` and `AI_SERVICE_TOKEN` values and localhost
  origins.
- WebSocket connections require an active user and an allowed `Origin`.
- CORS no longer allows credentials, and allowed headers are explicit.
- Upload file names are checked for path traversal, and invalid byte ranges return `416`.
- Webhook URLs to private, loopback and link-local networks are rejected.
- Refresh tokens stop working for disabled users.

### Changed

- `/healthz` and the backend container health check use the readiness endpoint, which returns
  `503` when PostgreSQL or Redis is unavailable.
- Token lifetimes follow `ACCESS_TOKEN_EXPIRE_MINUTES` and `refresh_token_expire_days`.
- CI runs on Python 3.12 and Node.js 22, matching the container images.

### Known limitations

See [README → Known limitations](README.md#known-limitations).

[1.0.1]: https://github.com/vishwa-10147/ClassroomGuard/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/vishwa-10147/ClassroomGuard/releases/tag/v1.0.0
