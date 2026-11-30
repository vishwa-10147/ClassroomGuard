# Troubleshooting

Run the commands below from the installation folder (`/opt/classroomguard` by default). Start
with the service status and logs:

```bash
sudo docker compose ps                     # every service should be Up / healthy
sudo docker compose logs --tail 100 backend
```

## Installation and start-up

| Symptom | Cause and fix |
|---|---|
| `docker compose` reports `required variable ... is missing a value` | A required setting is missing from `.env`. Compare with `.env.example`; re-running `sudo ./scripts/install.sh` adds missing secrets without changing existing ones |
| `redis` keeps restarting; its log says `set REDIS_PASSWORD in .env` | Add `REDIS_PASSWORD` (`openssl rand -hex 24`), or run `sudo ./scripts/update.sh`, which adds it |
| `grafana` keeps restarting; its log says `set GRAFANA_ADMIN_PASSWORD in .env` | Add `GRAFANA_ADMIN_PASSWORD`, or remove `monitoring` from `COMPOSE_PROFILES` |
| Backend exits with `JWT_SECRET must be set ...`, `AI_SERVICE_TOKEN must be set ...` or `ALLOWED_ORIGINS must contain explicit non-local origins` | Production and staging require strong secrets (32+ characters) and real HTTPS origins. Fix the value in `.env`, then `sudo docker compose up -d` |
| Backend unhealthy after editing `.env` | The database password in `.env` no longer matches the one the database was created with. Restore the original `POSTGRES_PASSWORD` |
| `/healthz` or `/health/ready` returns `503` | PostgreSQL or Redis is down or unreachable. Check `sudo docker compose ps` and the `postgres` and `redis` logs |
| Installer says the AI model is missing | Copy `exam_detector.pt` and `yolov8m-pose.pt` into `ai/models/`, then re-run the installer |
| `ports are not available` on 80 or 443 | Another web server is running. Stop it, or move ClassroomGuard to a dedicated server |

## Access and sign-in

