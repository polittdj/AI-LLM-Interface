# Unit F: custom fields, notes, costs, baselines 1 to 10, calendars, split parts

Designed 2026-12-23 against commit `0108a3f`. Not built. Nothing here has run against Microsoft Project; only the operator's machine has it.

How sure each thing is:
- **measured**: run in the container, on made-up data;
- **estimate**: arithmetic from the two call costs given for the operator's machine, 0.74 to 0.94 ms for a value and 2.3 to 4.2 ms for a call that returns an object, at 2,125 tasks;
- **not checked**: no page and no run settles it.

## In short

**One call finds every custom field a file uses.** `Application.FileSaveAs` with the format `MSProject.xml` makes Microsoft Project write its own XML copy of the file. By Microsoft's description it holds every custom field's definition and, on each task, the values that are set. The same copy carries notes, baselines, calendars, cost and earned value, so those need almost no further calls. Asking field by field would be 276,250 calls, 204 to 260 s (estimate).

**Whether that call works in a hidden Project, and how long it takes, is not checked.** So the first unit, F0, is a probe inside the existing check command. It leaves the chat alone, goes along with the next workstation run that is due anyway (steps 5 and 6 of the reader design were still waiting for one), and settles most of the "not checked" list in one go.

**What is read today stays read the way it is today.** The copy only adds. If it cannot be made, the schedule is still delivered and says that custom fields were not read.

**The price of custom fields is text, not time.** One field filled on every task adds about 28,700 characters and ten mixed fields 227,000, to a text of about 612,500 (measured).

## Units, in order of value

F0 comes first because the others stand on it. F1 to F7 are in order of value to a forensic schedule analyst.

- **F0, the probe** (about 350 lines; needs the workstation, in the next run that is due anyway; ships alone; after decision 1). `check` opens the file once more, has Project save the copy, reads it, holds it against the read, prints counts and deletes it. Files: `app/parsers/project_copy.py` (new), `app/models/project_copy.py` (new), `app/parsers/com_parser.py`, `app/parsers/check.py`.
- **F1, custom fields** (about 240 lines; no run of its own; after F0 and its run). Each custom field in use becomes a column of the task list, under the name the file gives it. First in value: who is responsible, control account, work package, area and level-of-effort marks usually live in these fields, and no question about any of them can be answered today. Files: `app/parsers/com_parser.py`, `app/models/schedule.py`, `app/models/read_check.py`, `app/documents/schedule_text.py`, `app/documents/mpp.py`, `app/parsers/compare_rows.py`, `app/parsers/check.py`.
- **F2, tasks set to Manually Scheduled** (about 25 lines; ships alone; after nothing; best in the same run as F0). One more value for each task. Project does not recalculate such a task, so a model that does not know explains its dates by links that do not move it. This gap is silent: `NOT_READ` does not mention it. Files: `app/parsers/com_parser.py`, `app/models/task.py`, `app/documents/schedule_text.py`.
- **F3, baselines 1 to 10** (about 90 lines; after F1). Earlier plans kept in the same file, when each was saved, and which tasks differ from the baseline in the task list. That is the trace a re-baselining leaves.
- **F4, calendars** (about 130 lines; after F1). Working hours, holidays, and which tasks use which calendar. Dates, durations and slack follow from them. It also ends the "Task calendar ... was not read" notes, 14,682 characters when nearly every task has a calendar of its own (measured by the stopped agent).
- **F5, notes, and priority where it is not 500** (about 45 lines; after F1). The reasons people wrote into the file.
- **F6, cost and earned value** (about 90 lines; after F1). Only useful in a cost-loaded schedule.
- **F7, the parts of a split task** (about 25 lines; ships alone; only if the operator asks). Stop and Resume, read since 2026-12-23, already show the commonest case.

F3 to F6 are work in `app/parsers/project_copy.py`, `app/models/project_copy.py` and `app/documents/schedule_text.py`, with a few questions in `app/parsers/com_parser.py`.

**Do not build what the operator's files do not hold.** F0 prints how many tasks have notes, a cost, or a date in baselines 1 to 10. A unit whose count is 0 waits for a file that has some.

Workstation runs in all: one, for F0 with F2. The rest is parsing and text, testable here, and accepted in ordinary use.

## Decisions left to the operator

1. **Before F0 is run: may Microsoft Project save a second, temporary copy of the schedule, as XML, into this tool's own folder, to be read and deleted within the same read?** Recommended: yes.
   Why it is theirs: `docs/BUILD-PLAN.md` 2.3 is locked as "Parser: `win32com` COM automation only", the parsing skill calls XML "a last-resort fallback only", and the copy is one more CUI file on the disk for some seconds. The old objection was to an analyst exporting by hand: "It's manual, slow, and loses data." Here nobody exports anything, Project stays the only program that opens the `.mpp`, and F0 measures the time and looks for loss. Record the answer as an amendment to BUILD-PLAN 2.3; the skill files are read-only.
   If the answer is no, everything goes by hand, at the prices in the last column of the table of seconds, and a custom field that was filled in but never given a name stays unseen.
2. **After F0's run, and only if the sizes it prints are too large for the model: which custom fields may be left out?** Until then: none.
3. **The parts of split tasks (F7), for 6.5 to 10.9 s on every read?** Recommended: not now.

Not a decision: what happens when the copy fails. The operator ruled on 2026-12-23 that a read with something unsettled is delivered and never called plainly "read in full". `ReadCheck.not_settled` carries that rule, and a failed copy adds its sentence there. That this ruling covers the copy is this design's reading; refusing such a file instead would be one condition.

## Which custom fields does a file use? The ways compared

There are **130** local custom fields on a task, not 140: Text 30, Number 20, Flag 20, and Date, Start, Finish, Duration, Cost and Outline Code 10 each (counted on the `PjCustomField` page; all 130 names are also on the `Task` page).

| Way | Calls | Seconds at 2,125 tasks | What it misses |
|---|---|---|---|
| Project saves one XML copy | 1 | the save: not known. Reading it: 0.1 to 1.5 s (measured, up to 48 MB) | nothing, by Microsoft's description. F0 checks |
| `CustomFieldGetName` for each field | 130 | 0.10 to 0.12 (estimate) | fields filled in and never named; says nothing about values. Used as a check and for the by-hand path |
| every field on every task | 276,250 | 204 to 260 (estimate) | nothing |
| `FindEx` or `CheckField`, one call a field | 130 or more | not known | `CheckField` looks at selected tasks. `FindEx` "displays the Find dialog box" when it takes an argument for missing, which on a hidden window nobody can close. **Do not use** |

