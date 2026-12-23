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

# Whatever happened, this is the last thing said. On 2026-12-23 the
# operator clicked this several times and the server kept running: Enter
# meant no, and "Left running." did not stand out.
function Close-WithVerdict {
    param([string]$Verdict, [string[]]$Why)
    $color = if ($Verdict -eq "STOPPED.") { "Green" } else { "Red" }
    Write-Host ""
    Write-Host "$Verdict $($Why[0])" -ForegroundColor $color
    foreach ($line in ($Why | Select-Object -Skip 1)) {
        Write-Host $line -ForegroundColor $color
    }
    Write-Host ""
    Close-Script $(if ($Verdict -eq "STOPPED.") { 0 } else { 1 })
}

# Every process that listens on the port, by its number. "None" is an error to
# this cmdlet, as a query that failed is. Silencing both made a failed query
# read as "it is stopped".
function Get-Holders {
    try {
        $found = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop
    } catch {
        if ($_.CategoryInfo.Category -eq "ObjectNotFound") { return }
        throw
    }
    $found | ForEach-Object { $_.OwningProcess } | Select-Object -Unique
}

# Path or command line, not a name: "python.exe" is not identity, and another
# checkout of this same repository is a different application as far as this
# shortcut is concerned.
#
# On Windows the virtual environment's python.exe starts the installed
# Python and waits for it. The process holding the port therefore runs
# from the installation, and only its command line still names this
# repository. Comparing the path alone refused every time (measured on the
# workstation 2026-12-22), and the launcher then found the port taken.
function Test-Ours {
    param([string]$Path, [string]$StartedAs)
    ($Path -eq $venvPython) -or $StartedAs.StartsWith(
        "`"$venvPython`" -m app.main",
        [StringComparison]::OrdinalIgnoreCase
    )
}

# A fault this script did not foresee. Without this the window closes on it.
trap {
    Close-WithVerdict "NOT CONFIRMED." @(
        "Something went wrong, and Analyst AI may still be running.",
        "Reason: $($_.Exception.Message)"
    )
}

Write-Host ""
Write-Host "Stopping Analyst AI" -ForegroundColor Cyan
Write-Host "===================" -ForegroundColor Cyan
Write-Host ""

# ---------------------------------------------------------------- #
# 1. Who is listening?
# ---------------------------------------------------------------- #
$holders = @(Get-Holders)

if ($holders.Count -eq 0) {
    # Started on another port, or so short a time ago that it does not listen.
    $elsewhere = @(Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
        Where-Object { Test-Ours -Path "" -StartedAs $_.CommandLine })
    if ($elsewhere.Count -gt 0) {
        Close-WithVerdict "NOT STOPPED." @(
            "Analyst AI is running, but not on port $Port.",
            "If it was started just now, wait a minute and run Stop once more.",
            "If it was started on another port, pass that one with -Port <number>."
        )
    }
    Close-WithVerdict "STOPPED." @(
        "It was already stopped: nothing is listening on port $Port."
    )
}

# ---------------------------------------------------------------- #
# 2. Is it OURS? The check that makes this safe to double-click.
# ---------------------------------------------------------------- #
$ours = $null
$unread = $false
foreach ($id in $holders) {
    $owner = Get-Process -Id $id -ErrorAction SilentlyContinue
    $path = $null
    try { $path = $owner.Path } catch { $path = $null }
    $startedAs = $null
    try {
        $startedAs = (Get-CimInstance Win32_Process -Filter "ProcessId=$id").CommandLine
    } catch { $startedAs = $null }
    if (Test-Ours -Path $path -StartedAs $startedAs) { $ours = $id; break }
    if (-not $startedAs) { $unread = $true }
    Write-Host "Listening on port $Port" -ForegroundColor Gray
    Write-Host "  process   : $(if ($owner) { $owner.ProcessName } else { '<unreadable>' }) (PID $id)" -ForegroundColor Gray
    Write-Host "  its path  : $(if ($path) { $path } else { '<unreadable>' })" -ForegroundColor Gray
    Write-Host "  expected  : $venvPython" -ForegroundColor Gray
}

if (-not $ours) {
    if ($unread) {
        Close-WithVerdict "NOT STOPPED." @(
            "Windows did not say how the process on port $Port was started, so it",
            "cannot be told whether it is Analyst AI. It may belong to another user.",
            "Not touching it."
        )
    }
    Close-WithVerdict "NOT STOPPED." @(
        "Port $Port is NOT held by this repository's server.",
        "Refusing to stop a process this tool did not start.",
        "If your server runs on another port, pass -Port <number>."
    )
}

# ---------------------------------------------------------------- #
# 3. Say what will be lost, because it cannot be recovered
# ---------------------------------------------------------------- #
# Conversations are held in memory and never written to disk - that is
# deliberate, per cui-compliance-constraints 2c, and it means stopping
# the server discards them. An analyst mid-analysis deserves to be told
# that before it happens rather than after.
$answer = ""
if (-not $Force) {
    Write-Host "Found this repository's server: PID $ours on port $Port." -ForegroundColor Green
    Write-Host ""
    Write-Host "Stopping it DISCARDS every open conversation." -ForegroundColor Yellow
    Write-Host "Conversations are held in memory and never written to disk," -ForegroundColor Yellow
    Write-Host "so they cannot be recovered. Project workspaces are on disk" -ForegroundColor Yellow
    Write-Host "and are unaffected." -ForegroundColor Yellow
    Write-Host ""
    # Enter stops it (operator, 2026-12-23): whoever clicked an icon named
    # Stop has said what they want. An answer that is neither yes nor Enter
    # is not taken for one, because the conversations cannot be recovered.
    $answer = "$(Read-Host "Press Enter to stop it, or type N and Enter to leave it running")".Trim()
}

# ---------------------------------------------------------------- #
# 4. Stop it
# ---------------------------------------------------------------- #
# The question can stand for hours, and Windows gives a process number out
# again. So the port is asked once more who holds it.
$holders = @(Get-Holders)
if ($holders.Count -gt 0 -and $holders -notcontains $ours) {
    Close-WithVerdict "NOT STOPPED." @(
        "Another process has taken port $Port since the question was asked.",
        "Analyst AI may have been started again. Run Stop once more."
    )
}
if ($holders.Count -gt 0 -and $answer -notmatch '^(y|yes)?$') {
    Close-WithVerdict "NOT STOPPED." @(
        "Analyst AI is still running, because you answered '$answer'."
    )
}

$refusal = $null
if ($holders.Count -gt 0) {
    try { Stop-Process -Id $ours -ErrorAction Stop }
    catch { $refusal = $_.Exception.Message }
}

# Confirm rather than assume. A stop that reports success while the
# port is still held is the failure this loop exists to catch.
$stopped = $false
foreach ($attempt in 1..20) {
    if (@(Get-Holders) -notcontains $ours) { $stopped = $true; break }
    Start-Sleep -Milliseconds 250
}

if ($stopped) {
    Close-WithVerdict "STOPPED." @(
        "Analyst AI is no longer running on port $Port.",
        "Its page in the browser stays open but no longer works. Close it."
    )
}
if ($refusal) {
    Close-WithVerdict "NOT STOPPED." @(
        "Analyst AI is still running. Windows refused to end it.",
        "Reason: $refusal"
    )
}
Close-WithVerdict "NOT STOPPED." @(
    "Analyst AI was told to stop, but still holds port $Port after 5 seconds.",
    "Run Stop once more, or close the window that Analyst AI was started in."
)
