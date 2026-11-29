<#
.SYNOPSIS
    Run ClassroomGuard on this Windows PC: database, API, website and (optionally) the desktop app.

.DESCRIPTION
    Your PC acts as the server. The script:
      1. checks Python 3.12, Node.js and Docker Desktop (and starts Docker Desktop if needed);
      2. fills in any missing secrets in .env (it never changes values that are already set);
      3. starts PostgreSQL and Redis in Docker;
      4. creates the Python environment and installs packages when they change;
      5. updates the database tables and, on the first run, loads demo accounts and data;
      6. opens the API (http://localhost:8000) and the website (http://localhost:3000) in their
         own windows, then opens the browser.

    Settings for local use (localhost database, development mode) are applied only to the windows
    this script opens; your .env file keeps its values.

.PARAMETER Desktop
    Also start the desktop app (enter http://localhost:8000 as the server address).

.PARAMETER Stop
    Stop the API, the website, PostgreSQL and Redis. Your data is kept.

.PARAMETER NoBrowser
    Do not open the browser.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Desktop
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Stop
#>
[CmdletBinding()]
param(
    [switch]$Desktop,
    [switch]$Stop,
    [switch]$NoBrowser
)

# 'Continue', not 'Stop': Windows PowerShell 5.1 turns anything a program writes to stderr
# (Docker and Python progress messages) into a terminating error under 'Stop'. Every external
# command's exit code is checked instead.
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent $PSScriptRoot
$ApiPort = 8000
$WebPort = 3000
$StateDir = Join-Path $Root '.local'
$Python = Join-Path $Root 'backend\.venv\Scripts\python.exe'
$RequiredSecrets = @('POSTGRES_PASSWORD', 'REDIS_PASSWORD', 'JWT_SECRET', 'AI_SERVICE_TOKEN')

# ------------------------------------------------------------------ helpers

function Write-Step([string]$Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }
function Write-Ok([string]$Message) { Write-Host "    $Message" -ForegroundColor Green }
function Write-Note([string]$Message) { Write-Host "    $Message" -ForegroundColor Yellow }

function Stop-WithError([string]$Message) {
    Write-Host "`n[X] $Message" -ForegroundColor Red
    Write-Host ''
    exit 1
}

function Test-Command([string]$Name) {
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Test-Port([int]$Port) {
    # The API listens on 127.0.0.1; Node (the website) often listens on ::1 only
    foreach ($address in @('127.0.0.1', '::1')) {
        $ip = [Net.IPAddress]::Parse($address)
        $client = New-Object Net.Sockets.TcpClient($ip.AddressFamily)
        try {
            $async = $client.BeginConnect($ip, $Port, $null, $null)
            if ($async.AsyncWaitHandle.WaitOne(300) -and $client.Connected) {
                $client.EndConnect($async)
                return $true
            }
        } catch {
            # not listening on this address
        } finally {
            $client.Close()
        }
    }
    return $false
}

function Wait-Port([int]$Port, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Port $Port) { return $true }
        Start-Sleep -Milliseconds 700
    }
    return $false
}

function New-Secret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

function Read-DotEnv([string]$Path) {
    $values = @{}
    if (-not (Test-Path $Path)) { return $values }
    foreach ($line in Get-Content $Path) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') {
            $value = $Matches[2].Trim()
            if ($value.Length -ge 2 -and (($value[0] -eq '"' -and $value[-1] -eq '"') -or ($value[0] -eq "'" -and $value[-1] -eq "'"))) {
                $value = $value.Substring(1, $value.Length - 2)
            }
            $values[$Matches[1]] = $value
        }
    }
    return $values
}

function Set-DotEnvValue([string]$Path, [string]$Key, [string]$Value) {
    $lines = @()
    if (Test-Path $Path) { $lines = @(Get-Content $Path) }
    $found = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^\s*$Key\s*=") {
            $lines[$i] = "$Key=$Value"
            $found = $true
        }
    }
    if (-not $found) { $lines += "$Key=$Value" }
    Set-Content -Path $Path -Value $lines -Encoding ASCII
}

function Test-Placeholder([string]$Value) {
    return [string]::IsNullOrWhiteSpace($Value) -or $Value -match '^(change|replace|your|<)' -or $Value -match 'change[-_ ]?me'
}

