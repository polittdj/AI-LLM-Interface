"""Contract tests for the Windows desktop launcher.

The launcher is PowerShell and this container has no ``pwsh``, so these
cannot execute it. They assert the properties that make it safe to hand
to an analyst on a managed workstation — the ones whose violation would
not be obvious from reading the output.

The workstation this targets has **no local administrator rights** and
runs SentinelOne, SCCM, Intune, BigFix and Nessus (``CLAUDE.md §7``).
The tool's stated posture is that it coexists with those agents and does
not evade them, so a launcher that quietly installed a service, wrote a
registry key or changed the machine's execution policy would be a
compliance problem rather than a convenience.
"""

from __future__ import annotations

import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
LAUNCHER = SCRIPTS / "Start-ScheduleForensics.ps1"
INSTALLER = SCRIPTS / "Install-DesktopShortcut.ps1"

BOTH = (LAUNCHER, INSTALLER)


def _text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def _code_only(source: str) -> str:
    """Strip comment lines so a check tests the script, not its prose.

    Necessary and not merely tidy: these scripts document *why* they
    avoid ``$env:USERPROFILE\\Desktop`` and ``Set-ExecutionPolicy``, so a
    naive substring scan matches the explanation and reports a violation
    that does not exist. The same trap the JavaScript contract tests
    already document.

    Lines are dropped only where the whole line is a comment, which
    sidesteps reasoning about ``#`` inside a string.
    """
    return "\n".join(
        line for line in source.splitlines() if not line.strip().startswith("#")
    )


def _code(path: pathlib.Path) -> str:
    return _code_only(_text(path))


@pytest.mark.parametrize("path", BOTH, ids=lambda p: p.name)
def test_script_exists(path: pathlib.Path) -> None:
    assert path.is_file(), f"{path} is missing"
    assert path.stat().st_size > 0


# ---------------------------------------------------------------------------
# Nothing here may require, or quietly take, elevation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", BOTH, ids=lambda p: p.name)
def test_no_elevation_and_no_machine_wide_change(path: pathlib.Path) -> None:
    """The analyst cannot elevate, and the tool must not ask them to."""
    text = _code(path)
    forbidden = {
        "#Requires -RunAsAdministrator": "would demand rights the analyst does not have",
        "Set-ExecutionPolicy": "would change policy beyond this invocation",
        "New-Service": "would install a service",
        "Register-ScheduledTask": "would install a scheduled task",
        "HKLM:": "would write a machine-wide registry key",
        "HKEY_LOCAL_MACHINE": "would write a machine-wide registry key",
        "Start-Process -Verb RunAs": "would prompt for elevation",
    }
    for needle, why in forbidden.items():
        assert needle not in text, f"{path.name} uses {needle!r}: {why}"


def test_execution_policy_bypass_is_per_invocation_only() -> None:
    """``-ExecutionPolicy Bypass`` as an argument is scoped to one process.

    ``Set-ExecutionPolicy`` is not, which is the distinction between
    running a script and reconfiguring the workstation.
    """
    text = _code(INSTALLER)
    assert '"-ExecutionPolicy", "Bypass"' in text
    assert "Set-ExecutionPolicy" not in text


# ---------------------------------------------------------------------------
# CUI: the server is not reachable from the network
# ---------------------------------------------------------------------------


def test_launcher_only_ever_addresses_loopback() -> None:
    text = _code(LAUNCHER)
    assert "127.0.0.1" in text
    for exposed in ("0.0.0.0", "--host=0", "localhost:"):
        assert exposed not in text, f"launcher references {exposed!r}"


def test_app_entry_point_binds_loopback() -> None:
    """The launcher's promise is only as good as what it starts."""
    main = _code_only(_text(ROOT / "app" / "main.py"))
    assert 'host="127.0.0.1"' in main
    assert "0.0.0.0" not in main


def test_launcher_starts_the_real_entry_point() -> None:
    """``python -m app`` is the archived build's entry point, not this one."""
    text = _text(LAUNCHER)
    assert '"-m", "app.main"' in text


# ---------------------------------------------------------------------------
# Behaviour the analyst would notice only when it is wrong
# ---------------------------------------------------------------------------


def test_launcher_opens_the_chat_interface() -> None:
    """The chat surface is the one an analyst works in, not the upload page."""
    text = _text(LAUNCHER)
    assert "/chat" in text
    assert "/health" in text, "the readiness probe is what makes /chat safe to open"
    probe_at = text.index("/health")
    open_at = text.index('Start-Process "http://127.0.0.1:$Port/chat"')
    assert probe_at < open_at, (
        "opening the browser before the server answers shows a connection "
        "error on a tool that started correctly"
    )


def test_missing_java_is_a_warning_not_a_failure() -> None:
    """Java is needed only by the .mpp fallback.

    Excel, PDF, XER and XML need none of it, and neither does chat.
    Refusing to start over a dependency the session may never touch
    would block the workflows this launcher exists to reach.
    """
    text = _text(LAUNCHER)
    java_at = text.index("java -version")
    venv_at = text.index("Creating virtual environment")
    java_block = text[java_at:venv_at]
    assert "exit 1" not in java_block, "a missing JRE must not stop startup"
    assert "Excel, PDF, XER and XML are unaffected" in java_block


def test_launcher_reports_a_busy_port_rather_than_crashing() -> None:
    """Port 5000 is commonly taken on a managed workstation."""
    text = _text(LAUNCHER)
    assert "Get-NetTCPConnection" in text
    assert "already in use" in text


def test_installer_resolves_a_redirected_desktop() -> None:
    """Desktop is usually redirected into OneDrive on this workstation.

    ``$env:USERPROFILE\\Desktop`` then names a folder Windows no longer
    uses, and the shortcut lands somewhere the analyst never looks.
    """
    text = _code(INSTALLER)
    assert '[Environment]::GetFolderPath("Desktop")' in text
    assert "$env:USERPROFILE\\Desktop" not in text


def test_installer_is_reversible() -> None:
    """A shortcut the analyst cannot remove is a shortcut they resent."""
    text = _code(INSTALLER)
    assert "[switch]$Remove" in text
    assert "Remove-Item $linkPath" in text
