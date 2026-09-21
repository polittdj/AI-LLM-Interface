# Desktop install — Windows

Puts a **Schedule Forensics** icon on your Desktop. Double-clicking it
starts the tool and opens the analyst chat interface in your browser.

Everything runs on this machine. The server binds `127.0.0.1` only, so
nothing is reachable from the network.

## What it needs

- **Python 3.11 or newer** on `PATH`. If you run the portable Python
  tree, start the shortcut from a shell where that PATH is set.
- **No administrator rights.**
- **Java** is optional. It is used only by the `.mpp` fallback reader.
  Excel, PDF, XER and schedule XML do not need it, and neither does
  chat — the launcher warns and continues.

## Install

From the repository root, once:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1
```

Then double-click **Schedule Forensics** on your Desktop. The first run
creates a `.venv` and installs dependencies, so it takes a minute. Later
runs start immediately.

If port 5000 is already taken:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1 -Port 5001
```

## Remove

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1 -Remove
```

## Run without a shortcut

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Start-ScheduleForensics.ps1
```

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

Removing the shortcut removes the install. The `.venv` inside the
repository folder can be deleted separately.

## Where things are

| | |
|---|---|
| Chat interface | `http://127.0.0.1:5000/chat` |
| Upload and dashboard | `http://127.0.0.1:5000/` |
| Gateway and key settings | the **Settings** drawer inside chat |

## Connecting an approved model

Endpoints live in `app/ai/approved_gateways.json`. That file is the only
place a remote endpoint can become eligible to receive CUI or
ITAR-controlled content — the settings UI selects from it and can never
create an entry at runtime.

An entry stays **inert** until `ato_reference`, `approving_authority`
and `accreditation_expires` carry real values. Shipping an entry does
not accredit it; only your own ATO does. Until those fields are filled
in, the registry refuses to route controlled content to it and states
why. Fill them from your actual authorization — not from anything this
tool or its documentation suggests.

Your API key is entered in the Settings drawer. It is written to the
server and never read back; the UI shows only a fingerprint.
