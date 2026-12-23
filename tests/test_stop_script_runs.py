"""``scripts/Stop-AnalystAI.ps1``, run and not only read.

On 2026-12-23 the operator clicked the Stop icon several times and Analyst
AI kept running. The script asked ``Stop it? (y/N)``, where Enter means no,
said "Left running." and then asked for Enter again to close. Every test of
it at that time looked for words in its text, and all of them passed.

Here the script runs in PowerShell against a made-up port. What it asks
Windows (who listens, which process that is, how it was started) and what it
does (ending it) are functions of a harness, so no process is ever ended.
**Not covered**: Windows PowerShell 5.1, the real cmdlets, and the shortcut's
window. Those are for the workstation.
"""

from __future__ import annotations

import dataclasses
import os
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "Stop-AnalystAI.ps1"

HARNESS = r"""
param([string]$Script, [string]$Answers, [string]$Case, [switch]$Force)

$global:made    = $Case
$global:held    = $Case -ne 'nothing listens'
$global:holder  = 4242
$global:ended   = @()
$global:replies = [System.Collections.Queue]::new()
foreach ($one in $Answers.Split('|')) { $global:replies.Enqueue($one) }
$root = Split-Path -Parent (Split-Path -Parent $Script)
$global:python = Join-Path $root '.venv\Scripts\python.exe'

function Get-NetTCPConnection {
    [CmdletBinding()] param($LocalPort, $State)
    if ($global:made -eq 'the check breaks' ) { throw 'made-up fault' }
    if ($global:held) { [pscustomobject]@{ OwningProcess = $global:holder } }
}
function Get-Process {
    [CmdletBinding()] param($Id)
    if ($global:made -eq 'unreadable') { return }
    [pscustomobject]@{ Id = $Id; ProcessName = 'python'; Path = 'installed-python' }
}
function Get-CimInstance {
    [CmdletBinding()] param($ClassName, $Filter)
    $line = "`"$($global:python)`" -m app.main"
    if ($global:made -eq 'not ours') { $line = 'python notebook.py' }
    [pscustomobject]@{ CommandLine = $line }
}
function Stop-Process {
    [CmdletBinding()] param($Id)
    $global:ended += $Id
    if ($global:made -eq 'refused') { throw 'Access is denied' }
    if ($global:made -ne 'will not die') { $global:held = $false }
}
function Start-Sleep { [CmdletBinding()] param($Milliseconds) }
function Read-Host {
    param($Prompt)
    Write-Host "ASKED: $Prompt"
    if ($Prompt -like '*close*') { return '' }
    if ($global:made -eq 'ends by itself') { $global:held = $false }
    if ($global:made -eq 'another took the port') { $global:holder = 77 }
    $global:replies.Dequeue()
}

if ($Force) { & $Script -Force } else { & $Script }
$code = $LASTEXITCODE
Write-Host "ENDED: $($global:ended -join ',')"
exit $code
"""


@dataclasses.dataclass(frozen=True)
class Run:
    lines: list[str]
    ended: str
    code: int

    @property
    def verdict(self) -> str:
        """The last thing said before the window waits to be closed."""
        said = "\n".join(self.lines).split("ASKED: Press Enter to close")[0]
        return said.strip().split("\n\n")[-1].strip()


@pytest.fixture(scope="session")
def powershell() -> str:
    found = os.environ.get("PWSH") or shutil.which("pwsh") or shutil.which("powershell")
    if found:
        return found
    if os.environ.get("CI"):
        pytest.fail("the CI runner has no PowerShell, so nothing runs the Stop script")
    pytest.skip("no PowerShell here (PWSH can name one); CI runs these")


@pytest.fixture()
def stop(powershell: str, tmp_path: pathlib.Path):
    harness = tmp_path / "harness.ps1"
    harness.write_text(HARNESS, encoding="ascii")

    def _stop(answer: str = "", case: str = "ours", *, force: bool = False) -> Run:
        done = subprocess.run(
            [
                powershell, "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(harness),
                "-Script", str(SCRIPT), "-Answers", answer, "-Case", case,
                *(["-Force"] if force else []),
            ],
            capture_output=True, text=True, timeout=120, check=False,
        )
        lines = done.stdout.splitlines()
        ended = [line for line in lines if line.startswith("ENDED: ")]
        assert ended, f"the script took the harness down:\n{done.stdout}{done.stderr}"
        return Run(
            lines=[line for line in lines if not line.startswith("ENDED: ")],
            ended=ended[-1].removeprefix("ENDED: "),
            code=done.returncode,
        )

    return _stop


@pytest.mark.parametrize("answer", ["", "  ", "y", "Y", "yes"])
def test_enter_stops_it(stop, answer: str) -> None:
    run = stop(answer)
    assert run.ended == "4242"
    assert run.verdict.startswith("STOPPED.")
    assert run.code == 0


@pytest.mark.parametrize("answer", ["n", "N", "no", " n", "what?"])
def test_any_other_answer_leaves_it_running_and_says_so(stop, answer: str) -> None:
    """Conversations cannot be recovered, so an unclear answer is not a yes."""
    run = stop(answer)
    assert run.ended == ""
    assert run.verdict.startswith("NOT STOPPED.")
    assert "still running" in run.verdict


def test_the_question_says_what_enter_does(stop) -> None:
    asked = [line for line in stop("n").lines if line.startswith("ASKED: ")]
    assert "Enter" in asked[0] and "stop" in asked[0]
    assert "N" in asked[0]


@pytest.mark.parametrize(
    ("case", "ended"),
    [
        ("not ours", ""),
        ("unreadable", ""),
        ("refused", "4242"),
        ("will not die", "4242"),
        ("another took the port", ""),
    ],
)
def test_whatever_did_not_stop_ends_in_not_stopped(stop, case: str, ended: str) -> None:
    run = stop("", case)
    assert run.ended == ended
    assert run.verdict.startswith("NOT STOPPED.")
    assert run.code == 1
    assert run.lines[-1].startswith("ASKED: Press Enter to close")


def test_the_reason_windows_gave_is_shown(stop) -> None:
    assert "Access is denied" in stop("", "refused").verdict


@pytest.mark.parametrize("case", ["nothing listens", "ends by itself"])
def test_one_that_is_not_running_ends_in_stopped(stop, case: str) -> None:
    run = stop("", case)
    assert run.ended == ""
    assert run.verdict.startswith("STOPPED.")
    assert run.code == 0


def test_a_fault_of_the_script_is_told_and_waits_to_be_read(stop) -> None:
    """The window closes with the script: a fault was a flash of red."""
    run = stop("", "the check breaks")
    assert run.verdict.startswith("NOT CONFIRMED.")
    assert "made-up fault" in run.verdict
    assert run.code == 1
    assert run.lines[-1].startswith("ASKED: Press Enter to close")


@pytest.mark.parametrize("case", ["ours", "refused", "the check breaks"])
def test_force_asks_nothing(stop, case: str) -> None:
    run = stop("", case, force=True)
    assert not [line for line in run.lines if line.startswith("ASKED: ")]
    assert run.code == (0 if case == "ours" else 1)
