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
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
LAUNCHER = SCRIPTS / "Start-AnalystAI.ps1"
STOPPER = SCRIPTS / "Stop-AnalystAI.ps1"
INSTALLER = SCRIPTS / "Install-DesktopShortcut.ps1"

BOTH = (LAUNCHER, STOPPER, INSTALLER)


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


def test_launcher_does_not_advertise_a_reader_that_does_not_exist() -> None:
    """The banner said "Java present (.mpp fallback available)".

    There is no such fallback: ``BUILD-PLAN.md §2.3`` locks MPXJ out and
    nothing under ``app/`` imports it. An analyst told a reader is
    available spends the afternoon looking for why it does not read.
    If a Java reader is ever built, this test changes in that commit.
    """
    text = _text(LAUNCHER).lower()
    for absent in ("java", "mpxj", "fallback"):
        assert absent not in text, f"the launcher mentions {absent!r}"


def test_launcher_supplies_the_secret_key_the_server_refuses_to_start_without() -> None:
    """``create_app()`` raises without ``FLASK_SECRET_KEY``.

    Until 2026-12-21 no script set it while the README said the launcher
    did, so a stock desktop launch ended at "the server stopped during
    startup". The key must be set before the process that needs it is
    started, must not replace one the operator already set, and must not
    be written or printed.
    """
    code = _code(LAUNCHER)
    guard = "if ([string]::IsNullOrWhiteSpace($env:FLASK_SECRET_KEY)) {"
    assert guard in code
    body = code.split(guard, 1)[1].split("\n}", 1)[0]
    assert "RandomNumberGenerator" in body
    assert "$env:FLASK_SECRET_KEY =" in body
    assert code.count("$env:FLASK_SECRET_KEY =") == 1, "set outside the guard"
    assert code.index(guard) < code.index("Start-Process -FilePath $venvPython")
    for leak in ("Write-Host", "Out-File", "Set-Content", "Add-Content"):
        assert leak not in body, f"the key block uses {leak}"


def test_launcher_leaves_both_dashboard_switches_to_the_operator() -> None:
    """Operator ruling 2026-12-22: "i don't want the legacy dashboard."

    From #128 until then the launcher set ``SCHEDULE_PARSER_ENABLED`` when
    it was unset, so that a schedule dropped on the dashboard was read
    through Microsoft Project, and this test pinned that. The dashboard
    is now off unless ``LEGACY_DASHBOARD_ENABLED`` is set, and the chat
    reads an ``.mpp`` without either variable, so the launcher touches
    neither: whoever wants the pages back sets both before starting it,
    and the server inherits what they set. The test after this one holds
    the launcher to that, as far as it can be held here.

    Each name must still be a switch the application reads, or this
    would pass on a misspelling.
    """
    from app.config import Config

    switches = {
        "SCHEDULE_PARSER_ENABLED": Config.is_real_parser_enabled,
        "LEGACY_DASHBOARD_ENABLED": Config.is_legacy_dashboard_enabled,
    }
    code = _code(LAUNCHER)
    for name, is_enabled in switches.items():
        assert name not in code, f"the launcher sets or reads {name}"
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv(name, raising=False)
            assert not is_enabled()
            patch.setenv(name, "1")
            assert is_enabled()


def test_the_server_is_started_in_the_environment_the_launcher_has() -> None:
    """Everything the launcher hands the server, it hands through the environment.

    The port and the session key it sets itself, and whatever the
    operator set before starting it: ``LEGACY_DASHBOARD_ENABLED`` and
    ``SCHEDULE_PARSER_ENABLED`` reach the server only because
    ``Start-Process`` gives the new process the launcher's own
    environment. Microsoft's page for the cmdlet says that is the default,
    that ``-UseNewEnvironment`` starts the process with its own variables
    instead, and that ``-Environment`` replaces or removes the ones it
    names. With ``-UseNewEnvironment`` added, every test in this module
    still passed (review, 2026-12-23).

    PowerShell cannot be run here, so what is pinned is the statement and
    not the inheritance: the parameters it has are these five and no
    other, spelled this way, with nothing splatted in. A list of forbidden
    names would miss another spelling of one: the same page gives
    parameters aliases, ``-nnw`` for ``-NoNewWindow`` among them.
    """
    code = _code(LAUNCHER)
    start = "Start-Process -FilePath $venvPython"
    assert code.count(start) == 1

    statement: list[str] = []
    for line in code[code.index(start) :].splitlines():
        statement.append(line)
        if not line.rstrip().endswith("`"):
            break
    # Quoted text is an argument, not a parameter: "-m" is Python's.
    bare = re.sub(r'"[^"]*"', '""', "\n".join(statement))

    assert not re.search(r"@[A-Za-z_]", bare), "a splatted hashtable can carry any parameter"
    assert set(re.findall(r"(?<![\w$])-([A-Za-z]+)", bare)) == {
        "FilePath",
        "ArgumentList",
        "WorkingDirectory",
        "PassThru",
        "NoNewWindow",
    }


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, 5000), ("", 5000), ("  ", 5000), ("5001", 5001), (" 5001 ", 5001)],
)
def test_server_binds_the_port_the_launcher_names(
    monkeypatch: pytest.MonkeyPatch, value: str | None, expected: int
) -> None:
    """``-Port`` reaches ``app.run``, not only the launcher's own probe.

    Asserted on the call, not on the resolver: the resolver existing
    proves nothing if ``main`` goes on passing a literal.
    """
    import app.main as entry

    if value is None:
        monkeypatch.delenv("FLASK_RUN_PORT", raising=False)
    else:
        monkeypatch.setenv("FLASK_RUN_PORT", value)
    bound: dict[str, object] = {}

    class _App:
        def run(self, **kwargs: object) -> None:
            bound.update(kwargs)

    monkeypatch.setattr(entry, "create_app", _App)
    entry.main()
    assert bound["port"] == expected
    assert bound["host"] == "127.0.0.1"