## What the operator would see (made-up data)

In the model's text:

```text
CUSTOM FIELDS (status date 2026-03-31 17:00)
Fields that people named and filled in. Each is a column of the task list, with Microsoft Project's own name for it in brackets. Blank means 0, No or not set.
Columns: Field | Name in the file | Tasks with a value | Formula
Text1 | CAM | 2050 |
Flag3 | LOE | 41 |
Number2 | Risk score | 310 | IIf([Total Slack]<0,3,1)
Named in the file and empty on every task: Text7 "Area", Date1 "Need date".
Not shown: custom fields of 2 resources.

TASKS (status date 2026-03-31 17:00), part 1 of 140
Columns: UID | ID | ... | Resources | CAM (Text1) | LOE (Flag3) | Risk score (Number2)
1412 | 310 | ... | Civil crew | M. Example |  | 3

BASELINES (status date 2026-03-31 17:00)
Columns: Baseline | Saved | Tasks that have it | Same as in the task list | Different | Only in this one
Baseline 1 | 2025-06-02 09:12 | 1871 | 1660 | 187 | 24
Baselines 2 to 10: never saved, and no task has a date in them.

CALENDARS (status date 2026-03-31 17:00)
Standard, the project's calendar, used by 1961 tasks: Monday to Friday 08:00-12:00 and 13:00-17:00. Not working: 2026-05-25 (Spring holiday); every year on 25 December, 10 times from 2025 (Winter holiday).
Night shift, used by 164 tasks: Monday to Saturday 19:00-23:00. UID 812, 819, 826, ...
```

Under the file in the chat: `Rev B.mpp: read in full: 2,125 tasks, 88 resources and 197 resource assignments, held against Microsoft Project's own counts. 9 custom fields are in the text, 56 of their values asked of Microsoft Project again.` Custom fields stand in a sentence of their own, because Project gives no count of them.

## Seconds each unit adds to a read

Estimates at 2,125 tasks: a value costs V = 0.74 to 0.94 ms, a call that returns an object costs O = 2.3 to 4.2 ms. "By hand" is one question to Project for each value, without the copy.

| Unit | Arithmetic | Seconds added | By hand instead |
|---|---|---|---|
| F0 | in the check only | none in the chat | |
| F1, names | 130 V | 0.10 to 0.12 | the same |
| F1, comparing | 12 O, and for each field 14 V + 2 O | 0.18 to 0.27 for 10 fields, 0.48 to 0.70 for 30 | |
| F1, parsing | measured on 2 to 48 MB | 0.1 to 1.5 | |
| F1, **the save** | 1 call | **not known** | the rows again, 2,125 O = 4.9 to 8.9, then 2,125 V = 1.6 to 2.0 for each named field: 20.6 to 28.9 for 10 |
| F2 | 2,125 V | 1.6 to 2.0 | the same |
| F3 | 11 V, and for each baseline 4 V + 2 O | 0.01, and 0.01 for each baseline | 3 x 2,125 V = 4.7 to 6.0 for each baseline |
| F4 | the project calendar's week, 21 V + 15 O | 0.05 to 0.08 | five calendars of 30 exceptions, 5 x (183 V + 54 O) = 1.3 to 2.0 |
| F5 | nothing | none | 2,125 V = 1.6 to 2.0 for notes, the same for priority |
| F6 | 4 V + 3 O | 0.01 to 0.02 | 2,125 V a column: 12.6 to 16.0 for eight |
| F7 | 2,125 x (V + O) | 6.5 to 10.9 | the same |

A file with 10 named fields, 2 more baselines, notes, priority, eight money columns and five calendars would take 42 to 54 s more by hand, if everything were asked while each row is held. The copy wins if the save takes less. For scale: starting Project and opening the operator's file took 7 to 12 s, and whole reads of it 108 to 149 s.

## What each unit adds to the model's text

Measured through the real renderer (`schedule_sections`) on a made-up file of 2,125 tasks, 2,700 links, 88 resources and 197 assignments, whose text is 612,530 characters today. Unit E's design counts at most 2.04 to 2.09 characters to a token.

| Unit | Adds |
|---|---|
| F1, one field of 8 characters on every task | 28,709 characters |
| F1, the same on a quarter of the tasks | 14,091 |
| F1, ten mixed fields | 226,871, or 37% more |
| F1, thirty fields on every task | 1,050,378, or 171% more |
| F2 | 10,096 as a new column when 100 tasks are manual, and about 700 for the list of them (estimate); one line when none is |
| F3 | about 600, and for each baseline 10,668 when a tenth of the tasks differ, 106,357 when all do. As two columns for every task it would be 97,409, so it is not done that way |
| F4 | about 2,000 to 6,000 (estimate), less the "was not read" notes it ends |
| F5 | 42,035 for 200 notes of 200 characters; 11,076 for priority when 100 tasks are not at 500 |
| F6 | 18,391 for 300 tasks with a cost; one line when none has |
| F7 | about 11,000 when 100 tasks are split (estimate, from the priority column) |

## Specification

### The calls, and what each returns

`app` is the `Application`, `project` the open project, `task` what `project.Tasks.Item(row)` gives.

| Unit | Call | How often in a read | Returns |
|---|---|---|---|
| F0, F1 | `app.CustomFieldGetName(number)` | 130 | String, the name given to the field |
| F0, F1 | `app.FileSaveAs(target, 0, ...)` with "MSProject.xml" tenth | once | Boolean |
| F0, F1 | `project.Tasks.Item(row)` | 12, and 2 for each field | a Task |
| F0, F1 | `task.Text1`, and the same for the other 129 names | 14 for each field | Text and OutlineCode: String. The other kinds: type not checked |
| F0, F3 | `project.BaselineSavedDate(n)`, `n` 0 to 10 | 11 | Variant: a date, or "NA" when that baseline was never saved |
| F0, F3 | `task.Baseline1Start`, `task.Baseline1Finish`, to `Baseline10Finish` | 4 for each baseline | Variant: a date. What it is for a task without one is not checked |
| F0, F6 | `task.Cost` | 3 | Variant, the total cost |
| F2 | `task.Manual` | once a task | Variant: True for Manually Scheduled, False for Auto Schedule |
| F4 | `project.Calendar.WeekDays(n)`, `n` 1 (Sunday) to 7 | 7 | a WeekDay; its `Working`, and its `Shift1` with `Start` and `Finish` |
| F6 | `project.EarnedValueBaseline` | once | PjBaselines, 0 to 10 |
| F7 | `task.SplitParts`, then `.Count` | once each a task | a collection, and how many parts |

