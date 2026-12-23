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

$global:made     = $Case
$global:asked    = 0
$global:holders  = switch ($Case) {
    'nothing listens'      { @() }
    'on another port'      { @() }
    'another one as well'  { @(77, 4242) }
    'not ours'             { @(77) }
    default                { @(4242) }
}
$global:ended    = @()
$global:slept    = 0
$global:replies  = [System.Collections.Queue]::new()
foreach ($one in $Answers.Split('|')) { $global:replies.Enqueue($one) }
$root = Split-Path -Parent (Split-Path -Parent $Script)
$global:ours = "`"$(Join-Path $root '.venv\Scripts\python.exe')`" -m app.main"

# A wrong argument has to be as wrong here as it is on Windows.
function Expect($What, $Given, $Wanted) {
    if ("$Given" -ne "$Wanted") { Write-Host "WRONG CALL: $What is '$Given'"; exit 99 }
}
function Get-NetTCPConnection {
    [CmdletBinding()] param($LocalPort, $State)
    Expect 'LocalPort' $LocalPort 5000
    Expect 'State' $State 'Listen'
    $global:asked += 1
    $late = $global:made -eq 'the second check breaks' -and $global:asked -eq 2
    if ($late -or $global:made -eq 'the check breaks') {
        Write-Error 'made-up fault' -Category NotSpecified
        return
    }
    if (-not $global:holders) {
        # What the cmdlet does when there is none: an error, and no answer.
        Write-Error 'No MSFT_NetTCPConnection objects found' -Category ObjectNotFound
        return
    }
    foreach ($one in $global:holders) { [pscustomobject]@{ OwningProcess = $one } }
}
function Get-Process {
    [CmdletBinding()] param($Id)
    if ($global:made -eq 'unreadable') {
        Write-Error 'Cannot find a process' -Category ObjectNotFound
        return
    }
    [pscustomobject]@{ Id = $Id; ProcessName = 'python'; Path = 'installed-python' }
}
function Get-CimInstance {
    [CmdletBinding()] param([Parameter(Position = 0)]$ClassName, $Filter)
    Expect 'ClassName' $ClassName 'Win32_Process'
    if ($global:made -eq 'unreadable') { Write-Error 'Access denied'; return }
    switch ($Filter) {
        'ProcessId=4242' { [pscustomobject]@{ CommandLine = $global:ours } }
        'ProcessId=77'   { [pscustomobject]@{ CommandLine = 'python notebook.py' } }
        "Name LIKE 'python%'" {
            [pscustomobject]@{ CommandLine = $null }
            [pscustomobject]@{ CommandLine = 'python notebook.py' }
            if ($global:made -eq 'on another port') {
                [pscustomobject]@{ CommandLine = "$($global:ours)" }
            }
        }
        default { Expect 'Filter' $Filter 'one that is known here' }
    }
}
function Stop-Process {
    [CmdletBinding()] param($Id)
    $global:ended += $Id
    if ($global:made -eq 'refused') { Write-Error 'Access is denied'; return }
    if ($global:made -notin 'will not die', 'dies slowly') {
        $global:holders = @($global:holders | Where-Object { $_ -ne $Id })
    }
}
function Start-Sleep {
    [CmdletBinding()] param($Milliseconds)
    $global:slept += $Milliseconds
    if ($global:made -eq 'dies slowly' -and $global:slept -ge 4000) { $global:holders = @() }
}
function Read-Host {
    param($Prompt)
    Write-Host "ASKED: $Prompt"
    if ($Prompt -like '*close*') { return '' }
    if ($global:made -eq 'ends by itself') { $global:holders = @() }
    if ($global:made -eq 'another took the port') { $global:holders = @(77) }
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
        ("on another port", ""),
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


@pytest.mark.parametrize(
    ("answer", "case"), [("", "nothing listens"), ("", "ends by itself"), ("n", "ends by itself")]
)
def test_one_that_is_not_running_ends_in_stopped(stop, answer: str, case: str) -> None:
    run = stop(answer, case)
    assert run.ended == ""
    assert run.verdict.startswith("STOPPED.")
    assert run.code == 0


@pytest.mark.parametrize("case", ["another one as well", "dies slowly"])
def test_ours_is_ended_and_no_other(stop, case: str) -> None:
    run = stop("", case)
    assert run.ended == "4242"
    assert run.verdict.startswith("STOPPED.")


def test_a_process_that_cannot_be_read_is_not_called_somebody_elses(stop) -> None:
    assert "cannot be told" in stop("", "unreadable").verdict


@pytest.mark.parametrize("case", ["the check breaks", "the second check breaks"])
def test_a_check_that_failed_is_not_taken_for_a_free_port(stop, case: str) -> None:
    """Nobody listening and a query that failed are both an error to Windows.

    And the window closes with the script: a fault was a flash of red.
    """
    run = stop("", case)
    assert run.ended == ""
    assert run.verdict.startswith("NOT CONFIRMED.")
    assert "made-up fault" in run.verdict
    assert run.code == 1
    assert run.lines[-1].startswith("ASKED: Press Enter to close")


@pytest.mark.parametrize("case", ["ours", "refused", "the check breaks"])
def test_force_asks_nothing(stop, case: str) -> None:
    run = stop("", case, force=True)
    assert not [line for line in run.lines if line.startswith("ASKED: ")]
    assert run.code == (0 if case == "ours" else 1)
