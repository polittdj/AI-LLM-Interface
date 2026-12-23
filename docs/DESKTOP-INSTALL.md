# Desktop install — Windows

Puts **two** icons on your Desktop:

| Icon | What it does |
|---|---|
| **Analyst AI** | Starts the tool and opens the chat interface in your browser. |
| **Analyst AI - Stop** | Stops the server. It asks first, and Enter means yes. |

Two icons rather than one that toggles, deliberately: a toggle cannot
show its own state, so an analyst unsure whether the tool is running
would click it and find out by either starting it or killing it.
Stopping discards open conversations, which is the wrong thing to
discover by coin flip.

Everything runs on this machine. The server binds `127.0.0.1` only, so
nothing is reachable from the network.

## What it needs

- **Python 3.11 or newer** on `PATH`. If you run the portable Python
  tree, start the shortcut from a shell where that PATH is set.
- **No administrator rights.**
- **Microsoft Project** is optional. It is needed only to read `.mpp`
  files. Close it before adding one; the tool will not read a schedule
  while Project is open.

## Install

From the repository root, once:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1
```

Then double-click **Analyst AI** on your Desktop. The first run creates
a `.venv` and installs dependencies, so it takes a minute. Later runs
start immediately.

Installing again is safe — it overwrites both shortcuts rather than
duplicating them.

If port 5000 is already taken:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1 -Port 5001
```

The launcher makes a new session key each time it starts, unless
`FLASK_SECRET_KEY` is already set on your account. It is not written to
disk.

The schedule dashboard pages are legacy and off by default. To turn
them on, set `LEGACY_DASHBOARD_ENABLED=1` before starting the tool, and
`SCHEDULE_PARSER_ENABLED=1` as well for figures read from your file
rather than sample data. The Desktop icon does not see a variable set
in a PowerShell window, so start the launcher from that window, in the
repository root:

```powershell
$env:LEGACY_DASHBOARD_ENABLED = "1"
$env:SCHEDULE_PARSER_ENABLED = "1"
powershell -ExecutionPolicy Bypass -File scripts\Start-AnalystAI.ps1
```

Started that way the launcher still opens the chat. The upload page is
at the address its window prints, `http://127.0.0.1:5000` unless you
chose another port.

If you use those pages, click **End Session** there before you stop the
tool: files uploaded to them stay in the uploads folder until you do,
and End Session is reachable only while the pages are on. It removes
only the files of the browser session it is clicked in, and a later run
has a new session key unless `FLASK_SECRET_KEY` is set on your account.
So a file left by an earlier run cannot be seen or removed from inside
the tool, with the pages on or off. Delete it by hand from
`%TEMP%\asas_uploads`, or from the folder `UPLOAD_ROOT` names if you
have set that.

## Stopping it

Double-click **Analyst AI - Stop**, or close the launcher window, or
press Ctrl+C in it.

The Stop shortcut asks before it acts, because **stopping discards every
open conversation**. Conversations are held in memory and never written
to disk, so they cannot be recovered. Project workspaces live on disk
and are unaffected.

**Enter stops it; N and Enter leaves it running.** The last thing the
window says is what happened: **STOPPED**, **NOT STOPPED** with the reason,
or **NOT CONFIRMED** if something went wrong on the way. It stays open until
you press Enter again. The page in the browser stays open too, but no longer
works.

It also refuses to stop anything this repository did not start. It finds
whatever is listening on the port, looks whether that process was started
with this repository's own `.venv`, and does not touch it if it was not or
if Windows does not say — so it cannot take down an unrelated Python process that
happens to hold port 5000.

## Remove

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1 -Remove
```

Removes both shortcuts, and also the older **Schedule Forensics** icon
if you installed one before the tool was renamed.

## Run without a shortcut

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Start-AnalystAI.ps1
powershell -ExecutionPolicy Bypass -File scripts\Stop-AnalystAI.ps1
```

## The record of what left this computer

Every question that goes to the gateway, and every one that was refused, is
one line in a file: when, to which gateway, which model, how many bytes. No
question, no answer and nothing from a file is in it. The file is

`%LOCALAPPDATA%\AnalystAI-Log\ai-transactions.jsonl`

unless the variable `EGRESS_LOG_PATH` names another one. That folder stays
when you sign out and is not in OneDrive. Before 2026-12-23 the default was
the temporary folder, which on a remote desktop can go with the session. If
you name a place of your own, keep it outside OneDrive and outside this
repository.

## What it does and does not change

`-ExecutionPolicy Bypass` on that command line applies to **that one
process**. It does not change the machine's or your user's execution
policy — which is why no administrator rights are needed and why
nothing is left altered behind the shortcut.

The installer writes exactly one `.lnk` in your own Desktop folder,
resolved through `GetFolderPath` so a OneDrive-redirected Desktop is
handled correctly. It writes **no registry keys, installs no service,
and registers no scheduled task**. Per `CLAUDE.md §7` the tool coexists
with the workstation's management agents; it does not work around them.

Removing the shortcuts removes the install. The `.venv` inside the
repository folder can be deleted separately.

## Where things are

| | |
|---|---|
| Chat interface | `http://127.0.0.1:5000/chat` (`http://127.0.0.1:5000/` leads there while the legacy pages are off) |
| Legacy upload and dashboard pages | `http://127.0.0.1:5000/`, only when started with `LEGACY_DASHBOARD_ENABLED=1` |
| Gateway and key settings | the **Settings** drawer inside chat |

## Connecting an approved model

Endpoints live in `app/ai/approved_gateways.json`. That file is the only
place a remote endpoint can become eligible to receive CUI or
ITAR-controlled content — the settings UI selects from it and can never
create an entry at runtime.

Shipping an entry does not accredit it; only your own ATO does. What
opens an endpoint is your attestation in the Settings drawer.
`ato_reference` and `approving_authority` are for your audit record and
do not gate it. An entry that does not claim the classification you are
sending, or whose `accreditation_expires` has lapsed or cannot be read,
is refused whatever you attest. Fill the fields from your actual
authorization, not from anything this tool or its documentation
suggests.

Your API key is entered in the Settings drawer. It is written to the
server and never read back; the UI shows only a fingerprint.