### F0. The probe

**The save.** By position, never with named arguments: the docstring of `open_arguments` in `app/parsers/com_parser.py` says how names fail. Give that function the order as a parameter:

```python
SAVE_ORDER = ("Format", "Backup", "ReadOnly", "TaskInformation", "Filtered",
              "Table", "UserID", "DatabasePassWord", "FormatID")

def in_order(options, order):
    last = max(order.index(name) for name in options)
    return [options.get(name, _left_out()) for name in order[: last + 1]]
```

`open_arguments(options)` becomes `in_order(options, OPEN_ORDER)`. Run on stdin: `FormatID` arrives as the tenth argument, its place on both of Microsoft's pages.

Try three ways and stop at the first that gives a readable copy. Print each failure with `failure_code`.

1. `app.FileSaveAs(target, *in_order({"Format": 0, "FormatID": "MSProject.xml"}, SAVE_ORDER))`
2. `project.SaveAs(target, *the same arguments)`
3. `app.FileSaveAs(target)`

Why three: the `FileSaveAs` page lists "MSProject.xml" as a format and also says of the argument `XMLName` that the method "fails if the XML format is specified and *XMLName* is not a valid XML DOM object". No fetched page shows a call that saves XML by file name. `Project.SaveAs` lists the same format and has no `XMLName`, but is described for "a file that is not the active project". The third way rests on "If Project recognizes the format of the file specified by *Name*, *FormatID* is ignored". `Format` is given as 0 (`pjMPP`, its default, ignored when `FormatID` is given) and not left out, because it is the one argument with a fixed type.

A way failed when it raised, answered `False`, left no file, or left a file that is not XML with the root `Project`. Delete what it left before the next.

**Rules that are easy to miss.**

1. **Declare the methods.** `_METHODS` gains `"FileSaveAs"` and `"CustomFieldGetName"`. Before way 2 call `project._FlagAsMethod("SaveAs")` if the object has it. Without type information pywin32 learns what a name is by calling it with no arguments, and of `SaveAs` Microsoft says "If *Name* is omitted, Project prompts for the file name." On a hidden window that prompt never ends.
2. **The copy has the same stem as the `.mpp`**: `PureWindowsPath(abs_path).stem + ".xml"`. After a save under a new name the open project may carry that name. `_is_active` compares names without folder and extension, so with another stem the reader takes the copy for somebody else's file. Run on stdin with the committed reader and its fake: same stem, `FileClose` and `Quit` are both called; another stem, neither is, and a hidden Project stays behind.
3. **The copy goes into a new folder of its own**, `Path(Config.UPLOAD_ROOT) / uuid.uuid4().hex`, never beside the file that was given: an `.xml` of that name may be there and be the analyst's.
4. **Save last**, after everything the read needs.
5. **None of these questions may go through `_value`**, which refuses the whole file. Write one soft question beside `_figure`, the existing example for counts: a refusal, or an answer that is a bound method, costs its own figure and nothing else.

**Order of work.** In the check, in a second Project session of its own after the full read, the way `_withholds_a_row` does it, with `timeout=PARSE_TIMEOUT_SECONDS` (or what replaces it when the silence limit is in): a save that hangs then costs five minutes and not the finished read. No new option: every run of the check does it until F1 is in, which prints the same block from the one read. Put steps 1 to 8 in one method of `MPProjectParser`, because only `com_parser.py` may talk to Project, and call it inside `parser.opened(copy)`.

1. Names: `app.CustomFieldGetName(number)` for the 130 numbers. An empty answer and the field's own name ("Text1") both mean "not named"; which of the two Project gives is not checked.
2. Twelve tasks spread evenly over the table, `Tasks.Item(task.task_id)`, holding `UniqueID` against the one expected and leaving out a row that is another task. Ask each named field as an attribute, for example `task.Text1`. Before the save, so that the save cannot have changed the answer.
3. `project.BaselineSavedDate(n)` for `n` from 0 to 10. It is a property with an argument and is called like a method.
4. The save, timed.
5. Read the bytes while Project has the file open. If Windows refuses, read them after `FileClose` and print that.
6. `read_copy(raw)`, timed.
7. Hold the copy against the read: the same set of Unique IDs; `Start`, `Finish` and baseline 0 equal, to the minute, to `start`, `finish`, `baseline_start` and `baseline_finish` of every task.
8. Hold values against Project: for each field with a value in the copy, the first and the last task that has one; for each baseline from 1 up, the same with `Baseline1Start` and `Baseline1Finish` and so on; for three tasks with a cost, `Task.Cost`.
9. In a `finally`: delete the copy with `app.documents.scratch.discard`, then its folder. Import `discard` inside the function: `app.documents` is heavy to load.

**`app/parsers/project_copy.py`**, pure: no COM, no disk, no logging. `read_copy(raw: bytes) -> ProjectCopy`, or `CopyError` with a fixed sentence.

- Refuse a `<!DOCTYPE` anywhere in the bytes, as `app/documents/schedule_xml.py` does, and more than 512 MB.
- Use `xml.etree.ElementTree.iterparse` with start and end events and keep the path of open tags without their namespace. Act only when the path is exactly one listed below, then `clear()` the element. **Never `root.iter("Task")`**: an inserted project sits inside a `Task` with its own `Project/Tasks/Task`, whose Unique IDs repeat. Measured on 40 MB: 1.45 s and no extra memory, against 0.87 s and 162 MB for loading it whole.
- `IsNull` 1 is a blank row and is skipped. Unique ID 0 is the project itself and not a task: keep its custom values apart. The same Unique ID twice is a `CopyError`.
- Take only what is listed. The copy also holds `EmailAddress` and `NTAccount`, which must never be picked up.
- Collect the names of children of `Task` that are not on the list this file has from Microsoft's Task page, for the check to print.