function Get-FileStamp([string[]]$Paths) {
    $text = ($Paths | ForEach-Object { if (Test-Path $_) { (Get-FileHash $_ -Algorithm SHA256).Hash } }) -join ''
    return $text
}

function Invoke-Compose([string[]]$Arguments) {
    & docker compose @Arguments
    if ($LASTEXITCODE -ne 0) { Stop-WithError "docker compose $($Arguments -join ' ') failed (see the messages above)" }
}

function Stop-Listener([int]$Port) {
    $owners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($owner in $owners) {
        $process = Get-Process -Id $owner -ErrorAction SilentlyContinue
        if ($process -and $process.ProcessName -match '^(python|pythonw|node|uvicorn)$') {
            # uvicorn --reload runs a watcher and a worker; stop the whole tree
            & taskkill /PID $process.Id /T /F *> $null
            Write-Ok "Stopped $($process.ProcessName) on port $Port"
        } elseif ($process) {
            Write-Note "Port $Port is used by $($process.ProcessName) (left running)"
        }
    }
}

function Assert-DockerRunning {
    & docker info *> $null
    if ($LASTEXITCODE -eq 0) { return }
    $dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (-not (Test-Path $dockerDesktop)) {
        Stop-WithError 'Docker is not running. Start Docker Desktop, wait for "Engine running", then run this script again.'
    }
    Write-Note 'Starting Docker Desktop (this can take a minute)...'
    Start-Process $dockerDesktop
    $deadline = (Get-Date).AddSeconds(180)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 3
        & docker info *> $null
        if ($LASTEXITCODE -eq 0) { Write-Ok 'Docker is running'; return }
    }
    Stop-WithError 'Docker Desktop did not start within 3 minutes. Open it, wait for "Engine running", then run this script again.'
}

# ------------------------------------------------------------------ stop

function Invoke-Stop {
    Set-Location $Root
    Write-Step 'Stopping ClassroomGuard'
    Stop-Listener $WebPort
    Stop-Listener $ApiPort
    & docker info *> $null
    if ($LASTEXITCODE -eq 0) {
        & docker compose stop postgres redis
        Write-Ok 'PostgreSQL and Redis stopped (data kept)'
    }
    Write-Host ''
}

# ------------------------------------------------------------------ start

