# Unit B: a read is given up for silence, not for time

Corrected 2026-12-23 after three agents attacked its first version, `unit_B.md`, which was not kept. Written against commit `0108a3f`, the last one of the branch that was merged as #137 (`e74934d`); "Unit A" is that pull request. **An agent's design, not built in this repository.** Paths are relative to the repository, line numbers are those of that commit.

How sure each thing is:

- **run**: run here, on stand-ins for Microsoft Project and Windows.
- **read**: read in the code. What carries no mark is this.
- **not checked**: only the workstation can settle it (section 9). **Nothing in this unit has run on Microsoft Project.**

The change was made in a private copy, and the code in section 4 is taken from there. That copy was not kept, and neither were the stand-ins for its longer runs: section 4 has the code and section 6 the tests. The task calendars were read after it was written (#138), and `com_parser.py`, `check.py`, `mpp.py` and `schedule.py` changed with them: hold sections 4.5 to 4.7 against the code as it is. The questions about calendars go through the same one place, so the clock covers them in the phase "reading".

Sections 1 to 3 are for reading, 4 to 8 for building, 9 and 10 for the hand-over.

## In short

Today a read gets five minutes in all. From now on it is given up when Project has answered **nothing** for 3 minutes while it starts, 5 while it opens the file, 2 while the file is read or 4 while Project is closed, and after 60 minutes in any case.

The waiting loop itself stood up to all three attacks. What surrounds it did not: a file that had been read whole was thrown away, the reader could close the analyst's own file unsaved, and what was left behind was not said. That is repaired.

What the repair was held against, all on stand-ins (run):

- 991 tests in the files that touch the reader pass, 4 are skipped with a reason, `ruff` is clean. The whole suite was not run.
- The unit was built a second time from this document alone, and passes the same 500 tests of the reader, the session, the check and the drill.
- 61 deliberate breakages: 60 caught, and the one that changes nothing survived.
- One fault at each of the 27 questions of a small read, in eleven kinds (blocked, busy or dead; for 100 seconds or for good; with and without a window; an ending that fails). A leveling setting left off and a Project left running were said in every case. Today's code asks 25 questions there, and leaves up to 15 of the one and all 25 of the other unsaid.
- 120 random worlds: no wrong process ended, no "ended" that was untrue. 240 more in which the analyst's file may land in the tool's Project: it was never closed, quit over or hidden, the first second and a half after it lands left out.
- Nine healthy reads with one very slow answer or many busy spells: every one that today's code reads is read, and one that it loses.

## 1. What was wrong, and is corrected

1. **A file read whole was thrown away when closing took longer than the clock** (two agents). The schedule is now put aside at the last answer, before closing begins, and handed over whatever closing does.
2. **The reader could close the analyst's file without saving it.** When Project did not say which file is open in it, the reader took that for "ours", and quit because no person had started that Project. Now such a Project is left alone if it shows a window. Found while repairing it: the answer could also be old by the time it was used, because Project can be busy for a minute in between, and be busy with their file. So the reader looks again at every try to close or quit.
3. **A Project that showed a window when it was handed over was hidden by the reader**, and then passed for the tool's own. Now it is refused, and the reader never hides a window that is there.
4. **Automatic leveling could stay switched off with nobody told.** The setting is read back, and a sentence says when it may still be off: with a refusal, under a file that was read, and in the check also after Ctrl+C.
5. **What the clean-up found was lost** whenever another sentence stood. It now goes with whatever stands.
6. **A Project that was busy at the very end was left running, hidden**, and the next file was told that Project is open. When the reader could not ask Project to quit, the session now looks after it.
7. **The limits were too short in two places.** 90 seconds ended a busy Project in the middle of the reader's own waits of 60 seconds. Reading now gets 2 minutes and closing 4. This also does away with two special rules the attacks asked for: restarting the clock when closing begins, and remembering in which phase the silence began.
8. **Nobody told the reading thread that it was given up.** It read on for nobody, and kept the next file out. Now it stops at its next question and closes Project properly. After the 60 minutes nothing is ended by force unless that fails.
9. **"Project was still answering" was said without looking.** The hour is now only found when an answer has just come.
10. **Two sentences sent a person to end the wrong Project.** Both are reworded. When a read has not come back although its Project has gone, the advice is to restart the tool.
11. **After a read that was given up, the next file met a Project that was still closing.** The wait for it to go now happens on that path too.
12. **The order of an ending is fixed**: look, ask for a window, end, look again. On Ctrl+C the first look is left out, because a second Ctrl+C would skip the ending. A process this read has noted is ended even if Windows will not list the processes.
13. **A second file was refused after five minutes** although the read ahead of it may now take an hour. It waits as long as that one may take.
14. **The check could not show that a limit is too short**, because it had the same ones. It now waits 30 minutes for an answer, prints the longest waits even for a read that was stopped, and says where the tool itself would have given up.
15. **One log line was written in the middle of the read.** A launcher window with text selected in it can hold such a line back, and that would have counted as Project's silence. The reading thread now logs nothing that reaches that window.
16. **A laptop that went to sleep** could still run out two older one-minute waits. All three clocks now leave out the time asleep.
17. **The drill's new half had two faults**: it could close a Project somebody can see, and it could take its own Quit for an ending that worked. Its reading thread now waits as an unanswered question would, until the process has gone. Today's half had the first fault too.
18. **The order of the paste was the wrong way round** (not in the findings). `unit_B.md` had the drill before the real read. `READER-UNIT-DESIGN.md` had already dropped that order once: a forced end may be what makes the next start fail. The read comes first.
19. **A test would have stopped the build** (not in the findings): `test_no_reason_is_built_from_a_path_an_error_or_file_content` allows only listed names inside `reason=`. Section 7 has the two to add.

### Not taken over, and why

- **Asking Project for `Visible`.** The name has never been read back on the workstation. If it answered anything but False for a hidden Project, every read would leave one behind. Windows' own answer to "does this process show a window" has been seen there once, in the drill, right after a start, and it was "no", as it should be. It is asked at that same moment, the hand-over, and after that only in doubt: a healthy read closes its file as it does today.
- **Asking Windows again who started a process that is already noted.** The case it covers needs the tool's Project to die, its number to go to a Project started by hand, and the blocked call not to come back, all at once. The question starts PowerShell. Where that is slow or blocked, a hung Project of the tool's own would stay. And a Project without a window holds nobody's unsaved work.
- **300 seconds for reading.** It would have made sure that no read that finishes today can fail. But the proposal behind this unit (`HANDOFF.md` 8.1ap) was to stop a read that makes no progress "for a minute or two", so that a hang is found sooner, and what the operator approved gives only the launch and the open an allowance of their own. 120 seconds is the upper end of that. The price: a single answer that takes between two and five minutes is read today and would be given up. None near that is on record, and the check will show the real figure.
- **A lock shared by the server and the check** (a named Windows mutex), and starting Project in a way that never attaches to a running one. Both would narrow the gap in section 5. Neither can be tried here.
- **Deleting copies left behind when the tool is stopped.** True, and older than this unit. Section 10 has what to tell the operator.

## 2. Units and files

One pull request, two commits, one sitting on the workstation.

**B1, the silence clock** (about 440 lines net, comments included; `unit_B.md` had 250, and the repairs are the difference).

| File | What changes |
|---|---|
| `app/parsers/progress.py` | New. The record of one read, and a clock that leaves out sleep. |
| `app/parsers/_com_helpers.py` | `when_free` notes each answer, and asks nothing more once nobody waits. |
| `app/parsers/msproject_session.py` | The limits, the waiting loop, one `clean_up`, the sentences. |
| `app/parsers/com_parser.py` | Names its phases, puts the schedule aside, closes only what is its own, reads leveling back. |
| `app/parsers/exceptions.py`, `app/models/schedule.py`, `app/documents/mpp.py` | Carry what the analyst has to be told besides. |
| `app/parsers/check.py` | More patient than the tool, prints the waits and what is left to see to. |

**B2, the drill** (about 100 lines, after B1). Only `app/parsers/check.py`.

Other units meet this one in the same files. C3 changes `extract` in `app/documents/mpp.py`, and `README.md`: small merges. Unit F works in `check.py` and `com_parser.py`, and its text still names `timeout=PARSE_TIMEOUT_SECONDS`: its Project sessions take `allowances` and `record` instead.

Nothing here is only for steps 8 and 9. The record publishes no count, and the flag that ends a read is used by this unit's own cases.

**Decisions for the operator: none.**

## 3. What the analyst reads

In the chat every refusal begins with `<file name> was not read. `, which `app/documents/mpp.py` puts there. The check prints the bare sentence.

### 3.1 When a read is given up

`{given}` is the limit that ran out, in words: "3 minutes", "2 minutes", "60 minutes". Under two minutes it is "20 seconds", which only the drill can show. `{left}` is one sentence of 3.2, or nothing.

| When | Sentence |
|---|---|
| starting | Microsoft Project gave no answer for {given} while it was starting. {left}Open Microsoft Project yourself, deal with anything it shows, close it, and add the file again. |
| opening | Microsoft Project gave no answer for {given} while it was opening the file. This tool cannot see whether it is asking a question. {left}Open the file in Microsoft Project yourself. If it asks a question, save a copy that opens without one, close Project, and add that copy. If it does not, close Project and add the file again. |
| reading | Microsoft Project gave no answer for {given} while the file was being read. Nothing from the file is shown. {left}Add the file again. |
| closing | Microsoft Project gave no answer for {given} while this tool was closing it. Nothing from the file is shown. {left}Add the file again. |
| the hour | The read was stopped after {given}. Microsoft Project was still answering, so it was not stuck: the file takes longer than this tool allows. Nothing from the file is shown. {left} |

"Closing" speaks of closing Project and not of closing the file, because it can also be reached when the file was never opened. It is seldom seen: a file that was read whole is delivered, and a read that had a reason of its own shows that reason.

"Starting" is a `ProjectStartError`, which stops the check and is repeated for the next ten seconds to the other files of a drop. The others are `ProjectTimeoutError`. The log gets `given up while reading, after 2 minutes`.

### 3.2 What became of Project

The five in the middle are today's, word for word.

| When | Sentence |
|---|---|
| it has gone, or there was none | (nothing) |
| ended, and seen to go | This tool ended the hidden Microsoft Project the attempt had left running. |
| not ended: a window shows, or Windows cannot say who started it | The attempt left a Microsoft Project running that this tool did not end, because it is showing a window or Windows could not say that a program started it. Save any work you have open in Project and close it; if no Project window is visible, end WINPROJ.EXE in Task Manager. |
| not ended: there are two | More than one Microsoft Project is running now, and this tool cannot tell which one the attempt left, so it ended none. Save any work you have open in Project and close it; if no Project window is visible, end WINPROJ.EXE in Task Manager. |
| ended, and still there | The attempt left a hidden Microsoft Project running that this tool could not end. End WINPROJ.EXE in Task Manager. |
| nobody could look | This tool could not check whether the attempt left a Microsoft Project running. If the next file is refused because Project is open, end WINPROJ.EXE in Task Manager. |
| **new**, added to the first two when the reading thread has not come back | This read has not come back yet: if the next file is refused because of it, stop this tool and start it again. |

### 3.3 Automatic leveling

> Automatic leveling had been switched off in Microsoft Project for this read and may not have been put back: look at Leveling Options on the Resource tab.

"May", because nobody knows what Project keeps after it was ended by force.

### 3.4 The others that change

- No first answer within a minute gains `{left}`: *This tool started Microsoft Project and got no answer from it, so the file was not read. {left}Open Microsoft Project yourself, deal with anything it asks, close it, and add the file again.*
- Project is open: the last sentence becomes two: *... because finishing the read could close your window. If no Project window is visible, this tool may be reading a schedule in another window: wait for it. If it is not, end WINPROJ.EXE in Task Manager.*
- The read before this one has not come back. If the Project it was in is still running, today's sentence stays ("An earlier schedule is still stuck in Microsoft Project ..."). If not: *An earlier read has not come back, although the Microsoft Project it was waiting for is not running. Stop this tool, start it again, and add the file again.*

These stay as they are: Windows could not start Project; Project stayed busy for a minute; another schedule is still being read; this tool could not check whether Project is open. `_TIMED_OUT`, with its guess at a password or a resource pool, goes.

### 3.5 Where each stands

| What stands | 3.2 | 3.3 |
|---|---|---|
| the read was given up, or Project did not start or never answered | inside the sentence | after it |
| the read refused the file for a reason of its own, or Project stayed busy | after it | after it |
| the file was read whole | a line under the file | a line under the file |
| Ctrl+C in the check | a line of its own | a line of its own |

The model never gets these lines: they are not about the file. In a project workspace a line under a file is stored with it, like every other line there. The legacy dashboard, which is switched off, shows only what is inside a sentence.

### 3.6 On the screen (made-up data)

```text
A file that Project falls silent over while it is read:
Riverside Rev 4.mpp was not read. Microsoft Project gave no answer for 2 minutes while the file was
being read. Nothing from the file is shown. This tool ended the hidden Microsoft Project the attempt
had left running. Add the file again. Automatic leveling had been switched off in Microsoft Project
for this read and may not have been put back: look at Leveling Options on the Resource tab.

Under a file that was read whole, and then could not be closed:
Riverside Rev 5.mpp: read in full: 409 tasks, 12 resources and 31 resource assignments, held against
Microsoft Project's own counts.
Riverside Rev 5.mpp: This tool ended the hidden Microsoft Project the attempt had left running.

python -m app.parsers.check
- a copy, as the reader does it: OPENED, 412 rows, by Microsoft Project 16.0 build 16.0.12345, no
  window of it showing (9 s)
Reading all of it. This can take many minutes. Ctrl+C stops it.
READ in 31 s: 409 tasks, 530 links, 12 resources, ...
  starting Project and opening the file: 7.9 s
  ... (as today)
  longest wait for one answer, starting: 4.0 s
  longest wait for one answer, opening: 2.8 s
  longest wait for one answer, reading: 0.3 s
  longest wait for one answer, closing: 0.5 s
  ... (as today)
```

A wait above the tool's own limit adds `  THE TOOL ITSELF GIVES UP after 120 s without an answer while reading.` What is left to see to comes after the read it belongs to: `  AFTERWARDS: Automatic leveling had been ...`. The line "The tool itself gives up after 300 s." goes.

```text
python -m app.parsers.check --drill
Drill, first half: this starts a hidden Microsoft Project of this tool's own, opens no file and
changes no setting. Then it asks Project nothing more. A read allows 120 s of that, this drill 20 s.
Do not open Microsoft Project until the drill is done.
  showing a window when it was handed over: no
  showing a window before the ending: no
  ended by its process id: yes
  the reading thread came back: yes
  Project processes now: 0
  An analyst would have read: Microsoft Project gave no answer for 20 seconds while the file was being
  read. Nothing from the file is shown. This tool ended the hidden Microsoft Project the attempt had
  left running. Add the file again.
First half as expected.
Drill, second half: this starts another, opens no file and changes no setting. Then it acts as if the
start had failed.
  ... (as today)
DRILL DONE: as expected.
```

If a window shows before the ending, the first half also prints `  Left running, because it shows a window. Save any work you have open in it and close it.`, the second half prints `  This drill left it running too. Save any work you have open in it and close it.`, and the drill is not as expected. The second half does not run when the first was not as expected.

## 4. Specification

Comments that exist today and are not mentioned stay. Where a `# noqa` line below has no reason beside it, keep the one that is there.

### 4.1 The rules in one place

1. A **question** is one call to Project through `when_free`. It is **answered** when it returns or raises anything but "busy". The launch coming back or raising is an answer too. Entering the next phase is not.
2. A read is in one of four **phases**: starting, opening, reading, closing. It is closing from the moment the reader is on its way out, however it got there.
3. The waiting thread gives the read up when no answer has come for the allowance of the phase, or when an answer comes after 60 minutes. Never for the 60 minutes while closing.
4. **What was read whole stands**, whatever happens afterwards and whether or not the reading thread comes back. Next stands what the reader brought while closing: its own refusal, or its result. Next a `ProjectStartError` of a launch that failed. Only then the sentences of 3.1.
5. Once given up, the reading thread asks nothing more except to close.
6. A process is ended in one place only, `clean_up`, for the reasons in section 5.
7. The session looks after a Project that the reader **could not ask** to quit. One that was asked and is slow, or that the reader left alone on purpose, is not touched.

### 4.2 `app/parsers/progress.py`, new

It imports nothing of this repository. The reading thread writes `at`, `whole`, `leveling_off` and `not_closed`. The session writes the rest.

```python
"""What one read is doing, for the thread that waits for it.

The reading thread sits in calls to Microsoft Project, which report nothing
and cannot be cancelled. So it writes down here what it is about to do and
each time Project answers, and the waiting thread measures the answers that
do not come (:mod:`app.parsers.msproject_session`).

``MPProjectParser`` used on its own has no record. What it writes then goes
to one that nobody looks at.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

_ASLEEP_SECONDS = 10.0


class Awake:
    """Seconds passed while the computer was awake.

    The workstation is a laptop, and its clock runs on while it sleeps. A
    waiting thread looks every quarter of a second, so a gap this long
    between two looks was a sleep and not a silence of Project's.
    """

    def __init__(self) -> None:
        self.seconds = 0.0
        self._looked = time.monotonic()

    def look(self) -> float:
        """Seconds since the last look, or none if the computer slept."""
        now = time.monotonic()
        passed = now - self._looked
        self._looked = now
        if passed >= _ASLEEP_SECONDS:
            return 0.0
        self.seconds += passed
        return passed


class ReadProgress:
    """The record of one read. Made for it, and never used for a second one."""

    def __init__(self) -> None:
        self.at: tuple[str, int] = ("starting", 0)
        """The phase, and how often Project has answered. Replaced whole:
        seen apart, the end of a long open could be held to the time a row
        is given."""
        self.longest: dict[str, float] = {}
        """The longest wait for one answer in each phase, to a quarter second."""
        self.given_up = threading.Event()
        """Set once nobody waits for this read any more."""
        self.whole: Any = None
        """What was read, once nothing is left to ask about the file."""
        self.leveling_off = False
        """True from just before automatic leveling is switched off until
        Project has said that it is on again."""
        self.not_closed = False
        """True when the reader could not ask Project to quit."""
        self.in_view: Callable[[], bool] = lambda: False
        """Does the Project this read was given show a window?"""
        self.afterwards: list[str] = []
        """What the analyst has to be told besides what came of the file, in
        fixed sentences. Filled when the read is over."""

    def answered(self) -> None:
        phase, answers = self.at
        self.at = (phase, answers + 1)

    def enter(self, phase: str) -> None:
        """Not an answer, or a Project that stays busy would look alive."""
        self.at = (phase, self.at[1])

    @property
    def nobody_waits(self) -> bool:
        """Is there nothing left to do for this read but to close Project?"""
        return self.given_up.is_set() and self.at[0] != "closing"


_here = threading.local()


def follow(read: ReadProgress) -> None:
    """What the calling thread does from here on is written to ``read``."""
    _here.read = read


def this_read() -> ReadProgress:
    """The record the calling thread writes to."""
    return getattr(_here, "read", None) or ReadProgress()


__all__ = ["Awake", "ReadProgress", "follow", "this_read"]
```

### 4.3 `app/parsers/_com_helpers.py`

Import `Awake` and `this_read` from `app.parsers.progress`. Add beside `_STAYED_BUSY`:

```python
# Nobody reads it: whoever gave the read up has a sentence of their own.
_NOBODY_WAITS = "This read was given up."
```

```python
def when_free(call: Callable[[], T]) -> T:  # noqa: UP047
    """``call()``, made again for as long as Project answers that it is busy.

    It does while it is starting, and may at any time after. One that stays
    busy raises :class:`ProjectBusyError`, which nothing here may turn into
    a blank or an empty row.

    Every question the reader asks Project passes here, so this is where an
    answer is noted for the thread that waits. A refusal is one; "busy" is
    not. Once nobody waits, nothing more is asked except to close Project.
    """
    read, clock = this_read(), Awake()
    while True:
        if read.nobody_waits:
            raise ProjectBusyError(_NOBODY_WAITS)
        try:
            answer = call()
        except ProjectBusyError:
            raise  # ``call`` asked through here itself, and it is no answer
        except Exception as exc:
            if getattr(exc, "hresult", None) not in _BUSY:
                read.answered()
                raise
            clock.look()
            if clock.seconds >= BUSY_SECONDS:
                raise ProjectBusyError(_STAYED_BUSY) from exc
        else:
            read.answered()
            return answer
        time.sleep(_BUSY_PAUSE_SECONDS)
```

It has to be a `ProjectBusyError`: `safe_get`, `_asked`, `_figure` and `start` all let that one through, and `safe_get` turns any other error into a blank. The record costs a quarter of a microsecond a question (run).

### 4.4 `app/parsers/msproject_session.py`

Imports: `suppress` from `contextlib`, `Mapping` in place of `Iterable`, and `Awake`, `ReadProgress` and `follow` from `app.parsers.progress`.

`PARSE_TIMEOUT_SECONDS`, `_TIMED_OUT`, `_wait_for_exit`, `end_unseen`, `end_unanswering` and `after_a_failed_launch` go. `_ALREADY_OPEN` becomes `ALREADY_OPEN`, because the reader raises it too.

```python
ALLOWANCES: Mapping[str, float] = {
    "starting": 180.0,
    "opening": 300.0,
    "reading": 120.0,
    "closing": 240.0,
}
"""How long Project may give no answer, by what the read is doing.

Each is longer than what speaks for itself in that phase, so that the more
exact sentence is the one shown and a Project that is only busy is closed by
the reader and not ended. *Starting*: Windows ends a launch after a minute
"by default" (https://learn.microsoft.com/windows/win32/com/localserver32),
and the clean-up after a failed one takes up to 140 seconds. *Opening* is one
call that cannot report progress; it gets what the whole read got until
2026-12-23. *Reading*: the reader waits a minute on each question for a
Project that is busy. *Closing*: up to three of those minutes in a row.
"""

TOTAL_SECONDS = 3600.0
"""A read that Project goes on answering is stopped after this.

The operator's decision, 2026-12-23. Nobody may be watching the page.
"""

TURN_SECONDS = TOTAL_SECONDS + 600.0
"""How long a read waits for the one before it: as long as that one may take,
and be closed. Its own limits hold it, so this one never needs a shorter one."""
```

The sentences of 3.1 are a dictionary `_GAVE_UP` with the keys `starting`, `opening`, `reading`, `closing` and `total`. The new ones of 3.2 to 3.4 are `_NOT_FREED`, `_LEVELING_LEFT_OFF` and `_NOT_BACK`. `_NO_ANSWER` gains `{left}`. As today, a sentence that goes inside another ends in a space.

```python
# A read that was given up and has not come back. COM calls cannot be
# cancelled, so the thread may still be holding Project. With it the process
# it was reading in, if that was known.
_stranded: threading.Thread | None = None
_stranded_in: frozenset[int] = frozenset()
```

```python
def _run_by_us(app: Any, given_up: threading.Event) -> bool | None:
    """Does Project say that no person started this instance?

    None when it never answered, or when nobody is waiting any more. That
    is not a no.
    """
    clock = Awake()
    while True:
        try:
            answer = safe_get(app, "UserControl")
        except ProjectBusyError:
            return None
        if isinstance(answer, (bool, int)):
            return not answer
        clock.look()
        if given_up.is_set() or clock.seconds >= ANSWER_SECONDS:
            return None
        time.sleep(_POLL_SECONDS)


def _watch(
    worker: threading.Thread,
    read: ReadProgress,
    allowances: Mapping[str, float],
    total: float,
) -> str:
    """Wait for the reading thread. What ran out, or "" if nothing did.

    That is "total", or the phase in which Project answered nothing for as
    long as it may. "total" is found when an answer has just come. So the
    reader is told, and closes Project itself; the time without an answer is
    measured on meanwhile.
    """
    clock = Awake()
    silent, over = 0.0, ""
    _, seen = read.at
    while True:
        # In short waits, because Windows does not let Ctrl+C into a long one.
        worker.join(_POLL_SECONDS)
        if not worker.is_alive():
            return over
        passed = clock.look()
        phase, answers = read.at
        if answers == seen:
            silent += passed
        else:
            silent, seen = 0.0, answers
            if clock.seconds >= total and phase != "closing" and not over:
                over = "total"
                read.given_up.set()
        read.longest[phase] = max(silent, read.longest.get(phase, 0.0))
        if silent >= allowances[phase]:
            return over or phase


def _in_words(seconds: float) -> str:
    return f"{seconds:.0f} seconds" if seconds < 120 else f"{seconds / 60:.0f} minutes"
```

```python
def run_exclusively(  # noqa: UP047
    work: Callable[[Callable[[str], Any]], T],
    dispatch: Callable[[str], Any],
    *,
    allowances: Mapping[str, float] = ALLOWANCES,
    total: float = TOTAL_SECONDS,
    turn: float = TURN_SECONDS,
    exit_wait: float = EXIT_WAIT_SECONDS,
    record: ReadProgress | None = None,
    list_pids: Callable[[], frozenset[int]] = running_project_pids,
    end_process: Callable[[int], None] = end_project_process,
    in_view: Callable[[int], bool] = shows_a_window,
    by_automation: Callable[[int], bool] = started_by_automation,
) -> T:
    """Run ``work`` with sole use of a Project instance it starts itself.

    ``work`` receives a ``dispatch`` to use in place of the one given
    here. It runs on its own thread, so COM is initialised and torn down
    there and this thread can stop waiting for it.

    ``record``, a new one, receives what the caller has to tell the analyst
    besides what came of the read: ``afterwards``, filled however it ends.
    """
    global _stranded, _stranded_in, _silent_until, _silent_because
    read = record or ReadProgress()
    if not _LOCK.acquire(timeout=turn):
        raise ProjectBusyError(_QUEUED_TOO_LONG)
    started: set[int] = set()
    tried_to_end: set[int] = set()
    asked = threading.Event()
    given_up = read.given_up
    read.in_view = lambda: any(in_view(pid) for pid in started)
    try:
        if _stranded is not None and _stranded.is_alive():
            there = _is_still_running(_stranded_in, list_pids)
            raise ProjectBusyError(_STRANDED if there else _NOT_BACK)
        _stranded = None
        if _silent_because is not None and time.monotonic() < _silent_until:
            raise copy.copy(_silent_because)  # its text and its reason, not its traceback
        if list_pids():
            raise ProjectBusyError(ALREADY_OPEN)

        def only_process() -> frozenset[int]:
            try:
                now = list_pids()
            except ProjectBusyError:
                return frozenset()
            # Two processes means one of them is not ours, and there is no
            # telling which. Then none may be ended.
            return now if len(now) == 1 else frozenset()

        def clean_up(*, by_the_reader: bool = False, look_first: bool = True) -> str:
            """End what this read left running, if that is certainly its own.

            The only place that ends a process. Says what became of it, and
            raises nothing: the caller has something better to report.

            None was running when this read looked, before it asked for one.
            Either Project then said itself that no person started it, was the
            only one, and showed no window, and its id was noted. Or whatever
            runs now came since, is the only one, and Windows says that a
            program started it. Either way a window now means that somebody can
            see it, and may be working in it.
            """
            if started:
                (pid,) = started
                if look_first:
                    # Not being able to look is no reason to leave it: the id
                    # is this read's. It only decides whether "ended" is true.
                    with suppress(ProjectBusyError):
                        if pid not in list_pids():
                            return _LEFT_NOTHING
            else:
                try:
                    now = list_pids()
                except ProjectBusyError:
                    return _LEFT_UNKNOWN
                if not now:
                    return _LEFT_NOTHING
                if len(now) > 1:
                    return _LEFT_SEVERAL
                (pid,) = now
                if not by_automation(pid):
                    return _LEFT_ALONE
            if in_view(pid):
                return _LEFT_ALONE
            if by_the_reader and given_up.is_set():
                # Another read may have begun meanwhile, and what runs now may
                # be its own or the analyst's.
                return _LEFT_UNKNOWN
            tried_to_end.add(pid)
            end_process(pid)
            went = wait_until_gone({pid}, exit_wait, list_pids)
            if went is None:
                return _LEFT_UNKNOWN
            return _LEFT_AND_ENDED if went else _LEFT_AND_STAYED

        def refuse_the_next_ones(because: ReadRefusedError) -> None:
            """For a few seconds, unless this read is itself over already."""
            global _silent_until, _silent_because
            if not given_up.is_set():
                _silent_until = time.monotonic() + _SILENT_SECONDS
                _silent_because = because

        def owned_dispatch(prog_id: str) -> Any:
            asked.set()
            began = time.monotonic()
            try:
                app = dispatch(prog_id)
            except ParserError:
                raise
            except Exception as exc:
                read.answered()
                took = time.monotonic() - began
                # Once nobody is waiting, another read may have begun, and
                # what runs now may be its own or the analyst's.
                if given_up.is_set() or getattr(exc, "hresult", None) in _NOT_REGISTERED:
                    raise
                said = _NOT_STARTED.format(
                    code=failure_code(exc), seconds=took, left=clean_up(by_the_reader=True)
                )
                not_started = ProjectStartError(said, reason=failure_code(exc))
                refuse_the_next_ones(not_started)
                raise not_started from exc
            read.answered()
            if given_up.is_set():
                # Nothing is left to do for it but to close it, and Project is
                # asked for that alone.
                read.enter("closing")
            ours = _run_by_us(app, given_up)
            if ours is None:
                left = "" if given_up.is_set() else clean_up(by_the_reader=True)
                refusal = ProjectBusyError(_NO_ANSWER.format(left=left))
                refuse_the_next_ones(refusal)
                raise refusal
            if not ours:
                # Opened by the analyst between the check and here.
                raise ProjectBusyError(ALREADY_OPEN)
            if given_up.is_set():
                # Project took longer to start than this read waits. The
                # caller has gone, and somebody may have opened a file in it.
                if nobody_sees_one(list_pids, in_view):
                    app.Quit(0)  # pjDoNotSave
                raise ProjectBusyError(_NO_ANSWER.format(left=""))
            now = only_process()
            if any(in_view(pid) for pid in now):
                # A Project that was started for a program shows no window.
                # Somebody has opened a file in it, and the reader would hide it.
                raise ProjectBusyError(ALREADY_OPEN)
            started.update(now)
            return app

        def tell(left: str) -> None:
            off = _LEVELING_LEFT_OFF if read.leveling_off else ""
            read.afterwards = [said.strip() for said in (left, off) if said]

        outcome: list[tuple[T | None, BaseException | None]] = []

        def target() -> None:
            follow(read)
            try:
                outcome.append((work(owned_dispatch), None))
            except BaseException as exc:  # noqa: BLE001
                outcome.append((None, exc))

        worker = threading.Thread(target=target, name="msproject-read", daemon=True)
        worker.start()
        over = left = ""
        try:
            over = _watch(worker, read, allowances, total)
        finally:
            # Once the reader is closing Project, what it has to say about the
            # file is settled, and closing cannot take that away.
            settled = read.at[0] == "closing" and over != "total"
            if worker.is_alive():
                given_up.set()
                if asked.is_set():
                    # Left hidden, it would have every later read refused. On
                    # Ctrl+C it is ended before anything else is asked: a
                    # second one would skip what comes after.
                    left = clean_up(look_first=bool(over))
                worker.join(exit_wait)
            if worker.is_alive():
                _stranded, _stranded_in = worker, frozenset(started)
                if over and left in (_LEFT_NOTHING, _LEFT_AND_ENDED):
                    left += _NOT_FREED
            elif started and wait_until_gone(started, exit_wait, list_pids):
                # Without the wait the next file finds Project closing, and is
                # told that it is open.
                if left != _LEFT_AND_ENDED:
                    left = _LEFT_NOTHING
            elif read.not_closed and not tried_to_end:
                left = clean_up()
            tell(left)

        value, failure = outcome[0] if outcome else (None, None)
        if read.whole is not None:
            return read.whole  # type: ignore[no-any-return]
        # A launch that failed while time ran out has the better reason.
        if over and not (outcome and (settled or isinstance(failure, ProjectStartError))):
            tell("")  # what was left is said within the sentence
            given = _in_words(total if over == "total" else allowances[over])
            kind = ProjectStartError if over == "starting" else ProjectTimeoutError
            stopped = kind(
                _GAVE_UP[over].format(given=given, left=left).strip(),
                reason=f"given up while {over}, after {given}",
            )
            if over == "starting":
                _silent_until = time.monotonic() + _SILENT_SECONDS
                _silent_because = stopped
            raise stopped
        if failure is not None:
            raise failure
        return value  # type: ignore[return-value]
    finally:
        _LOCK.release()


def nobody_sees_one(
    list_pids: Callable[[], frozenset[int]], in_view: Callable[[int], bool]
) -> bool:
    """Does no Project on this computer show a window? False when unsure."""
    try:
        return not any(in_view(pid) for pid in list_pids())
    except ProjectBusyError:
        return False


def _is_still_running(
    pids: frozenset[int], list_pids: Callable[[], frozenset[int]]
) -> bool:
    """Is the Project that a stranded read was in still there? True when unsure."""
    try:
        now = list_pids()
    except ProjectBusyError:
        return True
    return bool(now & pids if pids else now)
```

`wait_until_gone` is unchanged. `__all__` loses `PARSE_TIMEOUT_SECONDS` and gains `ALLOWANCES`, `TOTAL_SECONDS`, `TURN_SECONDS` and `nobody_sees_one`. The module's docstring says "a deadline" once: write that a read is given up when Project has answered nothing for as long as `ALLOWANCES` says, and after `TOTAL_SECONDS` in any case.

### 4.5 `app/parsers/com_parser.py`

Imports: `Mapping`; `ALLOWANCES`, `ALREADY_OPEN` and `run_exclusively` from the session; `ReadProgress` and `this_read`. New attributes in `__init__`:

```python
        # The file this parser was given, and whether it is open now.
        self._path: str | None = None
        self._ours_is_open: bool = False
        # True once a file that is not this parser's was seen in front.
        self._taken_over: bool = False
        # True once Project has said that the one in front is this parser's.
        self._nobody_elses: bool = False
        ...
        # Tasks with a calendar of their own, for ``parse_mpp`` to log.
        self.own_calendars: int = 0
```

`_is_active` goes. In its place, beside `_has_a_folder`:

```python
def _is_the_file(full_name: str | None, path: str | None) -> bool:
    """Is ``full_name`` the file at ``path``? Yes when Project gave no name.

    Compared by name without extension, because the folder may come back in
    its long or its short form.
    """
    return full_name is None or (
        path is not None
        and PureWindowsPath(full_name).stem.casefold() == PureWindowsPath(path).stem.casefold()
    )
```

`_active_name` becomes `_name_of(project)`. `opened()` and `_switch_leveling_off` hand it the active project.

**Whose file is open.** One saved file in front that is not the reader's is enough, and it is remembered: the analyst may click back to ours. A bare title settles nothing. No name settles nothing either while the reader's own file is open.

```python
    @staticmethod
    def _name_of(project: Any) -> str | None:
        name = safe_get(project, "FullName")
        return name if isinstance(name, str) and name else None

    def _look_for_another_file(self, app: Any) -> None:
        """From here on, leave this instance alone if it holds one.

        ``FileClose`` takes no file: it closes the active project, and
        ``Save=0`` discards its changes. If the analyst opened something
        into this instance during a read, that is what it would close.
        """
        before, self._nobody_elses = self._nobody_elses, False  # if this raises
        project = safe_get(app, "ActiveProject")
        name = self._name_of(project)
        if name is None:
            # Nothing need be open once ours is closed. Otherwise Project does
            # not say what is.
            self._nobody_elses = before and project is None and not self._ours_is_open
        elif name == self._blank or _is_the_file(name, self._path):
            self._nobody_elses = not self._taken_over
        elif self._ours_is_open or _has_a_folder(name):
            self._taken_over = True
        else:
            # A bare title settles nothing: Project may have an empty project of
            # its own open. Only a saved file is somebody's.
            self._nobody_elses = before

    def _unless_theirs(self, app: Any, act: Callable[[], object]) -> None:
        """``act()``, unless a file of somebody else's is in front by now.

        Looked at again at every try. Project can be busy because their file
        is being opened, and then theirs is what would be closed.
        """

        def look_and_act() -> None:
            self._look_for_another_file(app)
            if not self._somebody_is_in_it():
                act()

        when_free(look_and_act)

    def _somebody_is_in_it(self) -> bool:
        """As far as can be told. Where Project has not said that the file in
        front is this parser's, or this read was given up and the analyst may
        have been told that this Project is theirs to close, a window is enough.
        """
        read = this_read()
        sure = self._nobody_elses and not read.given_up.is_set()
        return self._taken_over or (not sure and read.in_view())

    def _is_ours(self, app: Any) -> bool | None:
        """Is this instance still ours to close files in and to quit?

        Asked again while there is no answer: a hidden Project left behind
        has every later read refused. ``None`` when none came.

        Project answers for who started it, and says the same once somebody
        has a file open in it.
        """
        deadline = time.monotonic() + _OWNER_SECONDS
        while not self._taken_over:
            answer = safe_get(app, "UserControl")
            if answer is not None:
                return answer is False and not self._somebody_is_in_it()
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.25)
        return False
```

A healthy read asks for no window here: Project has named the reader's file, so `sure` is true. That is on purpose (section 1, "Not taken over").

**Closing.** In `close()` the part under `if app is not None:` becomes:

```python
            this_read().enter("closing")
            ours: bool | None = None
            try:
                # Quit exits the application, not one file. Unless
                # Project says plainly that nobody else is using this
                # instance, it may be the analyst's.
                ours = self._is_ours(app)
                if ours:
                    self._put_leveling_back(app)
                    # The default asks about unsaved projects, on a
                    # window nobody can see.
                    self._unless_theirs(app, lambda: app.Quit(_DO_NOT_SAVE))
            except Exception:  # noqa: BLE001
                ours = None
                _logger.debug("MSProject.Application.Quit raised; suppressed", exc_info=True)
            # Then the session looks after what is still running.
            this_read().not_closed = ours is None
```

**Starting.** In `start()`, `self._set("Visible", self._visible)` becomes `when_free(self._show_or_hide)`:

```python
    def _show_or_hide(self) -> None:
        """Never hides a window that is there: this tool's own shows none, so
        somebody has opened a file in this instance while it was starting."""
        if not self._visible and this_read().in_view():
            raise ProjectBusyError(ALREADY_OPEN)
        self._app.Visible = self._visible
```

In `_switch_leveling_off`: `self._blank = self._name_of(safe_get(self._app, "ActiveProject"))`, and `self.leveling_was_on = this_read().leveling_off = True` just before the setting is asked to go off.

```python
    def _put_leveling_back(self, app: Any) -> None:
        """Restore the analyst's setting, and read it back.

        Not in an instance that holds their file: it would be leveled.
        """
        if not self.leveling_was_on:
            return
        self.leveling_was_on = False
        try:
            self._unless_theirs(app, lambda: setattr(app, "AutoLevel", True))
            this_read().leveling_off = safe_get(app, "AutoLevel") is not True
        except Exception:  # noqa: BLE001
            _logger.debug("AutoLevel could not be restored", exc_info=True)
```

**Opening and reading.** `_open` calls `this_read().enter("opening")` just before the `try` around `FileOpenEx`. In `parse()`, straight after `self._require_an_answer()`:

```python
            # Nothing is left to ask about the file, so closing it badly, or
            # not at all, no longer costs what was read.
            this_read().whole = schedule
```

`opened()` from its docstring on:

```python
        self._path = abs_path = os.path.abspath(os.fspath(path))
        self.start()
        try:
            self._open(abs_path, OPEN_OPTIONS if options is None else options)
        except ParserError:
            this_read().enter("closing")
            # Swallowed, so that being busy now does not replace why it was
            # not opened.
            with suppress(ProjectBusyError):
                self._look_for_another_file(self._app)
            raise
        this_read().enter("reading")
        self._ours_is_open = True
        try:
            project = safe_get(self._app, "ActiveProject")
            if project is None:
                raise CorruptScheduleError(
                    f"MS Project reported no active project after opening {abs_path}",
                    reason="Project reported no open file after opening it",
                )
            if not _is_the_file(self._name_of(project), abs_path):
                raise MPOpenError(
                    f"MS Project has another file active, not {abs_path}",
                    reason="Project reported success, and then a different file "
                    "as the one open",
                )
            # Microsoft documents the setting as the active project's, and
            # that is a different project now.
            self._require_leveling_off()
            yield project
        finally:
            # Gotcha 9: closed unsaved. Swallowed, so that a failure here
            # does not replace the one on its way out.
            this_read().enter("closing")
            try:
                self._look_for_another_file(self._app)
                if self._is_ours(self._app):
                    self._unless_theirs(
                        self._app, lambda: self._app.FileClose(_DO_NOT_SAVE)
                    )
                    self._ours_is_open = self._taken_over
                    # Theirs may have been behind ours all along.
                    self._look_for_another_file(self._app)
            except Exception:  # noqa: BLE001
                _logger.debug("FileClose raised; suppressed", exc_info=True)
```

No other caller passes a limit: `app/documents/mpp.py` gives only `strict_links`, and the switched-off dashboard only the path.

**The log.** In `_extract_schedule` the sum that was `without_hours` goes into `self.own_calendars`, and the `_logger.warning` under it goes. `_put_leveling_back` no longer logs either. Both lines are written by `parse_mpp`:

```python
def parse_mpp(
    path: str | os.PathLike[str],
    *,
    strict_links: bool = True,
    allowances: Mapping[str, float] = ALLOWANCES,
    record: ReadProgress | None = None,
    timings: dict[str, float] | None = None,
) -> Schedule:
    """Parse ``path`` in a Microsoft Project instance of its own.

    ``timings``, if given, receives the seconds each part of the read took
    and the longest waits for one answer, whether or not the read worked.

    The one entry point both the dashboard and the document path use.
    It never runs beside a Project the analyst has open, never runs two
    reads at once, and gives up when Project stops answering
    (:func:`~app.parsers.msproject_session.run_exclusively`). The
    image-name sweep is switched off for the same reason: see
    :mod:`app.parsers.zombie_cleanup`.

    Raises :class:`ParserError` subclasses, as :meth:`MPProjectParser.parse`
    does, plus :class:`ProjectBusyError`, :class:`ProjectStartError` and
    :class:`ProjectTimeoutError`.
    """
    read = record or ReadProgress()
    parsers: list[MPProjectParser] = []

    def work(dispatch: Any) -> Schedule:
        with MPProjectParser(
            dispatch=dispatch, sweep=lambda: None, strict_links=strict_links
        ) as parser:
            parsers.append(parser)
            return parser.parse(path)

    try:
        schedule = run_exclusively(
            work, _default_dispatch, allowances=allowances, record=read
        )
    except Exception as exc:
        # The one line a failed read leaves in the launcher's window. The
        # exception's own text can carry the path, so it is not in it.
        _logger.warning("mpp.parse.failed %s: %s", failure_code(exc), reason_of(exc))
        if isinstance(exc, ParserError):
            exc.afterwards = " ".join(read.afterwards)
        raise
    finally:
        # Here, when the read is over, and by this thread. A window with text
        # selected in it can hold a line back for as long as the selection
        # stands, and from the reading thread that would count as silence.
        for parser in parsers:
            if timings is not None:
                timings.update(parser.timings)
            if parser.own_calendars:
                # Once, with a count. It was once per task, and the first real
                # file buried the launcher's window under 2119 of them. The
                # calendar's name is file content and stays out of the log
                # (cui-compliance-constraints §2d).
                _logger.warning(
                    "%d task(s) have a calendar of their own, which was not read",
                    parser.own_calendars,
                )
        if timings is not None:
            for phase, seconds in read.longest.items():
                timings[f"longest wait for one answer, {phase}"] = seconds
        if read.leveling_off:
            _logger.warning(
                "Automatic leveling was on in Microsoft Project and may now be off"
            )
    return schedule.model_copy(update={"afterwards": read.afterwards})
```

### 4.6 `exceptions.py`, `schedule.py`, `mpp.py`

- `ParserError` gains a class attribute `afterwards: str = ""`: what the analyst has to see to in Microsoft Project besides, in whole sentences fixed in this package, to be shown after the message. `reason` stays what it is. `ProjectStartError` now also means "gave no answer while it was starting", and `ProjectTimeoutError` "stopped answering, or took an hour": say so in their docstrings.
- `Schedule` gains `afterwards: list[str] = Field(default_factory=list)`, before `read_check`: the same for a file that was read. Nothing about the file.
- `MppExtractor.extract` adds, after the `reader_summary` lines: `warnings.extend(f"{name}: {said}" for said in schedule.afterwards)`.
- `MppExtractor._read` puts `{_afterwards(exc)}` at the very end of each of its four messages:

```python
def _afterwards(exc: Exception) -> str:
    """What is left to see to in Microsoft Project after ``exc``, if anything."""
    from app.parsers.exceptions import ParserError

    said = exc.afterwards if isinstance(exc, ParserError) else ""
    return f" {said}" if said else ""
```

### 4.7 `app/parsers/check.py`

Imports: `Iterator`, `Mapping` and `contextmanager`; `ALLOWANCES` from the session; `ReadProgress` and `this_read`. `_AT_THE_SCREEN_SECONDS` and `_WHOLE_READ_SECONDS` go.

```python
_PATIENT: Mapping[str, float] = dict.fromkeys(ALLOWANCES, 1800.0)
"""For a person who reads what Project shows, and for the read that is timed:
held to the tool's own limits, it could not show that one is too short."""
```

```python
@contextmanager
def _a_read() -> Iterator[ReadProgress]:
    """The record of one read. What is left to see to in Project is printed
    after it, whatever became of it, Ctrl+C included."""
    read = ReadProgress()
    try:
        yield read
    except BaseException:
        if read.afterwards:
            print()  # a line may be waiting for its end
        raise
    finally:
        for said in read.afterwards:
            print(f"  AFTERWARDS: {said}", flush=True)


def _times(timings: Mapping[str, float]) -> Iterator[str]:
    """Where the time went, and where the tool itself would have given up."""
    for part, seconds in timings.items():
        yield f"  {part}: {seconds:.1f} s"
    for phase, allowed in ALLOWANCES.items():
        if timings.get(f"longest wait for one answer, {phase}", 0.0) >= allowed:
            yield (
                f"  THE TOOL ITSELF GIVES UP after {allowed:.0f} s without an answer "
                f"while {phase}."
            )
```

- `_opens` takes `allowances: Mapping[str, float] = ALLOWANCES` in place of `timeout`. Its body from the first `print` to the last runs inside `with _a_read() as read:`, and `run_exclusively` gets `allowances=allowances, record=read`. The attempt with Project showing gets `allowances=_PATIENT`. In the OPENED line, after the build: nothing when `visible`, else `, no window of it showing` or `, A window of it showing`, from `this_read().in_view()`.
- `_reads` calls `parse_mpp(copy, strict_links=False, allowances=_PATIENT, record=read, timings=timings)` inside `with _a_read() as read:`. On any `BaseException` it shows `_times(timings)` first, then what it shows today for an `IncompleteReadError`, and raises. After a good read `_times(timings)` stands where the timings loop was. The two lines about 300 s at its end go.
- `_withholds_a_row` runs its session inside `with _a_read() as read:`, with `allowances=_PATIENT, record=read`, inside the existing `try`.
- `_show` prints line by line, so that nothing prints nothing.
- A silent start stops the whole check without a change: `_opens` does not catch `ProjectStartError`.

### 4.8 The drill (B2)

Imports: `threading`, and `nobody_sees_one` from the session. `--drill` runs `_drill_silence() and _drill()`, in this order: after a failed start the next read is refused for ten seconds.

```python
_DRILL_SECONDS = 20.0
_LOOKS_EVERY_SECONDS = 1.0


class _ChangesNoSetting(MPProjectParser):
    """The reader, but for the one setting of the analyst's that it switches."""

    def _switch_leveling_off(self) -> None:
        return


def _drill_silence() -> bool:
    """The end of a read in which Project goes silent, on a hidden one of our own.

    Everything but the silence is what a read runs. The reading thread does
    what a question that is not answered does: it waits until the process has
    gone. So nothing but the ending by process id can bring it back, however
    slow the command is, and one that did nothing cannot pass for one that
    worked.
    """
    print(
        "Drill, first half: this starts a hidden Microsoft Project of this tool's own, "
        "opens no file and changes no setting. Then it asks Project nothing more. A read "
        f"allows {ALLOWANCES['reading']:.0f} s of that, this drill {_DRILL_SECONDS:.0f} s. "
        "Do not open Microsoft Project until the drill is done.",
        flush=True,
    )
    came_back, let_go = threading.Event(), threading.Event()
    shown: dict[str, bool] = {}
    ended: list[int] = []

    def work(owned: Callable[[str], Any]) -> None:
        try:
            with _ChangesNoSetting(dispatch=owned, sweep=lambda: None) as parser:
                parser.start()
                this_read().enter("reading")
                while running_project_pids() and not let_go.wait(_LOOKS_EVERY_SECONDS):
                    pass
        finally:
            came_back.set()

    said = ""
    with _a_read() as read:

        def in_view(pid: int) -> bool:
            answer = shows_a_window(pid)
            when = "before the ending" if read.given_up.is_set() else "when it was handed over"
            shown.setdefault(when, answer)
            return answer

        def end_process(pid: int) -> None:
            ended.append(pid)
            end_project_process(pid)

        try:
            run_exclusively(
                work,
                com_parser._default_dispatch,
                allowances={**ALLOWANCES, "reading": _DRILL_SECONDS},
                record=read,
                list_pids=running_project_pids,
                end_process=end_process,
                in_view=in_view,
                by_automation=started_by_automation,
            )
        except ProjectTimeoutError as exc:
            said = str(exc)
        finally:
            by_itself = came_back.is_set()
            # What the session left alone the reader now closes, if it may.
            let_go.set()
            # Also when the read was refused over the first of them.
            for when, answer in shown.items():
                print(f"  showing a window {when}: {'yes' if answer else 'no'}")
    came_back.wait(EXIT_WAIT_SECONDS)
    by_force = bool(ended) and "This tool ended the hidden" in said
    if ended and not by_force:
        wait_until_gone(set(ended), EXIT_WAIT_SECONDS, running_project_pids)
    now = len(running_project_pids())
    print(f"  ended by its process id: {'yes' if by_force else 'no'}")
    print(f"  the reading thread came back: {'yes' if by_itself else 'no'}")
    print(f"  Project processes now: {now}")
    print(f"  An analyst would have read: {said or 'nothing, the read ended by itself'}")
    if shown.get("before the ending"):
        print(
            "  Left running, because it shows a window. Save any work you have open in it "
            "and close it."
        )
    good = by_force and by_itself and now == 0
    print("First half as expected." if good else "DRILL NOT AS EXPECTED. Paste all of this.")
    return good
```

In `_drill`: the first line printed is "Drill, second half: ..." (3.6). `let_go` quits only if, besides what it asks today, `nobody_sees_one(running_project_pids, shows_a_window)`. After the line "An analyst would have read", if the window question was answered yes and a Project is still running, it prints the sentence of 3.6. The module's docstring gets the new half.

## 5. What proves that a process is the tool's own

**Before its number is noted** (a failed launch; no first answer in a minute; silence, the hour or Ctrl+C while it is still starting; a read whose number could not be noted): none was running when this read looked, under the lock; exactly one is running now; Windows says that a program started it; it shows no window. On the reading thread also: the read has not been given up.

**Once its number is noted**: at the hand-over Project had just said that no person started it, it was the only one running, none had been running before, and it showed no window. It shows none now.

**Not by force**, `Quit` and `FileClose`: Project says that no person started it, no other saved file is in front, looked at again at every try, and Project has said that the file in front is the reader's own. Where it has not said so, or the read was given up: no window shows. A launch that comes back after everybody has left is quit only if no Project on the computer shows a window.

**The order**: look, ask for a window, end, look again. "Ended" is said when it is gone at the last look, and not when the first look showed that it had gone by itself. On Ctrl+C the first look is left out. If Windows will not list the processes, a noted one is ended all the same, and the sentence says that nobody could look. Every other "cannot tell" ends nothing. By number, with the image name as a filter, as today (`end_project_process`).

**Not repaired**, for all three: a hidden Project that another program starts in the same seconds, when Windows hands this read that one. That includes the check running beside the server, because the lock holds within one process. And where the number could not be noted, because Windows would not list the processes at the hand-over or two were running, the window question cannot be asked of this read's own Project, and `Quit` goes by Project's word and the file's name alone.

## 6. Tests to write first

Two new files, and additions to four. See each one red before its code is written. A missing module makes a whole file red and proves little, so afterwards hold each test against its breakage in section 8. Where a test says that nothing was ended or closed, it must also show that the thing it waits for did happen, or it is green on code that does nothing.

### 6.1 `tests/test_parsers_progress.py`, new: the clock, on paper

Nothing in it waits. A `_Clock` with `now`, `monotonic()` and `sleep()` stands for `time` in `progress`, `msproject_session` and `_com_helpers`; `_POLL_SECONDS` is 1. The reading thread is an object with `join(seconds)`, which moves the clock and calls a script for every second passed, and `is_alive()`, which is false from a given second on. The script writes to a `ReadProgress`. `session._watch(worker, read, session.ALLOWANCES, total)` is called directly.

- An answer every 100 s for 50 minutes: nothing runs out, and the longest wait is noted. *(Silence measured from the start of the read.)*
- For each phase: silent from the 5th second on, it is given up at 5 s plus that phase's allowance, not earlier and not later. *(One allowance for all.)*
- An open of 250 s and then rows: nothing runs out. *(Phase and count seen apart.)*
- Busy from the 10th second, on to `closing` at the 70th: given up at 10 s plus the allowance of closing. *(Entering a phase counts as an answer.)*
- The clock jumps an hour in the middle of a silence: nothing runs out, also with a total of 300 s.
- An answer each second for an hour: "total", `given_up` is set, and the reader has time to close. If Project then falls silent while closing, it is given up after closing's allowance, and still "total".
- Closing from 3,500 s on: the hour does not cut it short.
- Silent from 3,550 s on: the phase is given, not "total". *("Still answering" said without an answer.)*
- `when_free`: a value and an error count as answers, a busy minute does not. Given up: nothing more is asked in the first three phases, `safe_get` raises and does not answer a blank, and `closing` still asks.
- `when_free` and `_run_by_us` wait out a busy spell, or a slow first answer, with an hour's sleep in it.
- `this_read()` without a session: what is written reaches nobody.
- `Awake`: gaps of 9.9 s count, a gap of 10 s does not.

### 6.2 `tests/test_parsers_silence.py`, new: the real reader in the real session

What is replaced is Project and Windows. **The application raises 0x800706BA once its process has gone**, as a real one does; the shared `FakeMSProjectApp` answers on, and a test of a forced end would then watch a dead Project close files. This is the stand-in that was used:

```python
GONE = 0x800706BA - 2**32
BUSY = 0x8001010A - 2**32
OURS = r"C:\Scratch\ours.mpp"
THEIRS = r"C:\Work\Budget.mpp"


class _Application:
    """What the reader holds: every question passes ``World.asked`` first."""

    def __init__(self, project: FakeMSProjectApp, world: World) -> None:
        vars(self).update(_project=project, _world=world)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        if callable(getattr(type(self._project), name, None)):
            return lambda *given: self._world.asked(
                name, lambda: getattr(self._project, name)(*given)
            )
        return self._world.asked(name, lambda: getattr(self._project, name))

    def __setattr__(self, name: str, value: object) -> None:
        self._world.asked(f"{name}=", lambda: setattr(self._project, name, value))


class World:
    """One Project of this tool's own, number 100, and what Windows says of it."""

    def __init__(self, *, rows: int = 2, auto_level: bool = False) -> None:
        world = self

        class Row(FakeTask):
            @property
            def WBS(self) -> str:
                return world.asked(f"row {self.ID}", lambda: "1")

            @WBS.setter
            def WBS(self, _value: str) -> None:
                return

        tasks = [Row(unique_id=n * 10, task_id=n, name=f"T{n}") for n in range(1, rows + 1)]
        self.project = FakeMSProjectApp(FakeProject(tasks=tasks), auto_level=auto_level)
        self.project._project.FullName = OURS
        self.running: set[int] = set()
        self.ended: list[int] = []
        self.launches = 0
        self.questions: list[str] = []
        self.window: Callable[[], bool] = lambda: False
        self.endable = True
        self.gone, self.released = threading.Event(), threading.Event()
        self.on: dict[str, Callable[[], None]] = {}
        self.busy = False

    # -- what a test makes happen when a question is asked
    def blocks(self) -> None:
        """Comes back when the process has gone, or when somebody answers."""
        while not self.gone.is_set() and not self.released.wait(0.002):
            pass

    def goes_busy(self) -> None:
        self.busy = True

    # -- Project
    def asked(self, name: str, do: Callable[[], Any]) -> Any:
        self.questions.append(name)
        if self.gone.is_set():
            raise FakeComError(GONE, "The RPC server is unavailable.")
        self.on.get(name, lambda: None)()
        if self.busy:
            raise FakeComError(BUSY, "busy")
        if self.gone.is_set():
            raise FakeComError(GONE, "The RPC server is unavailable.")
        answer = do()
        if name == "Quit":
            self.goes()
        return answer

    def goes(self) -> None:
        self.running.discard(100)
        self.gone.set()

    # -- Windows
    def dispatch(self, _prog_id: str) -> _Application:
        self.launches += 1
        self.running.add(100)
        self.on.get("launch", lambda: None)()
        if self.gone.is_set():
            raise FakeComError(GONE, "The RPC server is unavailable.")
        return _Application(self.project, self)

    def list_pids(self) -> frozenset[int]:
        self.on.get("listing", lambda: None)()
        return frozenset(self.running)

    def end_process(self, pid: int) -> None:
        self.ended.append(pid)
        if self.endable:
            self.goes()
```

A fixture for every test: `_POLL_SECONDS` 0.002, `ANSWER_SECONDS` 0.1, `BUSY_SECONDS` 0.05, `_BUSY_PAUSE_SECONDS` 0.002, `_OWNER_SECONDS` and `_AGAIN_SECONDS` 0, `_silent_until` 0.0, `_stranded` None. The helper `_read(monkeypatch, world, **limits)` puts the world's Windows into `run_exclusively.__kwdefaults__`, with an `exit_wait` of 0.1 and half a second for each phase unless the test says otherwise, and calls `parse_mpp`. `_after_the_last_question(world, then, name)` makes `then` happen at the next question `name` once the file has been read whole, which is after the second `AutomationSecurity`.

**A file that was read whole**

- `test_a_file_read_whole_is_kept_when_closing_it_fails`: 16 cases. `ActiveProject`, `UserControl`, `FileClose` or `Quit`, blocked or busy for good, hidden or with a window from then on. The schedule comes; its one `afterwards` line says "ended" when hidden and "showing a window" when not; the process is ended only when hidden.
- `test_the_last_answer_may_come_just_too_late`: the last question outlasts the allowance, and its answer comes. Delivered.
- `test_a_project_gone_before_the_last_answer_gives_no_file`: refused with "Project stopped answering part way through the read".
- `test_a_healthy_read_leaves_nothing_to_say`: leveling was on. No `afterwards`, nothing ended, Project gone, leveling on.

**A read that is given up**

- `test_a_question_that_is_not_answered`: the launch, `Visible=`, `FileOpenEx` and a row, each hidden and with a window: the class and sentence of its phase, what was ended, and nothing said twice. With a window, the next read is told of the earlier schedule.
- `test_an_open_may_take_longer_than_a_row`; `test_many_slow_answers_outlast_every_allowance`.
- `test_a_project_busy_for_good_is_closed_by_nobody_and_so_is_ended`: "stayed busy" is shown, "ended" after it, and the next file is read.
- `test_a_project_that_was_asked_to_quit_and_is_slow_to_go_is_not_ended`.
- `test_the_reads_own_refusal_stands_whatever_closing_does`: a task whose ID is text, and `FileClose` busy or blocked. The reason names the task; "ended" and the leveling sentence come after it.
- `test_the_reader_leaves_once_somebody_has_answered_the_question`: a question on the screen outlasts the allowance and is then answered. No further row is asked for. If the window goes with the question, Project is closed and not ended, leveling is on, nothing is said to be left, and the next file is read. If a window stays, Project is left alone and both are said.
- `test_after_the_hour_project_is_closed_and_not_ended`, with a short total.
- `test_a_project_that_went_by_itself_is_not_said_to_have_been_ended`.
- `test_a_thread_that_does_not_come_back_is_said_and_not_blamed_on_a_project`: a row that stays blocked when Project has gone. The first sentence says that the read has not come back yet. The next read says to restart the tool and does not mention Task Manager, also while the analyst's own Project is running.
- `test_a_process_table_that_cannot_be_read_does_not_save_a_hung_project`: ended once, and "could not check".
- `test_a_second_ctrl_c_does_not_save_a_hung_project`: the second one comes in the first listing after the first, or in the wait for the thread. Ended in both.
- `test_the_next_file_after_a_silent_start_and_after_a_silent_open`: one launch for three files, the same words each time; after a silent open the next file is read.
- `test_a_start_that_gets_no_answer_says_what_became_of_it`.

**A Project that somebody works in**

- `test_a_file_they_open_in_it_is_not_quit_over`: the analyst's file lands during a row, at `UserControl`, at `FileClose` or at `Quit`; a question of theirs keeps Project busy for 0, 0.03, 0.08, 0.13 or 0.25 s (the busy minute is 0.05 here); and Project names the file, or does not. It is never closed, quit over or ended. Landing in the same instant as the call itself, with no busy spell, is skipped: nothing can see that.
- `test_a_file_of_theirs_once_seen_is_not_forgotten`: theirs is in front at the second look after the read and ours again at the third. No `FileClose`, no `Quit`.
- `test_a_new_project_of_theirs_is_not_quit_over_after_a_refused_open`: "Project2", never saved, in front after `FileOpenEx` was refused. Left alone with a window, quit without one.
- `test_a_project_that_shows_a_window_at_the_hand_over_is_not_ours`: refused, `Visible` never set, no `Quit`.
- `test_a_window_that_comes_while_project_is_busy_is_not_hidden`: busy when it is asked to hide, and their window is there when it is free again.
- `test_a_launch_that_comes_back_too_late_is_quit_only_if_nobody_can_see_it`.

**Leveling and the log**

- `test_leveling_that_may_still_be_off_is_said_with_the_file`: Project ended while closing; the setting accepted and not changed; busy at the restore; a thread that never returns.
- `test_leveling_that_may_still_be_off_is_said_with_a_refusal`, and in the log.
- `test_ctrl_c_leaves_word_of_leveling_too`: on the record.
- `test_the_reading_thread_writes_nothing_to_the_launchers_window`: a handler at WARNING on `app` notes the thread of every line. The calendar line and the leveling line are there, and none is from `msproject-read`.

### 6.3 Additions

- `tests/test_msproject_session.py`: `test_a_project_with_a_window_is_not_handed_over`, with a plain `work`, so that the session's own look is what is tested and not the reader's.
- `tests/test_documents_mpp.py`: `afterwards` comes last and once behind a `ProjectTimeoutError`, `COMUnavailableError`, `MPOpenError` and `CorruptScheduleError`; and it stands under a file that was read, but in no section the model gets.
- `tests/test_parsers_check.py`, B1: the waits are printed, and the one above the tool's limit is named; a read stopped by silence, by Ctrl+C or by a refusal still prints its waits, and `AFTERWARDS` once, before "Stopped." or "STOPPED"; `AFTERWARDS` after the first line of a good run; `no window of it showing` or `A window of it showing`; a silent start stops the check.
- `tests/test_parsers_check.py`, B2, on a stand-in with 0.1 s in place of 20: as expected, with no file opened and leveling untouched, and the second half run after it; an ending that does nothing, with a quick and with a slow command, is never "yes", and Project is closed by the reader afterwards; a window that appears meanwhile, left running and said; a window at the hand-over, printed although the read is refused; a Project that goes by itself, which proves nothing.

The two new files take about 20 seconds together, nearly all of it in the second. They were run six times on a loaded machine and did not waver.

## 7. Existing tests that change, and how

**`tests/test_msproject_session.py`**

- `_run` (:54): `timeout` becomes `silence`, one number that a new helper `_allow(seconds)` spreads over the four phases. :218, :242, :265 and :398 call the session directly and pass `allowances=_allow(5.0)`. Every other `timeout=` in the file becomes `silence=`. The two Ctrl+C tests (:409, :435) change in nothing else.
- `test_a_launch_that_comes_back_after_everybody_left_ends_nothing` (:343): `ProjectStartError`, "while it was starting". Its last line said that the next file is not refused; now it is, by the session itself. Hold instead that the late launch leaves the quiet period as it found it.
- `test_a_start_that_blocks_is_ended_at_the_deadline` (:467) and `test_a_start_slower_than_the_deadline_does_not_go_on_to_read` (:544): `ProjectStartError`. The first also: "while it was starting. This tool ended the hidden".
- `test_a_hung_instance_that_shows_a_window_is_left_to_the_analyst` (:520): the window shows only after the hand-over, or the read is refused there. `work` enters `reading`. The second read uses the same process table, because an empty one now means that Project has gone.
- `test_a_read_that_hangs_ends_the_instance_it_started` (:569): `work` enters `reading`, and the whole sentence stands in place of the word "password".
- `test_with_two_instances_running_a_hang_ends_neither` (:589): enters `reading`, and matches the sentence about more than one Project.
- `test_a_read_gives_up_waiting_for_its_turn` (:656): `turn=0.05`.
- `test_the_shipped_limits_are_finite` (:689) becomes `test_the_shipped_limits_let_what_speaks_for_itself_speak_first`: exactly four phases; starting above 4 x 30 s plus `EXIT_WAIT_SECONDS`; opening at least 300; reading between twice `BUSY_SECONDS` and 300; closing above three times `BUSY_SECONDS`; the total 3600; the turn at least that; `exit_wait` at most 60.

**`tests/test_parsers_check.py`**

- :165 gains `no window of it showing, ` before "automatic leveling".
- `test_the_whole_read_is_given_longer_than_the_tool_allows` (:432): compares `allowances`. The first read gets more than the tool in every phase, the second gets `ALLOWANCES`.
- `test_a_wait_that_runs_out_does_not_stop_the_other_attempts` (:496): its stand-in takes `allowances` and `record`. Three attempts get `ALLOWANCES`, the one with Project showing gets more in every phase.
- B2: `_Windows` (:644) switches the new half off with `monkeypatch.setattr(check, "_drill_silence", lambda: True)`. In `test_the_drill_ends_the_project_it_started_and_says_what_windows_answered` (:695) the case with a window is no longer quit: one process stays and the new sentence is printed. `test_the_drill_judges_each_process_by_itself` (:738) sets `allowances` where it set `timeout`.

**`tests/test_parsers_com_parser.py`**

- :692: `parser.own_calendars == 1`, an empty log, and the note as before.
- `test_the_window_gets_one_line_and_not_one_for_every_task` (:1161) becomes `test_the_log_counts_the_tasks_with_a_calendar_of_their_own` and goes through `parse_mpp`, as `test_the_log_says_why_and_not_which_file` (:183) does.

**`tests/test_parsers_leveling.py`**: `test_somebody_elses_file_is_not_leveled_to_put_the_setting_back` (:145) and `test_a_setting_that_cannot_be_put_back_is_reported_and_project_still_quits` (:161) go through `parse_mpp` and hold the line under the file as well as the log.

**`tests/test_parsers_exceptions.py`**: `test_no_reason_is_built_from_a_path_an_error_or_file_content` (:78) gets `allowed |= {"over", "given"}`, with the comment that they are what ran out and after how long, both in this package's own words.

## 8. Deliberate breakages to try

Each was made in the code of section 4 and run against the test files of sections 6 and 7 (run). The test named is the first that failed; the run stopped there. **Try one that changes nothing as well, for instance `left = over = ""` for `over = left = ""`: it must survive.**

**`progress.py`**

| Breakage | Test that notices |
|---|---|
| the flag is looked at while closing too | `test_once_nobody_waits_nothing_is_asked_but_to_close` |
| the next phase counts as an answer | `test_the_end_of_a_long_open_is_not_held_to_the_time_a_row_is_given` |
| an hour asleep counts | `test_an_hour_asleep_is_not_an_hour_without_an_answer` |

**`_com_helpers.py`**

| Breakage | Test that notices |
|---|---|
| an answer is not noted | `test_an_answer_and_a_refusal_are_noted_and_busy_is_not` |
| a refusal is not noted as an answer | `test_an_answer_and_a_refusal_are_noted_and_busy_is_not` |
| busy counts as an answer | `test_an_answer_and_a_refusal_are_noted_and_busy_is_not` |
| a busy minute within another question counts | `test_an_answer_and_a_refusal_are_noted_and_busy_is_not` |
| the flag is not looked at | `test_once_nobody_waits_nothing_is_asked_but_to_close` |
| the busy wait counts sleep | `test_a_busy_project_is_waited_for_while_awake` |

**`msproject_session.py`**

| Breakage | Test that notices |
|---|---|
| the first answer's wait counts sleep | `test_a_first_answer_is_waited_for_while_awake` |
| silence is measured from the start of the read | `test_a_read_that_is_answered_goes_on_for_as_long_as_it_takes` |
| one phase's time is used for all | `test_each_phase_has_its_own_time_without_an_answer` |
| the hour cuts a closing short | `test_the_hour_does_not_cut_a_closing_short` |
| the hour is found without an answer | `test_after_the_hour_the_reader_is_told_and_has_time_to_close` |
| after the hour the reader is not told | `test_after_the_hour_the_reader_is_told_and_has_time_to_close` |
| a refusal of the read's own is lost while closing | `test_the_reads_own_refusal_stands_whatever_closing_does` |
| a window is not asked for before an ending | `test_a_project_that_never_answers_is_ended_only_if_it_is_ours_and_hidden` |
| the lone process is ended without asking who started it | `test_a_project_that_never_answers_is_ended_only_if_it_is_ours_and_hidden` |
| two processes and one is ended | `test_a_project_that_never_answers_beside_another_is_left_alone` |
| ended is said without looking | `test_ended_is_said_only_of_a_process_that_went` |
| one that went by itself is said to have been ended | `test_a_project_that_went_by_itself_is_not_said_to_have_been_ended` |
| no list, no ending | `test_a_process_table_that_cannot_be_read_does_not_save_a_hung_project` |
| Ctrl+C looks first | `test_a_second_ctrl_c_does_not_save_a_hung_project` |
| the hand-over does not look for a window | `test_a_project_with_a_window_is_not_handed_over` |
| a late launch is quit whoever sees it | `test_a_launch_that_comes_back_too_late_is_quit_only_if_nobody_can_see_it` |
| a late launch is never quit | `test_a_start_slower_than_the_deadline_does_not_go_on_to_read` |
| a Project the reader could not close is left | `test_a_file_read_whole_is_kept_when_closing_it_fails` |
| one that was asked to quit and is slow is ended | `test_a_project_opened_between_the_check_and_the_start_is_refused` |
| it is ended a second time | `test_a_process_table_that_cannot_be_read_does_not_save_a_hung_project` |
| given up, the exit is not waited for | `test_the_reader_leaves_once_somebody_has_answered_the_question` |
| what was left is not said with what stands | `test_a_file_read_whole_is_kept_when_closing_it_fails` |
| what was left is said twice | `test_a_question_that_is_not_answered` |
| a thread that did not come back is not said | `test_a_thread_that_does_not_come_back_is_said_and_not_blamed_on_a_project` |
| the next read is told to end a Project that has gone | `test_a_thread_that_does_not_come_back_is_said_and_not_blamed_on_a_project` |
| a silent start does not quiet the next files | `test_the_next_file_after_a_silent_start_and_after_a_silent_open` |
| any silence quiets the next files | `test_a_hung_instance_that_shows_a_window_is_left_to_the_analyst` |
| the turn is five minutes again | `test_the_shipped_limits_let_what_speaks_for_itself_speak_first` |
| closing gets less than the reader's own waits | `test_the_shipped_limits_let_what_speaks_for_itself_speak_first` |

**`com_parser.py`**

| Breakage | Test that notices |
|---|---|
| what was read whole is not kept | `test_a_file_read_whole_is_kept_when_closing_it_fails` |
| it is kept before the last question | `test_a_project_gone_before_the_last_answer_gives_no_file` |
| the reader hides whatever it was given | `test_a_window_that_comes_while_project_is_busy_is_not_hidden` |
| in doubt a window is not asked for | `test_the_reader_leaves_once_somebody_has_answered_the_question` |
| a file Project does not name counts as ours | `test_a_file_they_open_in_it_is_not_quit_over` |
| once given up a window is not enough | `test_the_reader_leaves_once_somebody_has_answered_the_question` |
| a bare title after a refused open counts as ours | `test_a_new_project_of_theirs_is_not_quit_over_after_a_refused_open` |
| theirs is forgotten once ours is in front again | `test_a_file_of_theirs_once_seen_is_not_forgotten` |
| whose file is in front is not looked at again at every try | `test_a_file_they_open_in_it_is_not_quit_over` |
| leveling is said to be back without looking | `test_leveling_that_may_still_be_off_is_said_with_the_file` |
| leveling off is not noted | `test_the_reader_leaves_once_somebody_has_answered_the_question` |
| the calendar line is written by the reading thread | `test_the_reading_thread_writes_nothing_to_the_launchers_window` |

**`check.py`**

| Breakage | Test that notices |
|---|---|
| the check reads with the tool's own limits | `test_the_whole_read_is_given_longer_than_the_tool_allows` |
| the check hides what a stopped read had waited | `test_a_read_that_is_stopped_still_shows_its_waits_and_what_is_left_to_do` |
| the check does not say what is left to do | `test_a_read_that_is_stopped_still_shows_its_waits_and_what_is_left_to_do` |
| the drill quits a Project somebody can see | `test_the_drill_ends_the_project_it_started_and_says_what_windows_answered` |
| the drill's reader gives up waiting by itself | `test_an_ending_that_does_nothing_never_passes_for_one` |
| the drill trusts the sentence of a failed ending | `test_an_ending_that_does_nothing_never_passes_for_one` |
| the drill switches leveling | `test_the_drill_shows_a_silent_project_being_ended` |
| the second half runs first | `test_an_ending_that_does_nothing_never_passes_for_one` |

**`documents/mpp.py`**

| Breakage | Test that notices |
|---|---|
| the chat does not say what is left to do | `test_what_is_left_to_see_to_in_project_comes_last` |
| nor does the line under a file that was read | `test_what_is_left_to_see_to_stands_under_a_file_that_was_read` |

## 9. What only a run on the workstation can show

One sitting, after both units. **The read comes first**, because a forced end may be what makes the next start fail. Project closed, leveling as the operator has it.

```text
git log -1 --format=%h
.\.venv\Scripts\python.exe -m app.parsers.check
.\.venv\Scripts\python.exe -m app.parsers.check --drill
```

Then open Project by hand and look for anything unusual, and at Leveling Options.

| What to look at | Good | If not |
|---|---|---|
| The first line of the check | "no window of it showing" | "A window of it showing": in doubt the reader would then leave its own Project running. A healthy read does not depend on it. Send it back before relying on the chat. |
| The counts | the same as before this unit | Send it back. |
| The "longest wait" lines (a phase shorter than a quarter second has none) | far below 180, 300, 120 and 240 | The limits rest on these from now on. A line "THE TOOL ITSELF GIVES UP" means that the limit is too short for this machine. |
| `AFTERWARDS` | no such line | It says what to do. |
| "showing a window when it was handed over" | no | **Every read would be refused as "Microsoft Project is open".** The check's read would have said so already. Do not merge. |
| "ended by its process id" and "the reading thread came back" | yes, yes | The second one shows that the reader's questions to a Project that has gone come back. |
| The second half | as expected | "THE START REALLY FAILED": a start seconds after a forced end does not work here. "Add the file again" would then be the wrong advice after one. |

If the operator is willing: set leveling to Automatic in a blank project, run the check once more, and look at the setting. No `AFTERWARDS`, and Automatic afterwards, shows that the setting reads back as it was set.

**What stays unknown after that:**

- Whether ending Project frees a call that is blocked inside it. The drill's thread is not inside one. If it does not, 3.2 and 3.4 say to restart the tool.
- Whether a file the analyst opens during a read lands in the tool's Project at all, and whether it then shows a window. The tests assume both.
- What a real silence looks like, and what Project keeps of the leveling setting after a forced end.
- Whether a console window with text selected in it holds back what a program writes there. That is general knowledge about Windows, not something seen here.
- How long the operator's browser keeps a request open that says nothing. A second file dropped during a long read can now wait more than an hour. Within one drop the page sends the files one after another (`chat.js:612`).

## 10. Left out, documents, order of work

**Left out**

- Steps 8 and 9 of the build order: the live count and the Stop button. The operator parked them.
- From step 7: 0x80010109, which nobody has seen Project answer with; telling the reader that its Project has gone, which would save about ten seconds after a forced end; and the two leveling figures on `read_check`, which `afterwards` replaces.
- A clean-up of the upload folder when the tool starts (next paragraph).

**Since 2026-12-23 the next start deletes the copy** (`HANDOFF.md §8.1av`); the hidden Project below is still so. **Tell the operator when this is handed over.** Stopping the tool while a file is being read leaves two things behind: the temporary copy of that schedule, in the `asas_uploads` folder of `%TEMP%` or in the folder that `UPLOAD_ROOT` names, and a hidden Project (WINPROJ.EXE). `scripts/Stop-AnalystAI.ps1` ends the server at once, so no clean-up runs, and nothing looks for such a copy when the tool starts. That is so today, but a read could take five minutes and may now take an hour. The folder also holds the legacy dashboard's files, so it cannot simply be emptied. It is a small unit of its own, and worth one.

**Documents, in the same commits**

- `README.md:148`, in place of the two sentences: *"**A read is given up when Microsoft Project stops answering**: after three minutes while it starts, five while it opens the file, two while the file is read and four while Project is closed, and after an hour in any case. The message says which, and what became of the Project it was using. A file that asks a question when it opens, such as one with a password, cannot be read."* And a new point: *"**Do not stop the tool while it is reading a file.** The temporary copy of the schedule and a hidden Project would stay behind."*
- `app/parsers/README.md:21-23`: "gives up after five minutes" becomes "gives a read up when Project has answered nothing for as long as `ALLOWANCES` in `msproject_session.py` says, or after an hour". In the table, `ProjectStartError`: "Windows could not start Project, or it gave no answer while it was starting". `ProjectTimeoutError`: "Project stopped answering, or the hour was over". The paragraph on `--drill` names both halves. One sentence on `Schedule.afterwards` and `ParserError.afterwards`.
- `docs/BUILD-PLAN.md:3068`: add the date and that Project is now ended only when it has stopped answering or could not be closed, and that the analyst is told that the setting may be off.
- `docs/STATE/READER-UNIT-DESIGN.md`: steps 7 and 10 built, and where this differs: the limits, one drill in two halves, `afterwards` in place of two figures, the wait for a turn. `HANDOFF.md` and `NEXT-SESSION-PROMPT.md` as after every unit.

**Order of work**

1. The two new test files and the changed tests, seen red.
2. `progress.py` and `when_free`. `test_parsers_progress.py` turns green but for the cases on `_watch`.
3. `msproject_session.py`, then `exceptions.py`. `test_msproject_session.py` turns green.
4. `com_parser.py`, `schedule.py`, `mpp.py`. `test_parsers_silence.py` turns green.
5. `check.py` without the drill. Whole suite, `ruff`, the breakages of section 8 for B1, one reviewing agent, commit.
6. B2: the drill and its tests, its breakages, commit. Then the pull request and the sitting of section 9.
