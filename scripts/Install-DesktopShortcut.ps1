# Analyst AI — desktop shortcut installer
#
# Creates TWO shortcuts on the current user's Desktop:
#   "<name>"        starts the tool and opens the chat interface
#   "<name> - Stop" stops the server this repository started
#
# Usage (run once, from the repository root):
#   powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1
#
# Requires no administrator rights and makes no machine-wide change.
# It writes exactly two .lnk files inside the current user's own Desktop
# folder. No registry keys, no scheduled task, no service, no change to
# the machine's execution policy — per CLAUDE.md 7 this tool coexists
# with the workstation's management agents rather than working around
# them. Remove both by re-running with -Remove.
#
# WHY TWO ICONS RATHER THAN ONE THAT TOGGLES
#
# A single toggle cannot show its own state. An analyst who is unsure
# whether the tool is running clicks it and finds out by either starting
# it or killing it, and killing it discards every open conversation,
# which are held in memory and never written to disk. A coin flip is the
# wrong interaction for an irreversible action. Two icons always do what
# they say.

[CmdletBinding()]
param(
    [string]$ShortcutName = "Analyst AI",
    [int]$Port = 5000,
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = Split-Path -Parent $scriptDir
$launcher  = Join-Path $scriptDir "Start-AnalystAI.ps1"
$stopper   = Join-Path $scriptDir "Stop-AnalystAI.ps1"

# GetFolderPath, not $env:USERPROFILE\Desktop. On a managed workstation
# the Desktop is commonly redirected into OneDrive, and the literal
# path then points at a folder Windows is no longer using — the
# shortcut lands somewhere the analyst never sees.
$desktop  = [Environment]::GetFolderPath("Desktop")
$startLnk = Join-Path $desktop "$ShortcutName.lnk"
$stopLnk  = Join-Path $desktop "$ShortcutName - Stop.lnk"

# Named "Schedule Forensics" before the 2026-09-22 repositioning. Cleaned
# up on -Remove so an analyst who installed the old one is not left with
# an orphan icon pointing at a script that still works but is no longer
# what the product is called.
$legacyLnk = Join-Path $desktop "Schedule Forensics.lnk"

if ($Remove) {
    $removed = 0
    foreach ($path in @($startLnk, $stopLnk, $legacyLnk)) {
        if (Test-Path $path) {
            Remove-Item $path -Force
            Write-Host "Removed: $path" -ForegroundColor Green
            $removed++
        }
    }
    if ($removed -eq 0) {
        Write-Host "Nothing to remove on the Desktop." -ForegroundColor Yellow
    }
    exit 0
}

foreach ($required in @($launcher, $stopper)) {
    if (-not (Test-Path $required)) {
        Write-Host "ERROR: script not found at $required" -ForegroundColor Red
        Write-Host "       Run this from the repository you cloned." -ForegroundColor Red
        exit 1
    }
}

if (-not (Test-Path $desktop)) {
    Write-Host "ERROR: could not resolve a Desktop folder for this user." -ForegroundColor Red
    exit 1
}

$powershellExe = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"

function New-ToolShortcut {
    param(
        [string]$LinkPath,
        [string]$ScriptPath,
        [string]$Description,
        [string]$Icon
    )

    # -ExecutionPolicy Bypass applies to THIS invocation only. It does
    # not alter the machine or user execution policy, which is why no
    # administrator rights are needed and why nothing is left changed
    # behind the shortcut.
    $arguments = @(
        "-NoProfile"
        "-ExecutionPolicy", "Bypass"
        "-File", "`"$ScriptPath`""
        "-Port", "$Port"
    ) -join " "

    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($LinkPath)
    $shortcut.TargetPath       = $powershellExe
    $shortcut.Arguments        = $arguments
    $shortcut.WorkingDirectory = $repoRoot
    $shortcut.Description      = $Description
    # A stock system icon, so the shortcut does not look like a loose
    # script. The exact glyph for an index varies between Windows
    # versions; replace this with a path to a .ico to brand it.
    $shortcut.IconLocation     = $Icon
    $shortcut.Save()
}

New-ToolShortcut -LinkPath $startLnk -ScriptPath $launcher `
    -Description "Start Analyst AI (runs on this machine only)" `
    -Icon "$env:SystemRoot\System32\shell32.dll,44"

New-ToolShortcut -LinkPath $stopLnk -ScriptPath $stopper `
    -Description "Stop Analyst AI, if this repository started it" `
    -Icon "$env:SystemRoot\System32\shell32.dll,27"

Write-Host ""
Write-Host "Created two shortcuts on your Desktop:" -ForegroundColor Green
Write-Host "  $ShortcutName" -ForegroundColor Green
Write-Host "      starts : $launcher" -ForegroundColor Gray
Write-Host "      opens  : http://127.0.0.1:$Port/chat" -ForegroundColor Gray
Write-Host "  $ShortcutName - Stop" -ForegroundColor Green
Write-Host "      stops  : the server on port $Port, and only if this" -ForegroundColor Gray
Write-Host "               repository started it" -ForegroundColor Gray
Write-Host ""
Write-Host "Double-click the first one. First run installs dependencies" -ForegroundColor Cyan
Write-Host "and takes a minute." -ForegroundColor Cyan
Write-Host ""
Write-Host "Stopping discards open conversations - they are held in memory" -ForegroundColor Yellow
Write-Host "and never written to disk. The Stop shortcut asks first." -ForegroundColor Yellow
Write-Host ""
Write-Host "To remove both: re-run this script with -Remove" -ForegroundColor Gray
Write-Host ""