function Invoke-Start {
    Set-Location $Root
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null

    Write-Step 'Checking tools'
    if (-not (Test-Command 'py')) { Stop-WithError 'Python launcher "py" not found. Install Python 3.12: winget install Python.Python.3.12' }
    & py -3.12 --version *> $null
    if ($LASTEXITCODE -ne 0) { Stop-WithError 'Python 3.12 not found. Install it: winget install Python.Python.3.12' }
    if (-not (Test-Command 'node')) { Stop-WithError 'Node.js not found. Install Node.js 22 (winget install CoreyButler.NVMforWindows, then: nvm install 22; nvm use 22)' }
    if (-not (Test-Command 'docker')) { Stop-WithError 'Docker not found. Install Docker Desktop: winget install Docker.DockerDesktop' }
    $nodeMajor = [int]((& node --version).TrimStart('v').Split('.')[0])
    if ($nodeMajor -ne 22) { Write-Note "Node.js $nodeMajor found; ClassroomGuard is built and tested with Node.js 22." }
    Write-Ok "Python 3.12, Node.js $nodeMajor and Docker found"
    Assert-DockerRunning

    Write-Step 'Checking .env'
    $envFile = Join-Path $Root '.env'
    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $Root '.env.example') $envFile
        Write-Ok 'Created .env from .env.example'
    }
    $settings = Read-DotEnv $envFile
    $postgresVolumeExists = [bool](& docker volume ls -q --filter 'name=pgdata' 2>$null)
    foreach ($key in $RequiredSecrets) {
        if (Test-Placeholder $settings[$key]) {
            if ($key -eq 'POSTGRES_PASSWORD' -and $postgresVolumeExists) {
                Stop-WithError 'POSTGRES_PASSWORD is empty in .env, but a database already exists. Put its original password back in .env (or delete the database with: docker compose down -v).'
            }
            Set-DotEnvValue $envFile $key (New-Secret)
            Write-Ok "Generated $key"
        }
    }
    $settings = Read-DotEnv $envFile
    $override = Join-Path $Root 'docker-compose.override.yml'
    if (-not (Test-Path $override)) {
        Set-Content -Path $override -Encoding ASCII -Value @(
            '# Local development: make Redis reachable from this PC (not used in production)',
            'services:',
            '  redis:',
            '    ports:',
            '      - "127.0.0.1:6379:6379"'
        )
        Write-Ok 'Created docker-compose.override.yml (Redis on localhost:6379)'
    }
    Write-Ok '.env is ready'

    Write-Step 'Starting PostgreSQL and Redis'
    Invoke-Compose @('up', '-d', 'postgres', 'redis')
    $pgUser = if ($settings['POSTGRES_USER']) { $settings['POSTGRES_USER'] } else { 'classroomguard' }
    $pgDb = if ($settings['POSTGRES_DB']) { $settings['POSTGRES_DB'] } else { 'classroomguard' }
    $deadline = (Get-Date).AddSeconds(90)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        & docker compose exec -T postgres pg_isready -U $pgUser -d $pgDb *> $null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $ready) { Stop-WithError 'PostgreSQL did not become ready. See: docker compose logs postgres' }
    if (-not (Wait-Port 6379 30)) { Stop-WithError 'Redis is not reachable on localhost:6379. See: docker compose logs redis' }
    Write-Ok 'PostgreSQL and Redis are running'

    Write-Step 'Preparing Python'
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv (Join-Path $Root 'backend\.venv')
        if ($LASTEXITCODE -ne 0) { Stop-WithError 'Could not create backend\.venv' }
        Write-Ok 'Created backend\.venv'
    }
    $pyStampFile = Join-Path $StateDir 'python-packages.stamp'
    $pyStamp = Get-FileStamp @((Join-Path $Root 'backend\requirements.txt'), (Join-Path $Root 'backend\requirements-dev.txt'))
    if (-not (Test-Path $pyStampFile) -or (Get-Content $pyStampFile -Raw).Trim() -ne $pyStamp) {
        Write-Note 'Installing Python packages (first run takes a few minutes)...'
        & $Python -m pip install --disable-pip-version-check -q -r (Join-Path $Root 'backend\requirements-dev.txt')
        if ($LASTEXITCODE -ne 0) { Stop-WithError 'pip install failed (see the messages above)' }
        Set-Content $pyStampFile $pyStamp
    }
    Write-Ok 'Python packages are up to date'

    # Local-only settings: they apply to this window and the windows it opens, not to .env
    foreach ($key in $settings.Keys) { Set-Item -Path "env:$key" -Value $settings[$key] }
    $env:APP_ENV = 'development'
    $env:DEBUG = 'false'
    $env:DATABASE_URL = "postgresql+asyncpg://${pgUser}:$($settings['POSTGRES_PASSWORD'])@localhost:5432/$pgDb"
    $env:REDIS_URL = "redis://:$($settings['REDIS_PASSWORD'])@localhost:6379/0"
    $env:USE_REDIS = 'true'
    $env:FRONTEND_URL = "http://localhost:$WebPort"
    $env:ALLOWED_ORIGINS = "[`"http://localhost:$WebPort`",`"http://localhost:5173`"]"
    $env:STORAGE_PATH = (Join-Path $Root 'storage')
    $env:PYTHONUTF8 = '1'

    Write-Step 'Updating the database'
    $migrateOutput = & $Python -m backend.scripts.migrate 2>&1
    if ($LASTEXITCODE -ne 0) {
        $migrateOutput | Select-Object -Last 15 | ForEach-Object { Write-Host "    $_" }
        if (($migrateOutput | Out-String) -match 'password authentication failed') {
            Stop-WithError 'The database was created with a different password than POSTGRES_PASSWORD in .env. Put the original password back in .env, or delete the local database and start fresh with: docker compose down -v'
        }
        Stop-WithError 'Database update failed (see the messages above)'
    }
    Write-Ok 'Database tables are up to date'

    $seedStamp = Join-Path $StateDir 'demo-data.stamp'
    if (-not (Test-Path $seedStamp)) {
        Write-Note 'Loading demo accounts and sample data (first run only)...'
        & $Python -m backend.seed_users | Out-Null
        if ($LASTEXITCODE -ne 0) { Stop-WithError 'Could not create the demo accounts' }
        & $Python -m backend.seed_data | Out-Null
        if ($LASTEXITCODE -ne 0) { Write-Note 'Sample data was not loaded (the app still works)' }
        Set-Content $seedStamp (Get-Date -Format o)
        Write-Ok 'Demo accounts and sample data loaded'
    }

    Write-Step 'Preparing the website'
    $nodeStampFile = Join-Path $StateDir 'node-packages.stamp'
    $nodeStamp = Get-FileStamp @((Join-Path $Root 'package-lock.json'))
    if (-not (Test-Path (Join-Path $Root 'node_modules')) -or -not (Test-Path $nodeStampFile) -or (Get-Content $nodeStampFile -Raw).Trim() -ne $nodeStamp) {
        Write-Note 'Installing website packages...'
        & npm install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { Stop-WithError 'npm install failed (see the messages above)' }
        Set-Content $nodeStampFile $nodeStamp
    }
    Write-Ok 'Website packages are up to date'

    Write-Step 'Starting the API and the website'
    if (Test-Port $ApiPort) {
        Write-Note "Something is already running on port $ApiPort; assuming it is the ClassroomGuard API"
    } else {
        $apiCommand = "`$Host.UI.RawUI.WindowTitle = 'ClassroomGuard API (port $ApiPort) - close to stop'; " +
            "Set-Location '$Root'; & '$Python' -m uvicorn backend.app.main:app --reload --port $ApiPort"
        Start-Process powershell -ArgumentList @('-NoExit', '-NoProfile', '-Command', $apiCommand) -WindowStyle Minimized
    }
    if (Test-Port $WebPort) {
        Write-Note "Something is already running on port $WebPort; assuming it is the ClassroomGuard website"
    } else {
        $webCommand = "`$Host.UI.RawUI.WindowTitle = 'ClassroomGuard website (port $WebPort) - close to stop'; " +
            "Set-Location '$Root'; npm run dev"
        Start-Process powershell -ArgumentList @('-NoExit', '-NoProfile', '-Command', $webCommand) -WindowStyle Minimized
    }
    if (-not (Wait-Port $ApiPort 90)) { Stop-WithError 'The API did not start. Open the "ClassroomGuard API" window to see why.' }
    Write-Ok "API:     http://localhost:$ApiPort  (documentation: http://localhost:$ApiPort/docs)"
    if (-not (Wait-Port $WebPort 90)) { Stop-WithError 'The website did not start. Open the "ClassroomGuard website" window to see why.' }
    Write-Ok "Website: http://localhost:$WebPort"

    if ($Desktop) {
        Write-Step 'Starting the desktop app'
        $desktopDir = Join-Path $Root 'desktop'
        if (-not (Test-Path (Join-Path $desktopDir 'node_modules\electron'))) {
            Write-Note 'Installing desktop app packages (first run downloads Electron, about 100 MB)...'
            Push-Location $desktopDir
            & npm install --no-audit --no-fund
            $code = $LASTEXITCODE
            Pop-Location
            if ($code -ne 0) { Stop-WithError 'npm install in desktop\ failed (see the messages above)' }
        }
        $desktopCommand = "`$Host.UI.RawUI.WindowTitle = 'ClassroomGuard desktop app'; Set-Location '$desktopDir'; npm start"
        Start-Process powershell -ArgumentList @('-NoExit', '-NoProfile', '-Command', $desktopCommand) -WindowStyle Minimized
        Write-Ok "Desktop app starting. Server address: http://localhost:$ApiPort"
    }

    if (-not $NoBrowser) { Start-Process "http://localhost:$WebPort" }

    Write-Host ''
    Write-Host '  ClassroomGuard is running on this PC.' -ForegroundColor Green
    Write-Host ''
    Write-Host "    Website      http://localhost:$WebPort"
    Write-Host "    API docs     http://localhost:$ApiPort/docs"
    Write-Host "    Desktop app  server address http://localhost:$ApiPort"
    Write-Host ''
    Write-Host '    Demo sign-in  admin@classguard.dev / Admin@12345   (super admin)'
    Write-Host '                  security@classguard.dev / Security@12345'
    Write-Host ''
    Write-Host '    Stop everything:  powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1 -Stop'
    Write-Host ''
}

if ($MyInvocation.InvocationName -ne '.') {
    if ($Stop) { Invoke-Stop } else { Invoke-Start }
}
