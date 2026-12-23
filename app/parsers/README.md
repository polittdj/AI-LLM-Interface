# `app/parsers/` — MS Project `.mpp` Parser

## Purpose

Translate a Microsoft Project `.mpp` file into a validated
`app.models.Schedule` via `win32com` COM automation. This package
is the **only** place in the application that imports `win32com`
(audit H7 / M3 AC A7); every downstream module — the CPM engine,
the DCMA metric layer, the NASA overlay, the comparator, the
manipulation engine, the AI backend, the Flask routes — consumes
the parsed `Schedule` and stays parser-agnostic.

## Public API

```python
from app.parsers import parse_mpp

schedule = parse_mpp("C:/Tool/schedules/baseline.mpp")
```

`parse_mpp` is the entry point to use. It refuses to run while the
analyst has Microsoft Project open, runs one read at a time and gives up
after five minutes (`msproject_session.py`). `MPProjectParser` on its own
has none of those protections; it is there for the tests and for
`parse_mpp` to build on.

`strict_links=False` leaves out a predecessor link the parser cannot
read, and records it in `Schedule.reader_notes`, instead of refusing the
file. Only a caller that shows the schedule may use it: a critical path
computed with a link missing is wrong.

A read is whole or refused. What Project will not give after three tries,
and a count that does not agree with Project's own, raise
`IncompleteReadError`. `Schedule.read_check` holds the figures the read was
held to (`read_check.py` has the rule).

Errors are all `ParserError` subclasses so callers can catch broadly.

### Errors

| Class | When it is raised |
|---|---|
| `COMUnavailableError` | `win32com` absent or MS Project not registered (parser gotcha P1) |
| `MPOpenError` | Project did not open the file (P2). `reason` says which of four things happened |
| `CorruptScheduleError` | MS Project opened the file but extraction failed (P3, P7, model validation failures) |
| `IncompleteReadError` | A row, a resource, an assignment or a value that Project lists was not read. A `CorruptScheduleError` that carries the figures |
| `UnsupportedVersionError` | File vintage pre-dates the supported COM surface |
| `ProjectBusyError` | Microsoft Project is open, or another read holds it. The text is for the analyst |
| `ProjectStartError` | Windows could not start Project. Says what became of a process the attempt left. The text is for the analyst |
| `ProjectTimeoutError` | The deadline passed. The text is for the analyst |
| `MacroSecurityError` | Project would not turn macros off, so the file was not opened. The text is for the analyst |

All descend from `ParserError`. `LevelingError` and the last four share `ReadRefusedError`,
whose text a surface may show as it is. Every other message may carry a
path or file content; what a surface may show, and what the log gets, is
`reason_of(exc)`.

### When a file is refused

On the workstation, from the repository folder, with Project closed:

```
.\.venv\Scripts\python.exe -m app.parsers.check
```

It opens a copy as the reader does, and if that works reads all of it and
prints the counts, how they compare with Project's own, and the time. If
not, it tries the original file and the fewest options, and then lets
Project show its own message. The output is fixed sentences, numbers and
exception class names, so it can be pasted.

`--withhold-a-row` then reads the file once more with one task row kept from
the reader. That read must be refused, which shows on a real file that a lost
row is noticed.

`--drill` reads no file. It starts a hidden Project of the tool's own, acts
as if the start had failed, and shows what the clean-up does.

## Design Contract

* **No named arguments, on any call to Project.** Its object takes none
  when it was wrapped while Project was starting, and pywin32 otherwise
  drops every argument after the first one left out, without an error.
  `FileOpenEx` goes through `open_arguments`.
* **Read-only.** `ReadOnly` is given and the file is closed unsaved
  (skill §3.9 / Gotcha 9). The parser never mutates the source file.
* **Headless.** `Visible = False` and `DisplayAlerts = False` are
  assigned **before** `FileOpenEx` to suppress MS Project modal dialogs
  (skill §3.2 / Gotcha 2).
