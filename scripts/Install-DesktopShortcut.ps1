# Schedule Forensics — desktop shortcut installer
#
# Creates a single shortcut on the current user's Desktop that starts
# the tool and opens the chat interface.
#
# Usage (run once, from the repository root):
#   powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1
#
# Requires no administrator rights and makes no machine-wide change.
# It writes exactly one .lnk file inside the current user's own Desktop
# folder. No registry keys, no scheduled task, no service, no change to
# the machine's execution policy — per CLAUDE.md 7 this tool coexists
# with the workstation's management agents rather than working around
# them. Remove it by deleting the shortcut.

[CmdletBinding()]
param(
    [string]$ShortcutName = "Schedule Forensics",
    [int]$Port = 5000,
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot  = Split-Path -Parent $scriptDir
$launcher  = Join-Path $scriptDir "Start-ScheduleForensics.ps1"

# GetFolderPath, not $env:USERPROFILE\Desktop. On a managed workstation
# the Desktop is commonly redirected into OneDrive, and the literal
# path then points at a folder Windows is no longer using — the
# shortcut lands somewhere the analyst never sees.
$desktop = [Environment]::GetFolderPath("Desktop")
$linkPath = Join-Path $desktop "$ShortcutName.lnk"

if ($Remove) {
    if (Test-Path $linkPath) {
        Remove-Item $linkPath -Force
        Write-Host "Removed: $linkPath" -ForegroundColor Green
    } else {
        Write-Host "Nothing to remove at: $linkPath" -ForegroundColor Yellow
    }
    exit 0
}

if (-not (Test-Path $launcher)) {
    Write-Host "ERROR: launcher not found at $launcher" -ForegroundColor Red
    Write-Host "       Run this from the repository you cloned." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path $desktop)) {
    Write-Host "ERROR: could not resolve a Desktop folder for this user." -ForegroundColor Red
    exit 1
}

# -ExecutionPolicy Bypass applies to THIS invocation only. It does not
# alter the machine or user execution policy, which is why no
# administrator rights are needed and why nothing is left changed
# behind the shortcut.
$arguments = @(
    "-NoProfile"
    "-ExecutionPolicy", "Bypass"
    "-File", "`"$launcher`""
    "-Port", "$Port"
) -join " "

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath       = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$shortcut.Arguments        = $arguments
$shortcut.WorkingDirectory = $repoRoot
$shortcut.Description      = "Local schedule forensics and analyst chat (runs on this machine only)"
# A stock system icon, so the shortcut does not look like a loose
# script. Replace this one line with a path to a .ico to brand it.
$shortcut.IconLocation     = "$env:SystemRoot\System32\shell32.dll,44"
$shortcut.Save()

Write-Host ""
Write-Host "Created: $linkPath" -ForegroundColor Green
Write-Host "  starts : $launcher" -ForegroundColor Gray
Write-Host "  opens  : http://127.0.0.1:$Port/chat" -ForegroundColor Gray
Write-Host ""
Write-Host "Double-click it. First run installs dependencies and takes a minute." -ForegroundColor Cyan
Write-Host "To remove: re-run this script with -Remove" -ForegroundColor Gray
Write-Host ""
