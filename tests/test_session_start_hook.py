"""Contract tests for the SessionStart hook.

The hook is bash, so nothing in the Python suite exercises it directly.
These assertions cover the ways it can fail *silently* — which is the
only way it can fail badly, because a hook that runs and injects the
wrong thing looks exactly like a hook that worked.

The one that matters most is the §0 range match. Rename that heading in
``docs/STATE/HANDOFF.md`` and ``sed`` selects nothing: the hook still
exits 0, still prints the measured head, and quietly stops injecting the
"falsify this document before you trust it" block that is the whole
reason it exists.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import stat
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "session-start.sh"
SETTINGS = ROOT / ".claude" / "settings.json"
HANDOFF = ROOT / "docs" / "STATE" / "HANDOFF.md"

# Kept identical to the selector inside the hook. If one changes without
# the other, test_section_zero_selector_matches_the_hook fails.
SECTION_ZERO = re.compile(r"^## 0\. VERIFY FIRST.*?^---$", re.MULTILINE | re.DOTALL)


def _hook_source() -> str:
    return HOOK.read_text(encoding="utf-8")


def test_hook_exists_and_is_executable() -> None:
    assert HOOK.is_file(), f"{HOOK} is missing"
    mode = HOOK.stat().st_mode
    assert mode & stat.S_IXUSR, "hook is not executable; the harness will not run it"


def test_hook_is_valid_bash() -> None:
    """Nothing else in CI parses this file before it runs for real."""
    result = subprocess.run(
        ["bash", "-n", str(HOOK)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, f"hook failed to parse:\n{result.stderr}"


def test_settings_registers_the_hook_at_its_real_path() -> None:
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    entries = settings["hooks"]["SessionStart"]
    commands = [h["command"] for entry in entries for h in entry["hooks"]]
    assert any(
        c.endswith(".claude/hooks/session-start.sh") for c in commands
    ), f"no SessionStart entry points at the hook; got {commands}"
    assert "permissions" in settings, "merging hooks must not drop the permissions block"


def test_hook_does_nothing_outside_the_remote_container() -> None:
    """The local workstation runs a portable runtime tree.

    Pointing this hook's ``pip`` at it would be actively harmful, so the
    guard is not a nicety.
    """
    src = _hook_source()
    assert 'if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then' in src
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
    result = subprocess.run(
        ["bash", str(HOOK)], capture_output=True, text=True, env=env, check=False
    )
    assert result.returncode == 0
    assert result.stdout == "", f"guard leaked context: {result.stdout!r}"


def test_installer_output_goes_to_stderr() -> None:
    """SessionStart stdout is injected into the session's context.

    Without the redirect, every future session would open with fifty-odd
    lines of pip chatter occupying its context window.
    """
    src = _hook_source()
    assert "} >&2" in src, "the pip block is not redirected to stderr"
    install_at = src.index("python3 -m pip install")
    redirect_at = src.index("} >&2")
    assert install_at < redirect_at, "the redirect must enclose the install block"


def test_both_documented_pip_traps_are_worked_around() -> None:
    """HANDOFF.md §5. Trap 1 installs nothing; Trap 2 breaks four PDF tests."""
    src = _hook_source()
    assert "--ignore-installed blinker" in src, "Trap 1 workaround missing"
    assert "--ignore-installed cffi cryptography" in src, "Trap 2 workaround missing"


def test_section_zero_selector_matches_the_hook() -> None:
    """The hook selects §0 by range, not by line count."""
    src = _hook_source()
    assert "sed -n '/^## 0\\. VERIFY FIRST/,/^---$/p'" in src
    assert "head -100" not in src, "a fixed line count drops §0 the moment text is added above it"


def test_section_zero_is_still_selectable_from_the_handoff() -> None:
    """The regression this whole unit exists to prevent.

    A silent empty selection injects a hook with no falsification block,
    which is worse than no hook: the session gets an authoritative
    preamble and no instruction to doubt it.
    """
    match = SECTION_ZERO.search(HANDOFF.read_text(encoding="utf-8"))
    assert match is not None, (
        "§0 no longer matches the hook's selector — the falsification "
        "block would be silently omitted from every future session"
    )
    block = match.group(0)
    assert "git rev-parse origin/main" in block
    assert "git rev-list --count origin/main" in block
    assert len(block.splitlines()) > 20, "§0 matched but is suspiciously short"


def test_hook_warns_rather_than_trusting_a_shallow_clone() -> None:
    """A commit count off a shallow clone is wrong, and wrong confidently."""
    src = _hook_source()
    assert "--is-shallow-repository" in src
    assert "SHALLOW CLONE" in src


@pytest.mark.parametrize("flag", ["set -e", "async"])
def test_hook_neither_aborts_the_session_nor_runs_detached(flag: str) -> None:
    """``set -e`` would kill a session over a transient install failure.

    Async mode would let the session start before dependencies land,
    which is the exact race this hook exists to close.
    """
    assert flag not in _hook_source()