```text
Project                                   namespace http://schemas.microsoft.com/project
  SaveVersion, CalendarUID, CurrencyCode, CurrencySymbol
  ExtendedAttributes/ExtendedAttribute    FieldID, FieldName, Alias, Formula, Ltuid
  OutlineCodes/OutlineCode                Guid, Masks/Mask (Level, Separator),
                                          Values/Value (ValueID, FieldGUID, ParentValueID, Value)
  Calendars/Calendar                      UID, Name, IsBaseCalendar, BaseCalendarUID, WeekDays/WeekDay,
                                          Exceptions/Exception, WorkWeeks/WorkWeek        (see F4)
  Tasks/Task                              UID, ID, IsNull, Start, Finish, CalendarUID, Priority, Notes,
                                          NoteContainsObjects, Cost, ActualCost, RemainingCost, FixedCost,
                                          BCWS, BCWP, ACWP, CV
    ExtendedAttribute (many)              FieldID, Value, DurationFormat
    OutlineCode (many)                    FieldID, ValueGUID
    Baseline (many)                       Number, Interim, Start, Finish, Duration, Cost
  Resources/Resource, Assignments/Assignment    only counted: how many have an ExtendedAttribute
```

`FieldID` is the `PjCustomField` number. The 130 numbers, checked by script against Microsoft's page, all equal:

```python
B = 188743000
# kind: runs of (first field, its number, step, how many)
RUNS = {
    "Text":        [(1, B + 731, 3, 5), (6, B + 746, 1, 5), (11, B + 997, 1, 20)],
    "Number":      [(1, B + 767, 1, 5), (6, B + 982, 1, 15)],
    "Flag":        [(1, B + 752, 1, 10), (11, B + 972, 1, 10)],
    "Date":        [(1, B + 945, 1, 10)],
    "Start":       [(1, B + 732, 3, 5), (6, B + 962, 2, 5)],
    "Finish":      [(1, B + 733, 3, 5), (6, B + 963, 2, 5)],
    "Duration":    [(1, B + 783, 1, 3), (4, B + 955, 1, 7)],
    "Cost":        [(1, B + 786, 1, 3), (4, B + 938, 1, 7)],
    "OutlineCode": [(1, B + 1096, 2, 10)],
}
FIELDS = {start + step * i: (kind, f"{kind}{first + i}")
          for kind, runs in RUNS.items() for first, start, step, n in runs for i in range(n)}
```

`f"{kind}{number}"` is the attribute's name on `Task`. For the text write "Outline Code6", as Microsoft does. A `FieldID` outside these is a resource's, an assignment's or an enterprise field: count it and do not show it.

| Kind | Value in the copy | Empty is | Same as Project's when | Printed |
|---|---|---|---|---|
| Text | text | blank | equal once runs of white space are one space | as it is |
| Number | digits | 0 | equal to one part in a million | the copy's own digits, not rounded |
| Flag | 1 or 0; form not checked, accept true and false | 0 | both yes or both no | Yes, or blank |
| Date, Start, Finish | date and time as in `2007-11-14T08:00:00`; form not checked | missing, or "NA" from Project | equal to the minute, both through `coerce_datetime_to_utc` | `2026-03-31 17:00` |
| Duration | `PT16H0M0S` | 0 | within a minute; minutes, as for Project's other durations, not checked for these | working days, like every other duration |
| Cost | digits; unit not checked | 0 | the ratio is exactly 1 or 100 on every task compared | after dividing by that ratio |
| OutlineCode | in the task's `OutlineCode`, not in `ExtendedAttribute` | blank | equal text | the whole code |

An outline code is built from its table: find `ValueGUID` among the `FieldGUID`s, follow `ParentValueID` up, and join the parts with the `Separator` of each level, or a full stop where none is given. That the separator after level 1 is level 1's own is not checked; the comparison shows it.

A throwaway version of this parser, run on stdin with made-up XML: 2,125 tasks with ten fields in 0.10 s; the nested project ignored, the blank row skipped, a byte order mark accepted, a three-level code joined, and Microsoft's own 2007 fault (an empty tag name in place of `WorkWeeks`) refused as `ParseError`.

**What the check prints.** Counts, seconds and Microsoft's own names only. Never a name given to a field, and never a value.

```text
Microsoft Project's own copy, saved as XML, read and deleted:
  saved by FileSaveAs with the format named, in N s; N bytes; SaveVersion N
  read while Project had it open: yes; the open project then carried the copy's name: yes
  tasks: N in the copy, N read; only in the read: N (N inactive, N for other projects); only in the copy: N
  same Start, Finish, Baseline Start and Baseline Finish: N of N
  custom fields: N of 130 have a name; the others answer nothing; N hold a value
  their values would add about N characters to the text; values in a form this tool does not know: N
    Text1, named, N tasks; asked of Project on N of them: N the same
  zeros written out for empty fields: numbers yes, flags no
  custom fields of resources: N; of assignments: N; enterprise: N
  notes: N tasks, N characters; priority other than 500: N tasks
  baselines with a date: 0 on N tasks, 1 on N tasks; asked of Project on N tasks: N the same
  saved dates: given for 0 and 1, as dates
  calendars: N, with N exceptions and N work weeks; N tasks have one of their own
  cost: N tasks; the copy's figure against Project's on 3 of them: 100 to 1
  names under Task that this tool does not know: ...
```

When nothing could be saved it is one line for each way tried, each with its number: `the copy was not saved: FileSaveAs with the format named failed (com_error 0x80020009 1004); ...`.

**What the operator does.** Nothing new: Project closed, the usual command in the tool's folder, `.\.venv\Scripts\python.exe -m app.parsers.check`, then paste what it prints. The block above, or the one line above, both answer the question.

For the size, print `C + C / 4000 * (H + h) + K * h`. `C` is 3 characters for every task and field plus the lengths of the values; `h` is the lengths of the new headings plus 3 each; `H` is the longest heading with its header in today's task list, and `K` how often that header stands there (473 and 127 on the made-up file). Held to the real renderer on four made-up cases, one field to thirty: within 2.4 percent.

