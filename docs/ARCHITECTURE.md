# Architecture

This document describes how ClassroomGuard is put together: the components, how a detection
travels from a camera to an invigilator's screen, the data model and the security model.
For installation see [SETUP.md](../SETUP.md); for the endpoint reference see [API.md](API.md).

## Components

```mermaid
flowchart TB
    subgraph edge["Campus network"]
        cams["IP cameras / NVR"]
        staff["Staff browsers"]
        phones["Mobile app"]
        desktop["Desktop app<br/>(Electron)"]
    end

    subgraph server["ClassroomGuard server (Docker Compose)"]
        caddy["caddy<br/>TLS on 443"]
        frontend["frontend<br/>nginx + React build"]
        backend["backend<br/>FastAPI + Uvicorn"]
        worker["celery-worker"]
        beat["celery-beat"]
        pg[("postgres")]
        redis[("redis")]
        storage[("storage/<br/>evidence, recordings")]
        ai["ai<br/>GPU engine (profile ai)"]
    end

    cams -->|RTSP| ai
    staff -->|HTTPS| caddy
    phones -->|HTTPS / WSS| caddy
    desktop -->|"HTTPS /api, WSS /ws"| caddy
    caddy --> frontend
    frontend -->|"/api/*, /ws"| backend
    ai -->|"POST /api/v1/events<br/>POST /api/v1/ai/heartbeat"| backend
    ai --> storage
    backend --> storage
    backend <--> pg
    backend <--> redis
    beat --> redis
    redis --> worker
    worker <--> pg
```