* **Tz-aware UTC at the boundary.** COM returns naive locale-formatted
  datetimes (skill §3.10 / Gotcha 10). The parser attaches UTC at
  the boundary; every field on the returned `Schedule` carries a
  tz-aware datetime. This is the amendment **AM1** landed in the
  Milestone 3 PR: skill §3.10 now reads *"M3 COM adapter attaches
  UTC at the parser boundary; models carry tz-aware datetimes
  thereafter."*
* **UniqueID is the sole task identity** (BUILD-PLAN §2.7 / skill §5).
  `Task.ID` is captured for UI display only. The MS Project
  `Predecessors` column references Task IDs, not UniqueIDs — the
  parser builds an `id_map` in pass 1 and translates in pass 2
  (parser gotcha P6).
* **Durations / slack / lag in minutes** (skill §3.5 / Gotcha 5).
  Working-day conversion is the engine layer's responsibility
  (routed to `app/engine/duration.py` per BUILD-PLAN §5 M2 AC2
  amendment, landing in M4 or M5 when first consumer arrives —
  this is amendment **AM3** of this PR).

## Parser Gotcha Chosen Behaviors

| Gotcha | Chosen behavior | Rationale |
|---|---|---|
| **P7** — predecessor references a non-existent Task ID | **Raise** `CorruptScheduleError` (unless `strict_links=False`) | Silently dropping a logic link would corrupt the CPM result and hide a manipulation signal. Fail-fast matches "no analysis before parser validated" (skill §4). |
| **P12** — blank task rows | Skip a row that Project answers with nothing, and count it. A row that raises is blank only if Project's own count of tasks says so | Until 2026-12-23 a row with no Unique ID, or with neither a name nor a duration, was dropped too, and nothing said so. |
| **P15** — schedules with 10k+ tasks | Iterate by `Count` + `Item(i)` rather than materializing `Tasks` | Real-COM target is <5 min on 10k tasks (unmockable in CI). The mocked fixture asserts the parse completes in <30 s. |

## CUI Discipline

Log lines from this package carry file paths, absolute task counts,
and parse-duration metrics only — never task names, WBS labels, or
resource names (`cui-compliance-constraints §2d`). The returned
`Schedule` carries CUI-bearing fields (`Task.name`, `Task.wbs`,
`Resource.name`); those are sanitized by the Milestone 12
`DataSanitizer` before any AI prompt is built.

## CI Skip Behavior

`win32com` is Windows-only (`pywin32>=306; sys_platform == 'win32'`
in `requirements.txt`). On Linux CI the parser module imports
cleanly — `win32com` is imported lazily inside `_default_dispatch`
— and a call to `parse_mpp(...)` surfaces `COMUnavailableError`
with an actionable message. Tests that would require a live COM
server are skipped explicitly via the dependency-injected
`dispatch` callable rather than via `pytest.importorskip`, which
keeps every gotcha path under test on Linux.

## Test Coverage

* `tests/test_parsers_exceptions.py` — exception hierarchy.
* `tests/test_parsers_com_helpers.py` — pure helper functions
  (date coercion, minutes cast, enum mappings, `safe_get`).
* `tests/test_parsers_predecessor.py` — MS Project predecessor
  string grammar, Task ID → UniqueID translation, lag-unit
  arithmetic.
* `tests/test_parsers_com_parser.py` — parser integration with
  synthetic COM-shaped doubles (`tests/fixtures/`). Covers every
  parser gotcha P1–P15.

No real `.mpp` fixtures are committed (CUI rule 2c).

## Milestone 4+ Consumers

The parser's only job is to hand downstream layers a validated
`Schedule`. The CPM engine (M4), DCMA metrics (M5–M7), NASA overlay
(M8), comparator (M9), driving-path tracer (M10), and manipulation
engine (M11) each accept `Schedule` as input and never re-enter
this module.