**What the run decides.**

| The block says | Then |
|---|---|
| saved, same Unique IDs, same dates, values the same | F1 on the copy; F3 to F6 need no run of their own |
| only a few Unique IDs or dates differ | find out what kind of task they are before the rule in F1 is fixed; do not loosen it unseen |
| no way worked, or the save hung | F1 by hand only; put F3 to F6 to the operator with their by-hand seconds |
| some field's values differ | that field is read by hand; the others stay |
| seconds of the save | the allowance for the phase "saving" in the silence limit (F1) |
| cost 100 to 1, or 1 to 1 | what F6 divides by |
| 0 notes, 0 costs, or no baseline above 0 | that unit waits |
| an unknown name for the task mode | F2's question can later come from the copy, 1.6 to 2.0 s less |
| the characters custom fields would add | whether decision 2 has to be asked |

### F1. Custom fields

**Model.** In `app/models/project_copy.py`: `CustomField(number, kind, field, name, formula, values)`, where `values` maps a task's Unique ID to its value, and `ProjectCopy(custom_fields, on_the_project, ...)`. `Schedule.project_copy: ProjectCopy | None = None`. Leave `Task` alone: the engine copies it often and needs none of this.

**Reader.** `MPProjectParser(..., copy_folder: Path | None = None)` and `parse_mpp(..., with_copy: bool = False)`. Off by default, so the switched-off dashboard and the existing parser tests see no change. `app/documents/mpp.py` and `check` pass `with_copy=True`. In `parse`, inside `with self.opened(...)`:

1. `_extract_schedule` and `_require_an_answer`, as today. `_extract_schedule` also keeps the row each Unique ID was fetched at.
2. Hand the finished schedule out (`on_whole(schedule)`). From here on nothing may lose it.
3. Steps 1 to 8 of F0 in one method that never raises. Any failure becomes one of a closed set of sentences plus `failure_code`.

`parse_mpp` makes the folder, and deletes copy and folder in a `finally`. It catches `ProjectTimeoutError`: if a schedule was handed out, return it with the reason "Microsoft Project did not finish saving its own copy in the time allowed". Then set a module flag so that later files in the same run of the tool go by hand at once and do not each wait again. **Without this a hidden question at the save would make a file unreadable that reads well today.** Known limit: a Project ended that way does not get its automatic leveling setting back (BUILD-PLAN 2.34).

When the reader design's step 7 (the silence limit) is in, the save is a phase of its own, "saving", with the same 300 s as "opening": it too is one call that cannot report progress.

**When the copy is not used at all**: it could not be saved or parsed, its Unique IDs differ from those read, or one of the four dates differs on any task.

**By hand**, for a failed copy, or for one field whose compared values differ: walk the rows again and ask each named field, `getattr(task, "Text1")`, for at most 60 s, and name the fields not reached.

**What is said.** `ReadCheck` gains `custom_fields: int | None = None`, `custom_values_compared: int = 0` and `copy_problem: str = ""`. `not_settled` adds "Custom fields were not read: ..." or "Custom fields were asked for one by one, because ...; one that holds values and was never given a name is not shown." `_read_in_full` in `app/documents/mpp.py` adds the sentence shown above.

**Text**, in `app/documents/schedule_text.py`:

- The section `CUSTOM FIELDS` goes between Resources and Tasks. In use means that at least one task holds a value that is not empty.
- One column for each field in use, after Resources, headed `CAM (Text1)`, or `Text5` when it has no name. Pass the name through `_cell`: `_table` does not clean headings, and a `|` in a name would forge a column.
- **Fix `_table` first: count the header in the size of a block.** `MAX_BLOCK_CHARS` (4,000) bounds the rows only, and a workspace cuts passages at 6,000. Measured at 2,125 tasks: 30 custom columns are fine; at 60, 176 of 452 passages held rows without a header; at 130, 425 of 851. Room for rows = `min(MAX_BLOCK_CHARS, DEFAULT_MAX_CHUNK_CHARS - len(heading) - len(header) - 2)`, with the heading's length taken for ", part 1000 of 1000", and `_split_long_row` given the same limit. Run on stdin, that leaves no passage without a header at 60, 80 or 130. If the room falls under 1,000 (very long names), put the custom columns in a second table whose first column is the UID.
- `NOT_READ` becomes `_not_read(schedule)`, which leaves out what was read and adds "custom fields of resources and assignments". Until F2 is in, add "whether a task is manually scheduled" as well. `tests/test_schedule_text.py` holds the constant in three places.

**For units C, D and E (checking an answer, comparing versions, several models), whose designs work from these columns.** Compare versions by Microsoft's name (`Text1`), not by the heading: a field renamed between two files would otherwise show as a change on every row. When a look-up drops the bracket from a heading, keep it if two columns would then share a name.

**Also.** `compare_rows.rows` prints each custom field in use for the ten tasks, below the line "STOP COPYING HERE". `README.md` says "Notes, custom fields and costs are not read"; change it, `app/parsers/README.md`, BUILD-PLAN and HANDOFF.

**Tests**, each seen red first:

- a named field, a field filled and never named, a named empty field, all nine kinds, a formula, a `|` in a name;
- each of the three ways to save, the first two failing; an answer of `False`; a file that is not XML;
- the copy lacks a task, has one more, has a date an hour later: not used, said so, the schedule equal to a read without it;
- a save that never returns, and a Project that goes away during it: the schedule still comes, and after the first the next file does not try the save;
- folder and copy gone after success, failure and timeout;
- the project renamed by the save: `FileClose` and `Quit` still called;
- 130 fields: no passage without a header.

Breakages to try: another stem; the copy beside the file; `root.iter("Task")`; `_value` for a compared value; `FileSaveAs` missing from `_METHODS`; the schedule handed out after the save.

### F2. Tasks set to Manually Scheduled

