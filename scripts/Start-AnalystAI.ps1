# Analyst AI — desktop launcher
#
# Starts the local analyst tool and opens the chat interface in the
# default browser. Everything runs on this machine: the server binds
# 127.0.0.1 only, so nothing is reachable from the network.
#
# Usage (what the desktop shortcut runs):
#   powershell -ExecutionPolicy Bypass -File scripts\Start-AnalystAI.ps1
#
# Requires no administrator rights. It writes only inside the repository
# folder (a .venv) and starts one user-owned process. It installs no
# service, writes no registry keys, and creates no scheduled task —
# per CLAUDE.md 7 the tool coexists with the workstation's management
# agents rather than working around them.

[CmdletBinding()]
param(
    # Change only if 5000 is already taken on this machine.
    [int]$Port = 5000,

    # Skip opening a browser (useful when debugging the server itself).
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = Split-Path -Parent $scriptDir
Set-Location $repoRoot

Write-Host ""
Write-Host "Analyst AI" -ForegroundColor Cyan
Write-Host "==========" -ForegroundColor Cyan
Write-Host ""

# ---------------------------------------------------------------- #
# 1. Python
# ---------------------------------------------------------------- #
Write-Host "Checking Python..." -ForegroundColor Yellow

$pythonCmd = $null
foreach ($candidate in @("py -3", "python", "python3")) {
    try {
        $ver = & cmd /c "$candidate --version 2>&1"
        if ($LASTEXITCODE -eq 0 -and $ver -match "Python\s+(\d+)\.(\d+)") {
            if ([int]$Matches[1] -ge 3 -and [int]$Matches[2] -ge 11) {
                $pythonCmd = $candidate
                Write-Host "  Found $ver" -ForegroundColor Green
                break
            }
        }
    } catch {
        continue
    }
}

if (-not $pythonCmd) {
    Write-Host "ERROR: Python 3.11 or newer was not found on PATH." -ForegroundColor Red
    Write-Host "       If you run a portable Python tree, open the shell that" -ForegroundColor Red
    Write-Host "       sets its PATH and start this script from there." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

# ---------------------------------------------------------------- #
# 2. Virtual environment and dependencies
# ---------------------------------------------------------------- #
$venvPath   = Join-Path $repoRoot ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating virtual environment (first run only)..." -ForegroundColor Yellow
    & cmd /c "$pythonCmd -m venv `"$venvPath`""
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
        Write-Host "ERROR: could not create the virtual environment." -ForegroundColor Red
        Read-Host "Press Enter to close"
        exit 1
    }
}

Write-Host "Checking dependencies..." -ForegroundColor Yellow
& $venvPython -m pip install --quiet --upgrade pip
& $venvPython -m pip install --quiet -r (Join-Path $repoRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: dependency install failed." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

# ---------------------------------------------------------------- #
# 3. Port check
# ---------------------------------------------------------------- #
# A busy port is common on a managed workstation. Saying so beats a
# stack trace, and beats opening a browser onto somebody else's server.
$inUse = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($inUse) {
    Write-Host "ERROR: port $Port is already in use on this machine." -ForegroundColor Red
    Write-Host "       If Analyst AI is already running, use its Stop shortcut" -ForegroundColor Red
    Write-Host "       and start it again. If something else has the port," -ForegroundColor Red
    Write-Host "       re-run with a different one, for example -Port 5001" -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

# ---------------------------------------------------------------- #
# 4. Start the server
# ---------------------------------------------------------------- #
$env:FLASK_RUN_PORT = "$Port"

# A schedule dropped on the dashboard is read through Microsoft Project.
# Without this the dashboard shows made-up figures under a MOCK DATA
# banner. Set it to 0 before starting to get those back.
if ([string]::IsNullOrWhiteSpace($env:SCHEDULE_PARSER_ENABLED)) {
    $env:SCHEDULE_PARSER_ENABLED = "1"
}

# The server refuses to start without FLASK_SECRET_KEY, which signs the
# browser's session cookie. A key already set on this machine is used as
# it is. Otherwise one is generated for this run only: it lives in this
# process, is never written to disk and is never printed. A new key means
# a new browser session. Conversations end with the server anyway, but a
# file uploaded to the schedule dashboard stays on disk until "End
# Session" is clicked, and a new session cannot see an old one's files:
# end the dashboard session before stopping the server.
if ([string]::IsNullOrWhiteSpace($env:FLASK_SECRET_KEY)) {
    $keyBytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($keyBytes) } finally { $rng.Dispose() }
    $env:FLASK_SECRET_KEY = [BitConverter]::ToString($keyBytes).Replace("-", "").ToLower()
}

Write-Host ""
Write-Host "Starting on http://127.0.0.1:$Port  (this machine only)" -ForegroundColor Cyan
Write-Host ""

$server = Start-Process -FilePath $venvPython `
    -ArgumentList @("-m", "app.main") `
    -WorkingDirectory $repoRoot `
    -PassThru `
    -NoNewWindow

# ---------------------------------------------------------------- #
# 5. Wait for it to answer before opening a browser
# ---------------------------------------------------------------- #
# Opening the browser immediately races the server and shows the
# analyst a connection error on a tool that started correctly.
$ready = $false
foreach ($attempt in 1..40) {
    Start-Sleep -Milliseconds 500
    if ($server.HasExited) { break }
    try {
        $probe = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" `
            -UseBasicParsing -TimeoutSec 2
        if ($probe.StatusCode -eq 200) { $ready = $true; break }
    } catch {
        continue
    }
}

if ($server.HasExited) {
    Write-Host "ERROR: the server stopped during startup." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

if (-not $ready) {
    Write-Host "WARNING: the server did not answer /health within 20s." -ForegroundColor Yellow
    Write-Host "         It may still be starting. Open the address above." -ForegroundColor Yellow
}

if ($ready -and -not $NoBrowser) {
    # The chat interface, not the upload page: this is the surface the
    # analyst actually works in.
    Start-Process "http://127.0.0.1:$Port/chat"
}

Write-Host "Running. Close this window or press Ctrl+C to stop." -ForegroundColor Cyan
Wait-Process -Id $server.Id
