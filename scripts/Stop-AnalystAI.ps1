# Analyst AI — desktop stopper
#
# Stops the server this repository's launcher started, and nothing else.
#
# Usage (what the "Stop" desktop shortcut runs):
#   powershell -ExecutionPolicy Bypass -File scripts\Stop-AnalystAI.ps1
#
# Requires no administrator rights. It stops one user-owned process and
# changes nothing else on the machine — no service, no registry key, no
# scheduled task, no change to the execution policy. Per CLAUDE.md 7 the
# tool coexists with the workstation's management agents rather than
# working around them.
#
# WHY THIS DOES NOT SIMPLY KILL PYTHON
#
# "Stop-Process -Name python" is the obvious one-liner and it is
# dangerous on a shared workstation: it would kill every Python process
# the analyst owns, including unrelated notebooks, corporate tooling and
# other checkouts of this repository. This script instead finds the
# process listening on the port, then REFUSES to stop it unless it was
# started from this repository's own virtual environment. If something
# else holds the port, it says what and exits without touching it.

[CmdletBinding()]
param(
    # Must match the port the launcher was started with.
    [int]$Port = 5000,

    # Skip the confirmation prompt.
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = Split-Path -Parent $scriptDir
$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"

# The shortcut's window closes with the script, so whatever it said must be
# read first. Until 2026-12-22 a refusal was a flash of red.
function Close-Script {
    param([int]$Code)
    if (-not $Force) { Read-Host "Press Enter to close" | Out-Null }
    exit $Code
}

Write-Host ""
Write-Host "Stopping Analyst AI" -ForegroundColor Cyan
Write-Host "===================" -ForegroundColor Cyan
Write-Host ""

# ---------------------------------------------------------------- #
# 1. Who is listening?
# ---------------------------------------------------------------- #
$listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1

if (-not $listener) {
    Write-Host "Nothing is listening on port $Port - it is already stopped." -ForegroundColor Green
    Write-Host ""
    Close-Script 0
}

$owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
if (-not $owner) {
    Write-Host "Port $Port is held by process $($listener.OwningProcess), which could" -ForegroundColor Yellow
    Write-Host "not be read. It is probably owned by another user. Not touching it." -ForegroundColor Yellow
    Write-Host ""
    Close-Script 1
}

# ---------------------------------------------------------------- #
# 2. Is it OURS? The check that makes this safe to double-click.
# ---------------------------------------------------------------- #
# Path comparison, not a name match: "python.exe" is not identity, and
# another checkout of this same repository is a different application
# as far as this shortcut is concerned.
$ownerPath = $null
try { $ownerPath = $owner.Path } catch { $ownerPath = $null }

# On Windows the virtual environment's python.exe starts the installed
# Python and waits for it. The process holding the port therefore runs
# from the installation, and only its command line still names this
# repository. Comparing the path alone refused every time (measured on the
# workstation 2026-12-22), and the launcher then found the port taken.
$startedAs = $null
try {
    $startedAs = (Get-CimInstance Win32_Process -Filter "ProcessId=$($owner.Id)").CommandLine
} catch { $startedAs = $null }

$isOurs = ($ownerPath -eq $venvPython) -or (
    $startedAs -and $startedAs.StartsWith(
        "`"$venvPython`" -m app.main",
        [StringComparison]::OrdinalIgnoreCase
    )
)

if (-not $isOurs) {
    Write-Host "Port $Port is NOT held by this repository's server." -ForegroundColor Red
    Write-Host "  listening : $($owner.ProcessName) (PID $($owner.Id))" -ForegroundColor Gray
    Write-Host "  its path  : $(if ($ownerPath) { $ownerPath } else { '<unreadable>' })" -ForegroundColor Gray
    Write-Host "  expected  : $venvPython" -ForegroundColor Gray
    Write-Host ""
    Write-Host "Refusing to stop a process this tool did not start." -ForegroundColor Red
    Write-Host "If your server runs on another port, pass -Port <number>." -ForegroundColor Yellow
    Write-Host ""
    Close-Script 1
}

# ---------------------------------------------------------------- #
# 3. Say what will be lost, because it cannot be recovered
# ---------------------------------------------------------------- #
# Conversations are held in memory and never written to disk - that is
# deliberate, per cui-compliance-constraints 2c, and it means stopping
# the server discards them. An analyst mid-analysis deserves to be told
# that before it happens rather than after.
if (-not $Force) {
    Write-Host "Found this repository's server: PID $($owner.Id) on port $Port." -ForegroundColor Green
    Write-Host ""
    Write-Host "Stopping it DISCARDS every open conversation." -ForegroundColor Yellow
    Write-Host "Conversations are held in memory and never written to disk," -ForegroundColor Yellow
    Write-Host "so they cannot be recovered. Project workspaces are on disk" -ForegroundColor Yellow
    Write-Host "and are unaffected." -ForegroundColor Yellow
    Write-Host ""
    $answer = Read-Host "Stop it? (y/N)"
    if ($answer -notmatch '^[Yy]') {
        Write-Host "Left running." -ForegroundColor Cyan
        Write-Host ""
        Close-Script 0
    }
}

# ---------------------------------------------------------------- #
# 4. Stop it
# ---------------------------------------------------------------- #
Stop-Process -Id $owner.Id -ErrorAction Stop

# Confirm rather than assume. A stop that reports success while the
# port is still held is the failure this loop exists to catch.
$stopped = $false
foreach ($attempt in 1..20) {
    Start-Sleep -Milliseconds 250
    $still = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $still) { $stopped = $true; break }
}

Write-Host ""
if ($stopped) {
    Write-Host "Stopped. Port $Port is free." -ForegroundColor Green
} else {
    Write-Host "WARNING: sent the stop, but port $Port is still held after 5s." -ForegroundColor Yellow
    Write-Host "         Check for a second instance, or re-run this script." -ForegroundColor Yellow
}
Write-Host ""
Close-Script $(if ($stopped) { 0 } else { 1 })