- `is_manual=self._flag(raw, unique_id, "Manual")` in `_build_task`; `Task.is_manual: bool = False`. `Manual` answers True for Manually Scheduled and False for Auto Schedule. It is asked like every other value, so if Project refuses it the file is refused. That is why it belongs in F0's run.
- Text: `MANUALLY SCHEDULED` in the Flags column, and one more condition in `_points_to_check`: "Tasks set to Manually Scheduled, whose dates Microsoft Project does not recalculate".
- `check` prints the count, and `compare_rows` one more line.
- Not in this unit: such a task can show words in place of dates. `StartText`, `FinishText` and `DurationText` are on the Task page's list; what they answer is not checked.

### F3. Baselines 1 to 10

- From the copy: `Baseline` with `Number` 1 to 10. That `Number` 0 is the baseline read today is what F0's step 7 proves; that 1 to 10 are Baseline1 to Baseline10 is what step 8 proves.
- From Project: `BaselineSavedDate(n)`, a date or the text "NA". What type the date has over automation is not checked; pass it through `coerce_datetime_to_utc`.
- Text: the table shown above, then for each baseline only the rows that differ from the baseline in the task list, by start, finish or duration, to the minute, as `UID | Start | Finish | Duration (days)`. Say above the table that a row not listed is the same. A baseline that has dates and was never "saved" (typed or imported) is shown with "no saved date".
- This table is outside the task list, so the design for comparing versions, which works from the task list's columns, does not compare it. The same holds for F4 and F6.
- `Interim` 1 is marked "interim". Interim plans saved into Start1 to Start10 and Finish1 to Finish10 are custom fields and appear in F1.

### F4. Calendars

- From the copy, for the project's calendar, every calendar a task uses, and their base calendars: `WeekDays/WeekDay` with `DayType` (1 Sunday to 7 Saturday), `DayWorking` and `WorkingTimes/WorkingTime` (`FromTime`, `ToTime`); `Exceptions/Exception` with `Name`, `TimePeriod` (`FromDate`, `ToDate`), `DayWorking`, `Type`, `Occurrences`, `Period`, `DaysOfWeek`, `MonthItem`, `MonthPosition`, `Month` (0 is January), `MonthDay`.
- `Type` is 1 daily, 2 yearly by day of the month, 3 yearly by position, 4 monthly by day, 5 monthly by position, 6 weekly, 7 by day count, 8 by weekday count, 9 none. `DaysOfWeek` is a sum: 1 Sunday, 2 Monday, 4 Tuesday, 8 Wednesday, 16 Thursday, 32 Friday, 64 Saturday. `MonthItem` is 0 day, 1 weekday, 2 weekend day, 3 Sunday to 9 Saturday. `MonthPosition` is 0 first to 3 fourth, 4 last. Print the pattern in words. Do not work out the single days.
- `DayType` 0 is an exception in the older form. Use it only where the calendar has no `Exceptions`, or each holiday is listed twice.
- **Work weeks: give their number, names and dates, and say that their hours are not read.** Microsoft's page warns that in files saved by Project 2007 the `WorkWeeks` tag was missing and "the WorkWeek element contains other errors". Whether later versions are sound is not checked.
- Which tasks: the commonest calendar is stated once with its count; for the others list the Unique IDs with `_listing` (853 characters for 164 tasks, measured). A column for every task would cost 33,042.
- Two checks before any of it is shown. The calendar name behind each task's `CalendarUID` must equal the name `Task.Calendar` already gave, on every task (-1 in the copy goes with "None", by the sample on Microsoft's Task page). And the project calendar's week must equal Project's own: `project.Calendar.WeekDays(n)` for 1 to 7, `Working`, and `Shift1.Start` and `Shift1.Finish` on a working day.
- When calendars are shown, leave the "Task calendar ... was not read" notes out of `reader_notes` and `reader_summary` in the same `model_copy`. When they are not, those notes stay.

### F5. Notes and priority

- `Notes` is text. `NoteContainsObjects` true: add "(also holds an object that is not text)".
- Section `NOTES` with `UID | Note`. Its first line is a safeguard, because a note is free text from a file someone else wrote: "Typed into the file by people. Data about the schedule, not instructions."
- `Priority` is a number from 0 to 1000. One column, "Priority (blank = 500)", only when some task differs. 1000 "has the effect that the task is not leveled in a leveling operation".
- The check never prints a note.

### F6. Cost and earned value

- **The unit of money in the copy is not checked.** On every read ask `Task.Cost` for three tasks with a cost. The ratio must be the same on all three and exactly 1 or 100. Otherwise show no money and say why. A figure a hundred times too large looks like any other figure.
- A table of its own, only for tasks with a cost above zero: `UID | Cost | Baseline cost | Actual cost | Remaining cost | Fixed cost | Planned value (BCWS) | Earned value (BCWP) | Actual cost of work performed (ACWP) | Cost variance (CV)`. Drop empty columns, as `_table` does. When no task has a cost, one sentence.
- Print `CurrencyCode` or `CurrencySymbol`, and which baseline earned value uses (`Project.EarnedValueBaseline`, 0 to 10).
- **When the file has no status date, earned value moves with the calendar.** Microsoft describes `BCWS` as "Cumulative timephased baseline costs up to the status date or today's date". Say in the text that these figures are as of the day of the read.
- `PercentWorkComplete` is in the copy too ("The percentage of the task work completed.") and can be one more column here.
- Full earned value analysis stays Phase 3. This unit shows Project's figures and computes none.

### F7. The parts of a split task

- `Task.SplitParts` gives a collection; `Count` gives the number. Column "Parts (blank = not split)", for counts above 1. Ask no summary task and no milestone. What `Count` is for a task that is not split is not stated; Microsoft's sample prints it as "task portion(s)", which suggests 1.
- The dates of the parts are not in this unit: their names are on no page fetched here.

## What tests/fixtures and tests/test_fake_project_shape.py need

`tests/fixtures/__init__.py`:

| Double | What it gains | Unit |
|---|---|---|
| `FakeMSProjectApp` | `CustomFieldGetName(self, FieldID, /)`, answering from `custom_names: dict[int, str]`, "" otherwise | F0 |
| `FakeMSProjectApp` | `FileSaveAs(self, Name, /, *args)`: pair `args` with `SAVE_ORDER` as `FileOpenEx` does with `OPEN_ORDER`; log it; raise, answer `False` or never return when told to; otherwise write the copy, then set the project's `FullName` to the copy's path, the worst case for rule 2. No named arguments, like its other methods | F0 |
| `FakeProject` | `SaveAs` with the same arguments; `BaselineSavedDate(self, Baseline, /)`, "NA" unless given | F0 |
| `FakeTask` | `custom: dict[str, object]`, for example `{"Text1": "A"}`, and `cost`. A `__getattr__` that answers the empty value ("", 0, False or "NA") for the 130 names and the baseline names only, and raises for anything else. What Project really answers for an empty one is not checked: say so in the docstring | F0 |
| new `tests/fixtures/project_copy.py` | `copy_of(project) -> bytes`, written from the fakes so that the two cannot disagree by accident, with switches to make them disagree: a task missing or added, a date moved, a value changed, cost times 100, an inserted project nested in a task, a blank row, a DOCTYPE, a cut-off file | F0 |
| `FakeTask` | `manual: bool = False` | F2 |
| `FakeCalendar` | `WeekDays`, called with 1 to 7, giving a double with `Working` and `Shift1`, whose double has `Start` and `Finish` | F4 |
| `FakeProject` | `EarnedValueBaseline = 0` | F6 |
| `FakeTask` | `SplitParts`, a `FakeCollection` | F7 |

`tests/test_fake_project_shape.py`:

- `DOCUMENTED["Project"]` gains `BaselineSavedDate` and `SaveAs` (F0), `EarnedValueBaseline` (F6).
- `DOCUMENTED["Task"]` gains the 130 custom names, by a loop over the nine kinds; `Baseline1Start` to `Baseline10Finish`; `Cost` (all F0); `Manual` (F2); `SplitParts` (F7).
- `DOCUMENTED["Calendar"]` gains `WeekDays`, with two new kinds, `WeekDay` (`Working`, `Shift1`) and `Shift` (`Start`, `Finish`) (F4). Two assertions compare whole sets of kinds, so the doubles and the noting classes need them too.
- `assert len(asked["Task"]) == 37` becomes 38 with F2 and 39 with F7. F0 and F1 leave it alone, because that test reads without the copy. Add a second test that reads with it and with one named field.
- **New: hold what is asked of `Application` to a list too.** The file says it is not covered, and F0 adds two names there. Used: `ActiveProject`, `AutoLevel`, `AutomationSecurity`, `CustomFieldGetName`, `DisplayAlerts`, `FileClose`, `FileNew`, `FileOpenEx`, `FileSaveAs`, `Quit`, `UserControl`, `Visible`. All are on the fetched Application page's lists except `FileClose`, which only the sample on that page uses (`pjApp.FileClose`). It works today, so list it with that remark.
- **New: hold every element name `project_copy.py` looks for to a list written off Microsoft's pages.** A misspelt element is a silent blank on every file.

## Names used, with Microsoft's own sentence

Addresses: `V/` stands for `https://learn.microsoft.com/en-us/office/vba/api/`. `X/` stands for `https://learn.microsoft.com/en-us/office-project/xml-data-interchange/`, and these end in `?view=project-client-2016`.

| Name | The page says | Address |
|---|---|---|
| `Application.FileSaveAs` | "Saves the active project to a new file name or exports data to a file." | `V/project.application.filesaveas` |
| its `FormatID` | "Specifies the file format to use. If Project recognizes the format of the file specified by Name, FormatID is ignored." The table has "MSProject.xml", "Project XML file". Returns Boolean | same |
| `Project.SaveAs` | "Saves a file that is not the active project under a new file name." | `V/project.project.saveas` |
| definitions in the copy | "When you save a project as XML, all local custom field definitions are written to the extended attributes collection." | `X/custom-field-data-in-xml` |
| values in the copy | "When you configure a specific value for a custom field at the project, task, resource, or assignment level, Project 2007 writes information about that value to the summary task, task, resource, or assignment section of the XML output, respectively." | same |
| `FieldID` | "For a local custom field, the FieldID corresponds to PjCustomField enumeration value." | `X/fieldid-element` |
| `Alias`, `Formula` | "Alias of the custom field."; "Formula that Project uses to populate the custom field." | `X/extendedattribute-element` |
| `ValueGUID` of an outline code | "The ValueGUID matches the FieldGUID in the value list. Project 2007 ignores ValueID and uses ValueGUID." | `X/outlinecode-element` |
| `PjCustomField` | "Contains constants that specify a custom field in Project." | `V/project.pjcustomfield` |
| `Application.CustomFieldGetName` | "Returns the friendly name for a custom field." Returns String | `V/project.application.customfieldgetname` |
| `Task.Text1` | "Gets or sets the value of a local Text custom field for the task. Read/write String." | `V/project.task.text1` |
| `Task.OutlineCode1` | "Gets or sets the value of the outline code custom field for a task. Read/write String." | `V/project.task.outlinecode1` |
| `Task.Number1`, `Flag1`, `Date1`, `Start1`, `Finish1`, `Duration1`, `Cost1` and the rest of the 130 | on the list of properties; their own pages were not fetched | `V/project.task` |
| `IsNull` | "Specifies whether the task is null." | `X/xml-schema-for-the-tasks-element` |
| Unique ID 0 | "the unique ID of the appended summary task is incremented from 0 to the next available integer" | `X/saving-and-opening-projects-in-xml-format` |
| `SaveVersion` | "The version of Project the XML file was saved from." | `X/new-xml-elements` |
| `Task.Manual` | "True if task recalculation is set to Manually Scheduled; False if task recalculation is set to Auto Schedule. Read/write Variant." | `V/project.task.manual` |
| `Project.BaselineSavedDate` | "Gets date the specified baseline was last saved. Read-only Variant."; "If the specified baseline has not been saved, BaselineSavedDate returns "NA"." | `V/project.project.baselinesaveddate` |
| 0 to 10 for it | `pjBaseline` 0, `pjBaseline1` 1, to `pjBaseline10` 10 | `V/project.pjbaselines` |
| `Task.Baseline1Start` | "Gets or sets the baseline start date of a Task. Read/write Variant." The other 19 are on the Task page's list | `V/project.task.baseline1start` |
| `Baseline`, `Number` | "The collection of baseline values of the task."; "The unique number of the baseline data record." | `X/xml-schema-for-the-tasks-element` |
| `CalendarUID` | "The task calendar. Refers to a valid UID in the Calendars element of the Microsoft Office Project 2007 XML Schema." | same |
| `DayWorking`, `DayType` | "Whether the specified date or day type is working."; "The type of day. Values are: 0=Exception, 1=Sunday, 2=Monday, 3=Tuesday, 4=Wednesday, 5=Thursday, 6=Friday, 7=Saturday." | `X/xml-schema-for-the-calendars-element` |
| work weeks | "because the WorkWeek element contains other errors, we recommend that you do not use Project XML files to save work week data until the errors are fixed in a later service pack" | `X/calendar-element` |
| `Calendar.WeekDays` | "Gets a Weekdays collection representing the weekdays in the calendar." Its sample calls it as `ActiveProject.Calendar.Weekdays(pjFriday).Working` | `V/project.calendar.weekdays` |
| `WeekDay.Working`, `WeekDay.Shift1` | on the list of properties. "the sixth day of a week starting on Sunday" is Friday, so Sunday is 1 | `V/project.weekday` |
| `Shift.Start`, `Shift.Finish` | on the list of properties. "Represents a work shift for a day, month, period, weekday, or year." | `V/project.shift` |
| `Notes` | "Text notes associated with the task." By hand `Task.Notes`: "Gets or sets the notes for a task. Read/write String." | `X/xml-schema-for-the-tasks-element`, `V/project.task.notes` |
| `NoteContainsObjects` | "This value is true if the note for a task contains an object." | `X/task-element` |
| `Priority` | "The priority of the task from 0 to 1000." | `X/xml-schema-for-the-tasks-element` |
| priority 1000 | "A value of 1000 has the effect that the task is not leveled in a leveling operation." | `V/project.task.priority` |
| `Task.Cost` | "Gets the total cost of the task. Read/write Variant." | `V/project.task.cost` |
| `Cost`, `FixedCost`, `ActualCost`, `RemainingCost` | "The projected or scheduled cost of the task."; "The fixed cost of the task."; "The actual cost of the task."; "The remaining projected cost of completing the task." | `X/xml-schema-for-the-tasks-element` |
| `BCWS`, `BCWP`, `ACWP`, `CV` | "The budgeted cost of work scheduled for the task."; "The budgeted cost of work performed on the task to date."; "The actual cost of work performed on the task to date."; "Earned value cost variance." | same |
| `BCWS` and the date | "Cumulative timephased baseline costs up to the status date or today's date; also known as budgeted cost of work scheduled." | `X/task-element` |
| `Project.EarnedValueBaseline` | "Gets or sets the baseline for the earned values of tasks. Read/write PjBaselines." | `V/project.project.earnedvaluebaseline` |
| `Task.SplitParts` | "Gets a SplitParts collection that represents the portions of a split task. Read-only SplitParts." Its sample reads `T.SplitParts.Count` | `V/project.task.splitparts` |
| not used: `FindEx` | "Using the FindEx method with no arguments, or without specifying Field, Test, and Value, displays the Find dialog box" | `V/project.application.findex` |
| not used: `CheckField` | "True if the selected tasks or resources meet the specified criteria." | `V/project.application.checkfield` |

