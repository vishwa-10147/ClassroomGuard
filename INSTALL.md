# Installing ClassroomGuard

One page with every installation: the college server, a developer machine on Windows or Ubuntu,
the desktop app, and how to publish a new version so installed apps update themselves.

| I want to… | Go to |
|---|---|
| Run ClassroomGuard for a college (real exams) | [1. College server (Ubuntu)](#1-college-server-ubuntu-server) |
| Try it or develop on a Windows PC | [2. Developer machine: Windows](#2-developer-machine-windows) |
| Try it or develop on Ubuntu | [3. Developer machine: Ubuntu](#3-developer-machine-ubuntu) |
| Install the desktop app on a laptop | [4. Desktop app](#4-desktop-app-windows-macos-linux) |
| Publish a new version | [5. Releasing a new version](#5-releasing-a-new-version-auto-update) |
| Update a running college server | [6. Updating the college server](#6-updating-the-college-server) |

---

## 1. College server (Ubuntu Server)

Production runs on **Ubuntu Server 22.04 or 24.04** with Docker. Windows Server is not supported
for production (the AI engine needs the NVIDIA container runtime on Linux).

**Hardware:** 4 cores / 8 GB RAM / 100 GB SSD for the web platform alone; 8 cores / 32 GB RAM /
500 GB SSD and an NVIDIA GPU with 8 GB+ VRAM to also run the AI engine (about 4 cameras per
RTX 4070-class GPU).

**Network:** open ports **80** and **443** to staff PCs. The server must reach the cameras
(RTSP, port 554) and the mail server (587 or 465). Give it a DNS name such as
`classroomguard.college.edu` (an IP address also works).

```bash
# 1. Docker
curl -fsSL https://get.docker.com | sudo sh

# 2. GPU server only: NVIDIA driver + NVIDIA Container Toolkit, then reboot
sudo ubuntu-drivers install
#    toolkit: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html
sudo reboot
nvidia-smi                                   # must list the GPU

# 3. Get the code (a release tag is recommended for real exams)
sudo git clone https://github.com/vishwa-10147/ClassroomGuard.git /opt/classroomguard
cd /opt/classroomguard
sudo git checkout v1.2.6

# 4. GPU server only: the two model files (supplied separately, not in git)
sudo cp /path/to/exam_detector.pt /path/to/yolov8m-pose.pt ai/models/

# 5. Install: asks for the site address and the first administrator
sudo ./scripts/install.sh
```

The installer writes `/opt/classroomguard/.env` with random secrets (root-only), starts every
service behind HTTPS and creates the super admin. Then open `https://<your address>` and sign in.

Check it:

```bash
sudo docker compose ps                       # every service "Up" / "healthy"
curl -k https://<your address>/healthz       # {"status": "healthy", ...}
```

Next: certificate, email, classrooms and cameras, exam rules, staff accounts and backups are in
[SETUP.md §3](SETUP.md#3-configure-the-system). Desktop apps connect with the same address
(`DESKTOP_APP_ORIGIN=app://classroomguard` is set by default).

> Never run `seed_users` or `seed_data` on a college server: they create demo accounts with
> published passwords.

---

## 2. Developer machine: Windows

Install **Python 3.12**, **Node.js 22**, **Git** and **Docker Desktop** (WSL 2 backend). A CUDA
GPU is only needed for the AI engine.

### Quick start: one script

Your PC acts as the server. Double-click **`scripts\start-local.cmd`**, or in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1            # database, API, website
powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Desktop   # ...and the desktop app
powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Stop      # stop everything (data kept)
```

It starts Docker Desktop if needed, fills in missing secrets in `.env` (never changing values
that are set), starts PostgreSQL and Redis, installs Python and website packages when they
change, updates the database, loads demo accounts on the first run, and opens
<http://localhost:3000>. Local settings (localhost database, development mode) apply only to
the windows it opens, so `.env` can keep its server values.

### Step by step

Open PowerShell:

```powershell
# 1. Code
git clone https://github.com/vishwa-10147/ClassroomGuard.git
cd ClassroomGuard

# 2. Settings: open .env and set POSTGRES_PASSWORD, REDIS_PASSWORD, JWT_SECRET and
#    AI_SERVICE_TOKEN (32+ random characters each) and APP_ENV=development
Copy-Item .env.example .env
```

Let Redis be reached from your PC: create `docker-compose.override.yml` next to
`docker-compose.yml`:

```yaml
services:
  redis:
    ports:
      - "127.0.0.1:6379:6379"
```

```powershell
# 3. Database and Redis
docker compose up -d postgres redis

# 4. Python environment
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\pip install -r backend\requirements-dev.txt

# 5. Tell the API where the database is (use the passwords from .env)
$env:DATABASE_URL = "postgresql+asyncpg://classroomguard:<POSTGRES_PASSWORD>@localhost:5432/classroomguard"
$env:REDIS_URL    = "redis://:<REDIS_PASSWORD>@localhost:6379/0"
$env:APP_ENV      = "development"

# 6. Tables, demo accounts and demo data (development only)
backend\.venv\Scripts\python -m backend.scripts.migrate
backend\.venv\Scripts\python -m backend.seed_users
backend\.venv\Scripts\python -m backend.seed_data

# 7. API on http://localhost:8000
backend\.venv\Scripts\uvicorn backend.app.main:app --reload --port 8000
```

In a **second** PowerShell window:

```powershell
cd ClassroomGuard
npm install
npm run dev                                  # web app on http://localhost:3000
```

Open <http://localhost:3000> and sign in as `admin@classguard.dev` / `Admin@12345`. API
documentation: <http://localhost:8000/docs>. After the first setup, `start.cmd` starts the API
and the web app together.

The API reads its settings from environment variables (or `backend/.env`), not from the root
`.env`; that is why step 5 sets them.

---

## 3. Developer machine: Ubuntu

```bash
# 1. Tools
sudo apt update
sudo apt install -y git python3.12 python3.12-venv
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs
curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER   # log out and in

# 2. Code and settings (set the four secrets and APP_ENV=development in .env)
git clone https://github.com/vishwa-10147/ClassroomGuard.git && cd ClassroomGuard
cp .env.example .env
printf 'services:\n  redis:\n    ports:\n      - "127.0.0.1:6379:6379"\n' > docker-compose.override.yml

# 3. Database and Redis
docker compose up -d postgres redis

# 4. API
python3.12 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements-dev.txt
export DATABASE_URL=postgresql+asyncpg://classroomguard:<POSTGRES_PASSWORD>@localhost:5432/classroomguard
export REDIS_URL=redis://:<REDIS_PASSWORD>@localhost:6379/0
export APP_ENV=development
backend/.venv/bin/python -m backend.scripts.migrate
backend/.venv/bin/python -m backend.seed_users
backend/.venv/bin/python -m backend.seed_data
backend/.venv/bin/uvicorn backend.app.main:app --reload --port 8000

# 5. Web app (second terminal)
npm install && npm run dev                   # http://localhost:3000
```

Run the tests: [README → Testing](README.md#testing).

---

## 4. Desktop app (Windows, macOS, Linux)

The desktop app uses the same server and the same accounts as the website.

### Install

1. Open **<https://github.com/vishwa-10147/ClassroomGuard/releases/latest>**.
2. Download the file for your computer:

   | Computer | File |
   |---|---|
   | Windows | `ClassroomGuard-Setup-<version>.exe` |
   | macOS | `ClassroomGuard-<version>-universal.dmg` (runs on Apple silicon and Intel Macs) |
   | Linux | `ClassroomGuard-<version>-x86_64.AppImage` (or the `.deb`) |

3. Run it:
   - **Windows:** run the `.exe`. The installer is not code-signed yet, so Windows SmartScreen
     shows *"Windows protected your PC"*: click **More info → Run anyway**.
   - **macOS:** open the `.dmg` and drag ClassroomGuard to Applications. The first time,
     right-click the app → **Open** (it is not notarised yet).
   - **Linux:** `chmod +x ClassroomGuard-*.AppImage && ./ClassroomGuard-*.AppImage`,
     or `sudo apt install ./ClassroomGuard-*.deb`.
4. On first start, enter the **server address**, the same one you open in the browser
   (for example `https://classroomguard.college.edu`, or `http://localhost:8000` on a
   developer machine), then sign in with your usual account.

Useful tray menu items: *Start when I log in*, *Change server…*, *Download and install update*.

### Automatic updates

Installed apps check GitHub Releases at start and every 4 hours. When a new version is out, a
**download icon** appears in the app's top bar (next to the search box), with a notification and
a tray menu item. **Click it**: the app downloads the update (showing the percentage), installs
it and restarts on the new version, with no installer screens. Nothing is downloaded or
installed until someone clicks, so an exam in progress is never interrupted. If the download
fails, the icon turns red; click it again to retry.

| | Auto-update |
|---|---|
| Windows (`.exe` installer) | Yes |
| Linux AppImage | Yes |
| Linux `.deb` | No: install the new `.deb` by hand |
| macOS | Only once the app is signed with an Apple Developer ID; until then download the new `.dmg` |

### Build it yourself instead

```bash
cd desktop
npm install
npm run dist:win        # or dist:mac (on a Mac) / dist:linux
```

The installer appears in `desktop/release/`. Details: [desktop/README.md](desktop/README.md).

---

## 5. Releasing a new version (auto-update)

Publishing a release is what makes installed desktop apps update. Pushing to `main` alone does
not, so work in progress never reaches the colleges by accident.

1. Describe the changes under `## [Unreleased]` in `CHANGELOG.md`; that text becomes the
   release notes.
2. Commit your work on `main`, then run the release script with the next version number:

   ```bash
   git checkout main
   git pull
   npm run release -- 1.2.7 --dry-run   # optional: show what would change
   npm run release -- 1.2.7 --push
   ```

   It refuses a version that is not higher than the current one or a tag that already exists,
   writes the version to `package.json`, `desktop/package.json`, both `package-lock.json` files
   and `backend/app/main.py`, turns the Unreleased notes into the `1.2.7` section, commits
   "Release 1.2.7", tags `v1.2.7` and pushes both. Without `--push` it stops before pushing and
   prints the push commands.

3. The **Desktop release** workflow (`.github/workflows/desktop-release.yml`) then:
   - stops if the tag does not match `desktop/package.json` (the release script prevents this);
   - runs the desktop tests and builds the installers on Windows, macOS and Linux;
   - publishes them, with the update files (`latest.yml`, `latest-mac.yml`,
     `latest-linux.yml`), as the GitHub Release, using the changelog section as its notes.

   Follow it under the repository's **Actions** tab (about 10–15 minutes).
4. Within 4 hours every installed app shows the download icon; one click installs the update.

A tag that was pushed by mistake: delete it with `git push --delete origin vX.Y.Z` and
`git tag -d vX.Y.Z`, and delete the release on GitHub.

---

## 6. Updating the college server

The server does **not** update itself: an update restarts the services, which must never happen
during an exam. Update outside exam hours:

```bash
cd /opt/classroomguard
sudo ./scripts/update.sh v1.2.6              # backs up, checks out the tag, rebuilds, restarts
```

Database migrations run automatically when the API starts. To return to the previous version,
run `update.sh` with the previous tag; database restores are described in
[docs/DEPLOY_ONPREM.md](docs/DEPLOY_ONPREM.md#8-backups-restore-and-updates).