| Symptom | Cause and fix |
|---|---|
| Browser certificate warning | Install the college certificate or trust the internal CA ([SETUP.md §3.1](../SETUP.md#31-https-certificate)) |
| Sign-in is refused with HTTP 429 (rate limited) | Five attempts per minute per client. Wait one minute |
| "Cannot reach the ClassroomGuard server at …" | The API is not running or the address is wrong. Check `sudo docker compose ps`; in the desktop app, check the address shown in the message (tray menu → *Change server…*) |
| "This account is disabled" | An administrator must re-enable the user on the **Users** page |
| Live updates do not arrive (alerts need a reload) | The page address must be listed in `ALLOWED_ORIGINS` exactly (scheme, host and port), because the WebSocket checks the `Origin` header. Also check that any proxy in front forwards WebSocket upgrades on `/ws` |
| Desktop app: "Could not connect to …" on the first-run screen | The address must be the one staff open in the browser, and the server must be running. On a developer PC that is `http://localhost:8000` after `scripts\start-local.ps1` |
| Desktop app: signed in, but no pop-up alerts | `DESKTOP_APP_ORIGIN` must be `app://classroomguard` (the default) in the server's `.env`. On Windows, also allow notifications for ClassroomGuard in Settings → System → Notifications |
| Desktop app: Windows says "Windows protected your PC" | The installer is not code-signed yet. Click **More info → Run anyway**, or sign the builds ([desktop/README.md](../desktop/README.md)) |
| Desktop app does not show the update icon | Updates come from GitHub Releases: the installed version must be lower than the latest release, and the release must contain `latest.yml`. The app checks at start and every 4 hours; restart it to check now. The app installed by `npm start` from source never updates |
| No password-reset email | Check `SMTP_*` in `.env` and `sudo docker compose logs backend | grep -i smtp`. With `SMTP_HOST` empty, no email is sent |

## Cameras and the AI engine

| Symptom | Cause and fix |
|---|---|
| Header shows **AI Offline** | `sudo docker compose logs ai`; `nvidia-smi` must list the GPU; the model files must be in `ai/models/` |
| AI log says the camera is unknown, or the camera stays offline | `backend_camera_id` in `ai/config.yaml` must equal the Camera ID in the web app exactly |
| Camera shows offline although the AI engine is running | The engine reports every 30 s and cameras go offline after 120 s without a report. Check the RTSP URL, camera credentials and the firewall to port 554 |
| Live view says "Add its stream URL" | Enter the camera's RTSP URL on the Cameras page. The AI engine works without it |
| Saving a stream URL fails with `422` | Only `rtsp://`, `rtsps://`, `http://` and `https://` addresses are accepted, and not `localhost`, loopback or link-local addresses. Use the camera's LAN address |
| The stream URL shows `***:***` | Camera usernames and passwords are hidden from everyone. Saving the form unchanged keeps them; type the full URL again to change them |
| Camera behind a VGA capture card stays offline | The stream URL must use the capture PC's LAN IP (`rtsp://<LAN-IP>:8554/cam1`), not `localhost`, because the backend and AI engine run in containers. MediaMTX and ffmpeg must keep running on that PC, and port 8554 must be open to the server ([SETUP.md §3.3](../SETUP.md#33-classrooms-and-cameras)) |
| Low frame rate | One RTX 4070-class GPU handles about four cameras. Reduce cameras per engine or add an AI machine ([DEPLOY_ONPREM.md §9](DEPLOY_ONPREM.md#9-operations)) |
| AI engine on a second machine cannot reach the server | `BACKEND_URL` must be the server's HTTPS address; with the internal CA set `REQUESTS_CA_BUNDLE` to its root certificate |
| Evidence images missing on a second AI machine | That machine's `./storage` must be the main server's `storage/` share |

## Evidence, recordings and integrations

| Symptom | Cause and fix |
|---|---|
| Evidence uploads fail with permission errors | `sudo chown -R 1000:1000 storage` (containers run as uid 1000) |
| Uploaded recordings are not analysed | The `ai-recordings` worker must be running on a GPU machine with `AI_SERVICE_TOKEN` set |
| Evidence page shows no periodic frames | On an installation with more than one organisation, periodic frames (which carry no organisation) are shown only to super admins. Alert evidence frames are shown to their organisation |
| `POST /api/v1/uploads/video` returns 410 | This route was retired in 1.2.0; upload with `POST /api/v1/recordings` |
| Webhook save or delivery fails with "private or reserved network" | Webhooks go to public addresses (Slack, Teams or a public HTTPS endpoint) unless the receiver's private network is listed in `WEBHOOK_ALLOWED_NETWORKS` ([CONFIGURATION.md](CONFIGURATION.md#application)). Loopback and link-local addresses are always refused |

## Development

| Symptom | Cause and fix |
|---|---|
| `npm ci` warns about the engine version | Use Node.js 22 (`nvm use` reads `.nvmrc`) |
| Backend tests fail with `401`/`429` on login | Start the API with `RATE_LIMIT_ENABLED=false` and seed the demo accounts (`python -m backend.seed_users`, `python -m backend.seed_data`) |
| Three `test_tenant_isolation.py` tests fail with `401` or `KeyError: 'streamUrl'` | Set `TEST_AI_SERVICE_TOKEN` to the API's `AI_SERVICE_TOKEN` before running the tests |
| `ModuleNotFoundError: No module named 'backend'` | Run the API and scripts from the repository root; run backend tests from `backend/` (see `backend/pytest.ini`) |
| End-to-end tests fail on the first run only | The Vite dev server compiles pages on first request. Re-run, or point `PLAYWRIGHT_BASE_URL` at a built stack |
| `scripts\start-local.ps1` cannot be run ("running scripts is disabled") | Double-click `scripts\start-local.cmd`, or run `powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1` |
| `start-local.ps1` says the database password does not match | The local database was created with another `POSTGRES_PASSWORD`. Put the original back in `.env`, or delete the local database with `docker compose down -v` (deletes local data) |
| `GET /api/v1/status` returns 401 | Since 1.2.0 it requires sign-in; use `/health` or `/health/ready` for unauthenticated checks |
| Port 3000 or 8000 already in use | Start Vite with `--port <n>` and the API with `--port <n>`, set `VITE_API_PROXY_TARGET`, and add the web origin to `ALLOWED_ORIGINS` |

Still stuck? Collect `sudo docker compose ps` and the relevant logs, remove any secrets, and open
an issue on the repository.