@pytest.mark.parametrize("value", ["abc", "0", "65536", "-1", "50.5", "²"])
def test_a_port_that_is_not_one_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    import app.main as entry

    monkeypatch.setenv("FLASK_RUN_PORT", value)
    with pytest.raises(SystemExit) as excinfo:
        entry.resolve_port()
    assert "not a port number" in str(excinfo.value)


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
    """A shortcut the analyst cannot remove is a shortcut they resent.

    Asserted as a property rather than by matching the variable the
    removal happens to use. This test previously pinned the literal
    ``Remove-Item $linkPath``, which broke the moment removal became a
    loop over several shortcuts — a rename, not a regression. A contract
    test that fails on a refactor it should not care about teaches the
    next reader to edit the test until it passes.
    """
    text = _code(INSTALLER)
    assert "[switch]$Remove" in text
    assert "Remove-Item" in text
    assert "-Force" in text


def test_installer_removes_every_shortcut_it_creates() -> None:
    """Including the pre-repositioning name.

    The installer was renamed from "Schedule Forensics" on 2026-09-22.
    An analyst who ran the old one has an icon on their Desktop that
    ``-Remove`` would otherwise leave behind, pointing at a script that
    still runs — an orphan that outlives the uninstall.
    """
    text = _code(INSTALLER)
    assert "$startLnk" in text
    assert "$stopLnk" in text
    assert "$legacyLnk" in text
    assert "Schedule Forensics.lnk" in text
    # All three reachable from the -Remove path, not merely defined.
    removal = text.split("if ($Remove)", 1)[1].split("exit 0", 1)[0]
    for name in ("$startLnk", "$stopLnk", "$legacyLnk"):
        assert name in removal, f"{name} is never removed"


def test_the_stopper_refuses_a_process_it_did_not_start() -> None:
    """The property that makes a Stop icon safe to double-click.

    ``Stop-Process -Name python`` would kill every Python the analyst
    owns — unrelated notebooks, corporate tooling, other checkouts of
    this repository. The stopper resolves the port's owning process and
    compares its executable against this repository's own virtualenv
    before touching anything.
    """
    text = _code(STOPPER)
    assert "Get-NetTCPConnection" in text
    assert "OwningProcess" in text
    assert "$venvPython" in text
    assert "Refusing to stop a process this tool did not start" in text
    # Name-based killing is the trap; it must not appear at all.
    assert "-Name python" not in text
    assert "Stop-Process -Name" not in text


def test_the_stopper_knows_its_server_by_command_line_as_well_as_by_path() -> None:
    """The path alone refused every time on Windows.

    A virtual environment's ``python.exe`` there starts the installed Python
    and waits. Measured on the workstation 2026-12-22: the process holding
    the port ran from ``AppData\\Local\\Programs\\Python`` with the command
    line ``"<repository>\\.venv\\Scripts\\python.exe" -m app.main``.
    """
    text = _code(STOPPER)
    assert "$Path -eq $venvPython" in text
    assert "CommandLine" in text
    assert '"`"$venvPython`" -m app.main"' in text
    # What the launcher starts has to be what the stopper looks for.
    assert '-FilePath $venvPython' in _code(LAUNCHER)
    assert '@("-m", "app.main")' in _code(LAUNCHER)


def test_the_stopper_never_closes_before_it_can_be_read() -> None:
    """A refusal that flashes past looks like a stop that worked."""
    text = _code(STOPPER)
    assert text.count("exit ") == 1, "an exit that skips Close-Script"
    assert 'Read-Host "Press Enter to close"' in text


@pytest.mark.parametrize("path", BOTH, ids=lambda p: p.name)
def test_what_the_scripts_run_is_plain_ascii(path: pathlib.Path) -> None:
    """Windows PowerShell 5.1 reads a file without a byte order mark as ANSI.

    A long dash in UTF-8 then ends in a curly quote, which PowerShell takes
    for a quote: in a comment nothing happens, in a string the string ends.
    """
    assert _code(path).isascii()


def test_the_stopper_warns_that_conversations_are_lost() -> None:
    """Conversations are memory-only, so stopping is irreversible.

    ``cui-compliance-constraints §2c`` is why they are never written to
    disk; the consequence is that a stop discards them. An analyst
    mid-analysis is told before it happens, not after.
    """
    text = _code(STOPPER)
    assert "DISCARDS every open conversation" in text
    assert "Read-Host" in text
    assert "[switch]$Force" in text


def test_the_stopper_verifies_the_port_actually_freed() -> None:
    """Reporting success while the port is still held is the failure."""
    text = _code(STOPPER)
    assert "$stopped" in text
    assert "still holds port" in text


def test_a_missing_server_is_not_an_error() -> None:
    """Double-clicking Stop twice must not look like a fault."""
    text = _code(STOPPER)
    assert "already stopped" in text