| Component | Source | Responsibility |
|---|---|---|
| Web app | `src/` | React single-page app. Talks only to `/api/v1` and `/ws`, through nginx |
| nginx | `nginx.conf`, `Dockerfile` | Serves the built app, proxies `/api/` and `/ws` to the backend, adds security headers, `/healthz` for load balancers |
| Caddy | `deploy/caddy/Caddyfile` | HTTPS termination on-premise (internal CA, college certificate or Let's Encrypt); redirects HTTP to HTTPS |
| API | `backend/app/` | REST API, WebSocket hub, authentication and RBAC, alert creation and fan-out, reports |
| Celery worker and beat | `backend/app/core/celery.py`, `backend/app/tasks/` | Scheduled and background jobs (see [Background jobs](#background-jobs)) |
| PostgreSQL | `postgres:16-alpine` | System of record |
| Redis | `redis:7-alpine` | Celery broker and result backend |
| AI engine | `ai/` | Reads camera streams, runs detection, pose and tracking, applies exam rules, posts detections and heartbeats |
| Mobile app | `mobile/` | Expo app for alerts and cameras, with push notifications |
| Desktop app | `desktop/` | Electron app for Windows, macOS and Linux: the web app plus native alert notifications, tray and automatic updates (see [Desktop app](#desktop-app)) |

The API is the only component with database access. The AI engine holds no state that must
survive a restart; it needs only its configuration, model files and access to the shared
`storage/` folder.

## From camera frame to alert

```mermaid
sequenceDiagram
    autonumber
    participant Cam as Camera
    participant AI as AI engine
    participant FS as storage/
    participant API as API
    participant DB as PostgreSQL
    participant UI as Browsers / mobile

    Cam->>AI: RTSP frames
    AI->>AI: detect phone/calculator, pose, track, apply rules
    AI->>FS: write annotated evidence frame
    AI->>API: POST /api/v1/events (X-Service-Token)
    API->>DB: insert detection_event
    API-->>UI: WebSocket {"type":"detection"}
    alt severity critical, high or medium
        API->>DB: insert alert
        API-->>UI: WebSocket {"type":"alert"}
        API-->>UI: Expo push to registered devices
        API->>API: dispatch webhooks (alert.created)
    end
    UI->>API: acknowledge / resolve / escalate (REST)
```

### Detection pipeline (AI engine)

| Stage | Implementation |
|---|---|
| Capture | `ai/src/camera_manager.py`: one reader per camera, RTSP reconnect, drops corrupt grey frames, measures the processing rate |
| Object detection | YOLO26s fine-tuned for `cell_phone` and `calculator` (`ai/models/exam_detector.pt`), 1280 px input, FP16 on CUDA, per-class thresholds chosen in the evaluation report and set in the config file |
| People | YOLOv8m-pose for person boxes and wrist keypoints (640 px in `config.yaml`, 960 px in `config_exam.yaml`) |
| Tracking | ByteTrack, per camera |
| Association | Each object goes to the nearest person; within reach of a wrist = *in hand* (HIGH), otherwise *at desk* (MEDIUM) |
| Confirmation | Time-based persistence: 1 s for a phone, 1.5 s for a calculator |
| De-duplication | `alerts.object_cooldown` (default 120 s) per person or desk location |
| Reporting | `ai/src/alert_system.py`: event POST with evidence path; heartbeat every 30 s with per-camera status and FPS |

Posture cues (head turn, looking down) are implemented but disabled by default. Accuracy and
training details are in [ai/README.md](../ai/README.md).

### Real-time delivery

- Clients connect to `/ws?token=<access token>`. The API accepts the connection only for an
  active user, checks the `Origin` header against `ALLOWED_ORIGINS` and `DESKTOP_APP_ORIGIN`, and
  tags the connection with the user's organisation (`backend/app/core/websocket.py`).
- Broadcasts are published on a Redis pub/sub channel, and every API process relays them to its
  own connections, so more than one API container can run behind the proxy. Without Redis
  (`USE_REDIS=false`) the API falls back to an in-process broadcast, which only works with a
  single API process.
- Every message belongs to one organisation and is delivered only to connections of that
  organisation; a broadcast without an organisation is dropped. `POST /api/v1/ws/broadcast`
  sends to the caller's own organisation (the AI service must name one).
- Rate-limit counters are kept in memory by each API process, so with several API containers the
  effective limit is multiplied by their number.
- The web app's `RealTimeProvider` turns `alert` and `detection` messages into refresh ticks.
  Pages subscribe with `useLiveRefresh`, so lists and dashboard figures refresh without a reload.

### Camera and engine health

- Each AI engine posts `/api/v1/ai/heartbeat` every 30 s with its `X-Service-Token` (staff
  tokens are refused on this route). The API updates the status, FPS and
  `ai_processing` fields of every camera listed, and records the engine for `/api/v1/status`.
- `celery-beat` runs `scheduled_mark_stale_cameras_offline` every 60 s. Cameras that have not
  reported for 120 s are marked offline.
- The web app header shows **AI Online** when at least one engine reported in the last 90 s.

## Desktop app

The desktop app (`desktop/`) is an Electron shell around the same React build as the website.

```mermaid
flowchart LR
    ui["React app<br/>app://classroomguard"] -->|"/api/* (fetch, video, images)"| main["Electron main process<br/>protocol handler"]
    main -->|"HTTPS, same path"| api["ClassroomGuard API"]
    ui -->|"WSS /ws?token=…"| api
    ui -->|"alerts, unread count<br/>(preload bridge)"| main
    main --> os["Tray, notifications,<br/>OS credential store"]
    gh["GitHub Releases"] -->|"electron-updater"| main
```

- The app is served from its own `app://classroomguard` origin. The main process forwards
  `/api/*` requests to the server chosen on first run, passing only the `Authorization`,
  `Content-Type`, `Accept`, `Range` and cache headers, so the website's CORS settings are not
  involved and the accounts are the same.
- The page runs sandboxed with context isolation and no Node.js access. A preload script exposes
  a fixed `window.classroomguard` bridge (`src/services/desktop/bridge.ts`): the server address,
  token storage, alert notifications and the unread count. The window may only show the bundled
  app; other links open in the system browser.
- Sign-in tokens are kept by `src/services/auth/tokenStorage.ts`: `localStorage` in a browser,
  Electron `safeStorage` (DPAPI, Keychain, libsecret) in the desktop app, in memory only when the
  operating system offers no encryption.
- Live alerts arrive on the same WebSocket and are also shown as native notifications; the tray
  icon shows the unread count. Closing the window keeps the app in the tray.
- `electron-updater` checks this repository's GitHub Releases at start and every 4 hours. A new
  version shows a download icon in the top bar (`UpdateButton`); clicking it downloads the update,
  installs it silently and restarts the app. Nothing is downloaded before the click. Releases are built by
  `.github/workflows/desktop-release.yml` when a `v*` tag is pushed; `npm run release -- X.Y.Z --push`
  (`scripts/release.mjs`) sets the version everywhere and pushes that tag. The macOS build is
  universal (Apple silicon and Intel).

## Background jobs

| Job | Schedule | Purpose |
|---|---|---|
| `scheduled_retention_enforcement` | Daily 02:00 | Applies the data-retention period from System Settings |
| `scheduled_cleanup_old_evidence` | Daily 03:00 | Deletes evidence frames older than the retention period |
| `scheduled_mark_stale_cameras_offline` | Every 60 s | Marks silent cameras offline |

Workers use `DB_NULL_POOL=true` so that database connections are not shared across event loops.

## Data model

```mermaid
erDiagram
    organizations ||--o{ users : has
    organizations ||--o{ classrooms : has
    classrooms ||--o{ cameras : contains
    cameras ||--o{ detection_events : produces
    classrooms ||--o{ detection_events : in
    detection_events ||--o| alerts : raises
    cameras ||--o{ alerts : from
    users ||--o{ alerts : "acknowledges / resolves"
    cameras ||--o{ incidents : relates
    users ||--o{ refresh_tokens : owns
    users ||--o{ push_tokens : registers
    users ||--o{ user_consents : gives
    webhooks ||--o{ webhook_deliveries : logs
    cameras ||--o{ recordings : records
```

Other tables: `roles` (custom role permissions), `system_settings` (key/value settings such as
the retention period), `audit_logs`, `compliance_logs` and `retention_policies`. The schema is
managed by Alembic (`backend/alembic/versions/`). The backend applies migrations when it starts.

## Security model

| Concern | Mechanism | Code |
|---|---|---|
| Staff authentication | Email and password (bcrypt), JWT access token (`ACCESS_TOKEN_EXPIRE_MINUTES`), rotating refresh token stored hashed, revoked on logout | `backend/app/api/auth.py`, `backend/app/core/security.py` |
| Authorisation | Named permissions per route; roles map to permissions | `backend/app/core/permissions.py`, `backend/app/api/dependencies.py` |
| Tenant isolation | Every query is limited to the caller's `organization_id`: alerts, events, incidents, cameras, classrooms, recordings, evidence images, reports and exports, audit logs, compliance records and the organisation itself. Plan and quota fields are for super admins only. Checked by `backend/tests/test_tenant_isolation.py` | `backend/app/api/*` |
| Camera credentials | Usernames and passwords in stream URLs are masked in responses and audit entries; only `rtsp`, `rtsps`, `http` and `https` URLs that are not loopback, link-local or reserved are accepted and opened | `backend/app/core/stream_url.py` |
| Tokens in URLs | `?token=` is accepted only on media routes that cannot send headers; nginx logs no query strings | `backend/app/api/dependencies.py`, `nginx.conf` |
| Desktop app | Sandboxed renderer, fixed preload bridge, encrypted token storage, navigation locked to the bundled app | `desktop/src/` |
| AI engine | Shared `AI_SERVICE_TOKEN` in the `X-Service-Token` header, accepted only on ingestion routes | `require_permission_or_service` |
| Account creation | Administrators create accounts; public sign-up is off unless `ALLOW_SELF_REGISTRATION=true` | `backend/app/api/users.py`, `auth.py` |
| Brute force | `slowapi` limits sign-in, forgot-password and reset to 5 per minute per client; sign-in takes the same time for unknown and known emails | `backend/app/core/rate_limit.py`, `auth.py` |
| Transport | Caddy TLS with HSTS; the API and `/metrics` are not published outside the Docker network | `docker-compose.https.yml` |
| Headers | Content-Security-Policy, X-Frame-Options, nosniff and referrer policy in nginx; `SecurityHeadersMiddleware` in the API | `nginx.conf`, `backend/app/core/security_headers.py` |
| Production guard | The API refuses to start with a default or short `JWT_SECRET`, or with `DEBUG=true` | `backend/app/core/config.py` |

## Deployment topologies

| Topology | Files |
|---|---|
| Single on-premise server with GPU | `docker-compose.yml` + `docker-compose.https.yml`, `COMPOSE_PROFILES=ai` |
| Web server + separate AI machines | Main server as above without `ai`; each GPU machine runs `docker-compose.ai-host.yml` and shares `storage/` |
| AWS | `docker-compose.yml` + `docker-compose.aws.yml` on EC2, with RDS, ElastiCache, ECR and an ALB ([DEPLOY_AWS.md](DEPLOY_AWS.md)) |
| Single Windows PC (testing and demos) | `scripts/start-local.ps1`: PostgreSQL and Redis in Docker Desktop, API and web app run locally ([INSTALL.md](../INSTALL.md#2-developer-machine-windows)) |