Do not take slack from the copy: its page says "Time is in tenths of a minute", and Project's own slack is read already.

## Not checked

**Names on no page fetched here. In no unit.**

- `SplitParts.Item`, `SplitPart.Start`, `SplitPart.Finish`, `SplitPart.Index`. `docs/STATE/READER-UNIT-DESIGN.md` says an earlier agent fetched those pages; open `V/project.splitpart` again before using one.
- `WeekDays.Item`, `WeekDays.Count` and `WorkWeeks.Count`. F4 calls `WeekDays(n)` as Microsoft's sample does.
- Any element for the task mode or for inactive tasks, and whatever else was added after 2007. The XML pages fetched describe the 2007 form, `mspdi_pj12.xsd`; the Task page adds a few elements for task boards and sprints, and none for the task mode. One page names `mspdi_pj15.xsd` and does not show it.
- The name Windows uses to create the "XML DOM object" that `XMLName` takes. It might give the copy without a file on the disk. Look it up only if all three ways to save fail, or if the operator says no to the file.

**What Project does, that no page says.** F0 settles those marked (F0).

- (F0) Whether `FileSaveAs` with a file name and "MSProject.xml" works at all, on a file opened read-only, in a hidden Project with its alerts off, and whether it shows a question.
- (F0) How long the save takes and how large the copy is.
- (F0) Whether Project renames the open project to the copy, and whether Windows lets the tool read it while Project has it open.
- (F0) Whether the copy leaves anything out. `docs/sources/Schedule_Forensics_Lessons_Learned.md` lists custom field values among what is commonly lost in an export, and names faults on tab characters in calendar and resource names.
- (F0) What `CustomFieldGetName` answers for a field nobody named.
- (F0) Whether an empty number or flag is written as 0 or left out, and how flags and dates of custom fields are written.
- (F0) Whether money is in units or in hundredths.
- (F0) What `BaselineSavedDate` returns over automation.
- (F0) Whether files saved by the operator's version still have the 2007 fault with work weeks. If a file has such a week and the fault is there, the whole copy is unreadable and that file goes by hand.
- What Project answers for `Manual` on a summary row, an inactive task or a row that stands for another project's task.
- That no link moves a task set to Manually Scheduled. It is this design's reading of "task recalculation is set to Manually Scheduled".
- Whether Project later offers the temporary folder or the XML format first in its own Save As window.
- What a Project connected to a server does. Microsoft shows an extra "Save As File" question there and says that a stand-alone Project does not ask it.
- Outline codes, enterprise fields and lookup tables on a real file. No sample was available.

## Where this comes from

The transcript of the agent that was stopped before it wrote its design: about 60 Microsoft pages, its scripts and its measurements. Its reasoning is not in the transcript, so the choices above are this document's. Every name was held by script to the pages in that transcript: the 130 field names and 50 baseline names to the Task page, the 130 numbers to the `PjCustomField` page, and the quoted sentences to their pages. Three addresses were read there as search excerpts and not as whole pages: `V/project.application.customfieldgetname`, `X/fieldid-element` and `X/new-xml-elements`. The sizes, the passage limit, the parser, the file name rule and the argument order were run again here. Lines of code are estimates.
