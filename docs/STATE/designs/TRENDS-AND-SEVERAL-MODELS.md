# Units D and E, corrected: trends across versions, and several models with a ring leader

Written 2026-12-23 against commit `0108a3f`. Nothing here is built. It replaces `unit_D.md` and `unit_E.md`.

**What you are building into.** A chat page (Flask and plain JavaScript: `app/routes/chat.py`, `app/web/static/js/chat.js`) that one forensic schedule analyst, "the operator", runs on their own Windows workstation. They load Microsoft Project files (`.mpp`) and ask questions, and a model answers through their organization's gateway. Only that machine has Microsoft Project and the gateway. What the tool is for is the operator's ruling of 2026-12-22, word for word in `.claude/CLAUDE.md` section 2. It wins over everything here.

**Words.** A *version* is one `.mpp` of a schedule, say the June update. A *pair* is a version and the one before it. *UID* is Microsoft Project's Unique ID, which stays with a task. The *row number* is Project's ID column, which does not. *At least N tokens* means: cut into N pieces by the split rule OpenAI published for its tokenizers, which never join two pieces. The rule was written from memory. Other models may count more: not checked.

**How sure a statement is.** *Measured*: run here, on made-up schedules of 2,000 tasks and 125 summary rows. *Read*: read in the code. *Not checked*: nothing settles it. Nothing here has met a real file, Microsoft Project, the gateway or a model.

**Names.** Every file name, task, date and UID below is made up. The repository is public: keep it so. Functions are named and line numbers are not given, because the lines are moving. `C1` to `C5` and `F1`, `F2` are units of `final_C.md` and `final_F.md` beside this file. C1 was being built while this was written. Where C or F names something otherwise, their name wins.

## 1. What was wrong, and is corrected

### Trends (D)

1. **The list opened with the wrong rows.** It was sorted by the largest finish move. In 33 made-up months in which the project finish slipped, the task at the top of such a list was on the chain to the finish in 5, and undoing its move brought the finish back in 1 (measured). A model asked what drove the slip reads the top. The list now opens with the tasks **where the movement starts**: 9 to 32 of the 337 to 1,558 that finish later, the least slack first. In 28 of the 33 months one of them was on the chain to the finish, and each time it was critical in one of the two versions.
2. **What a person changed was buried.** The table meant for it, "more than dates, progress and slack", held 104 to 127 rows on five pairs, and about 25 were changes to the plan (measured). The rest were summary rows and work in progress that had grown longer. Plan changes now have a table to themselves.
3. **A finished task would have read as leaving the critical path.** Project drops the critical flag when a task is complete (`app/engine/cpm.py` says so, and so does Microsoft's support page as a web search summed it up for the earlier attacker). The list now says "was, now finished".
4. **Its counts took in summary rows**: 1,011 rows with another finish where 919 tasks had one (measured on one pair). Every other count in the text leaves them out.
5. **Stop and Resume were noise.** On a finished task both repeat its finish, and on one in progress they give the status date and the next working time. No longer compared.
6. **Sizes were judged at 2.4 characters a token. In the task list it is at most 1.9.** One version is at least 327,000 tokens, so three versions whole do not fit 1,000,000 with a reply; the design had three fitting. Its short form for twelve versions is at least 790,000 to 1,750,000 tokens before the reply: an ordinary year just fits, a year of re-planning does not.
7. **Nothing was said for a model that cannot take two versions.** The design fell back on the tool's own refusal above 4,000,000 characters, which is at least 2,000,000 tokens. Parts are now left out one at a time, in a fixed order, and named on the screen.
8. **"Points to check" of the older versions was dropped** to save 18,000 characters a version. It is the one section that answers questions about them. Kept.
9. **A file without a status date** was to be placed by its latest actual date, beside a text that tells the model not to infer a status date from the task dates. Now by how many tasks have actual dates.
10. **D2 is the first half of C3**, and D4 is now part of D3. D1 does not ship alone: nothing calls it before D3.

### Several models (E)

1. **"They agree" was only a model's word.** The design's check in code let these stand as "All agree": "holds the finish" with "does not hold the finish"; "later than in June" with "earlier than in June"; "slipped 21 days" with "slipped 21 days because the motor came late". It called "2027-03-12" and "12 March 2027" a disagreement (measured). The page now says what code established and what the ring leader only sorted.
2. **A wrong number stood under "All three agree"**, with a note. It now stands at the top, under "The file says otherwise", and nowhere else.
3. **The sample's showpiece could not go wrong.** The count of unfinished critical tasks, with every UID, is already in the text each model gets, under "Points to check". The earlier attacker showed it by rendering a small file. The new sample uses a count that is not there.
4. **E3 wrote a second language and a second checker** beside those of C. E now uses C's.
5. **From the second question on, the models would have read each other's answers.** The compiled page was stored as the assistant's turn, and every turn goes out with the next question (read: `Conversation.build_wire_messages`). Agreement between models that have read each other says less. Each model now gets only its own earlier answers.
6. **Most models could not have taken part.** At 327,000 tokens a single version is too long for windows of 272,000 and 200,000, which the designer found published for two of the three model groups they looked up. T1 below brings it to 238,000. A 200,000 window still cannot take it whole.
7. **A refused reply limit** was to be answered by sending no limit, and what a gateway then uses is not known. The limit sent today, 131,072, is also above every published one the designer found (128,000, 64,000 and 32,768).
8. **"Test connection" and then "Save" changes the stored model** to the first in the list, and the page says "Saved." (reproduced in Chromium). It would spoil any comparison of models. The fix is in E1.
9. **Cut, because the ruling does not ask for it:** a question number and a new kind of entry in the egress log, changes to the three export writers, and times, sizes and request counts on the page.

## 2. The units, in build order

| Unit | What it does | After | Lines (estimate) | Operator's workstation |
|---|---|---|---|---|
| **T1** | The same task list in a quarter to a third fewer tokens | nothing | 30 | no |
| **E1** | A gateway client fit for more than one model | C1 | 90 | no |
| **D1 with D3** | What changed between versions, sent to the model and shown | T1, E1, C1, C2, the first half of C3; decision 1 for one part | 330 and 150 | no, first look in the sitting |
| **The sitting** | Two real versions and two or three models, together with C's | D3, and C5 when C is built first | none | **yes, once** |
| **E2** | One question to up to four models | the sitting | 330 | no |
| **E3** | What the file contradicts, over all the answers | E2; C3 to C5 | 80 | no |
| **E4** | The ring leader sorts the conclusions; the one page | E3; decision 2 | 260 | no |
| **D5** | Milestones by version, for three versions or more | D3 | 45 | no |

T1 and E1 need nothing of C3, and the pure module of D1 needs only two `Schedule` objects. These three and the pure module of E4 can be written at the same time. Build D5 when three versions have been loaded for real, or when a session has room.

Each unit updates `docs/STATE/HANDOFF.md` and `docs/STATE/NEXT-SESSION-PROMPT.md` in its own commit, and `README.md` where it says what the chat can do.

**Why the sitting comes before E2.** E2 to E4 are about 670 lines that are worth building only if at least two models take the file. No model has yet been sent a schedule. The operator already owes one real question (`docs/STATE/NEXT-SESSION-PROMPT.md` section 2, item 3), and the same sitting shows them the list of changes.

**T1.** Files: `app/documents/schedule_text.py`, `tests/test_schedule_text.py`. Proven here: the table read back by its own headings gives every value of a random schedule; every passage a workspace cuts still carries its heading.

**E1.** Files: `app/ai/gateway_client.py`, `app/ai/egress_log.py`, `app/routes/chat.py`, `app/web/static/js/chat.js`. Proven here: made-up refusals and broken streams fed to the client; a browser test of the settings panel.

**D1 with D3**, one pull request. Files: `app/documents/schedule_versions.py` (new), `app/documents/schedule_text.py`, `app/chat/fit.py` (new), `app/chat/conversation.py`, `app/routes/chat.py`, `app/web/static/js/chat.js`, `app/web/static/css/chat.css`. Proven here: random pairs in which every value of the earlier version is rebuilt from the later one and the lists; two made-up schedules through the real routes; a stub model that refuses for length.

**E2.** Files: `app/chat/question.py` (new), `app/chat/conversation.py`, `app/routes/chat.py`, `app/routes/ai_settings.py`, `app/web/templates/chat.html`, `app/web/static/js/chat.js`, `app/web/static/css/chat.css`. Proven here: stub models behind the real routes; three overlapping streams in a browser.

**E3.** Files: `app/chat/compiled_page.py` (new), `app/routes/chat.py`, `app/web/static/js/chat.js`, `app/web/static/css/chat.css`. Proven here: made-up answers about a made-up schedule, right and wrong; three models with the same wrong count are all shown wrong.

**E4.** Files: `app/chat/ring_leader.py` (new), `app/chat/compiled_page.py`, `app/routes/chat.py`, `app/web/static/js/chat.js`, `app/web/static/css/chat.css`. Proven here: canned replies, good and bad; every conclusion is on the page exactly once; the page of section 4.3 drawn in a browser.

**D5.** File: `app/documents/schedule_versions.py`. Proven here: twelve made-up versions, each value equal to its own file's.

## 3. Decisions left to the operator

1. **Before the last part of D3: when the versions you load are too long for a model, may the tool leave out parts, the task list of the oldest version first, and name on the screen what it left out?**
   Your ruling of 2026-09-22 is that files go whole. Files still go whole whenever they fit. When they do not, everything that differs between the versions still goes, in the list of changes. Recommended: yes. If no, such a question is refused with the reason, and you remove a file or choose another model.
   For two versions of 2,125 rows: whole, at least 548,000 tokens; without the older task list, 322,000; without either task list, 94,000.
2. **Before E4: is the page in section 4.3 what you want to read, with the tool measuring every model against the file and the ring leader only sorting what the file cannot settle?**
   Recommended: yes. The other reading of your ruling is that the ring leader grades the other models against its own answer. Then a mistake the ring leader makes becomes the yardstick.

Not decisions: which models to ask is a tick box, and how many versions there are shows itself when they are loaded.

## 4. What the operator would see (made-up data)

### 4.1 Two monthly updates loaded, 2,000 tasks (D3)

Under the list of attached files. The figures are from one made-up pair run through a prototype; the task's name is shortened.

```text
COMPARED BY THIS TOOL, task by task on Unique ID. No model took part.
Harbour_June.mpp (status date 2025-11-21) with Harbour_July.mpp (status date 2025-12-19)
   Project finish 2027-12-14 -> 2027-12-29, 15 calendar days later.
   835 tasks finish later and 122 earlier, of 1,995 in both versions.
   The movement starts at 32 of them. 1 of the 32 is or was critical:
      UID 1029 Install pipe riser, finished 2025-12-08. June had 2025-11-25.
   30 rows have a plan change. 5 tasks are gone and 8 are new.
   Look first: 2 tasks have another actual start or finish than June had: UID 761, UID 762.
   [Show the changes]
```

When a question had to be shortened for a model, under the question:

```text
gpt-large refused this as too long (at least 548,000 tokens). Sent again without the task list
of Harbour_June.mpp. Every value of it that differs is in the list of changes.
```

### 4.2 What "Show the changes" opens, and what the model is given (D1)

One text for both. This is the whole of it for a made-up pair of eight rows, as the prototype printed it. "LOOK AT THESE FIRST" and the paragraphs were written by hand. The paragraphs are wrapped here for reading; in the text each is one line.

```text
VERSIONS OF ONE SCHEDULE, oldest first by status date
This tool compared each version with the one before it, row by row on Unique ID (UID). No model
took part. It takes the files for versions of one schedule because at least half of their rows
have the same name on the same UID.
Answer a question about what changed from these lists, and not by comparing the task lists.
"was" is the earlier version and "now" the later one. Moved is in calendar days, + for later.
Durations and slack are in working days of 8 hours. Critical: "yes" is in both versions, "now"
only in the later one, "no longer" only in the earlier one, "was, now finished" is critical in the
earlier one and complete in the later one, and blank is in neither.
Not compared: the row number (ID) and the WBS code, which change when a row is added above; Stop
and Resume; the resource list; of a summary row all but its name, logic, constraint, deadline,
start, finish, complete and total slack; and what this tool does not read, among it calendars and
holidays, whether a task is scheduled by hand, split parts, and assignment units and work. A date
can have moved for one of these, and nothing here would show it.
A row or a compared value that no list names is the same in both versions.

COUNTS IN EACH VERSION
Columns: What was counted|Substation_Jan.mpp|Substation_Feb.mpp
Status date|2026-01-30 17:00|2026-02-27 17:00
Project finish|2026-05-01 17:00|2026-05-22 17:00
Tasks, summary and inactive rows left out|7|7
Complete|1|2
Started and not complete|1|1
Incomplete tasks Microsoft Project flags critical|4|5
Incomplete tasks with negative total slack|0|0
Tasks with no predecessor link of their own|2|2
Tasks with no successor link of their own|2|1
Tasks with no baseline start or finish|0|1

CHANGES FROM Substation_Jan.mpp (status date 2026-01-30) TO Substation_Feb.mpp (status date 2026-02-27)
Project finish 2026-05-01 -> 2026-05-22 (+21).
Tasks in both versions, summary and inactive rows left out: 6. Finish later: 5. Finish earlier: 0. Same day: 1.

LOOK AT THESE FIRST. Conditions this tool counted. They are not findings of error.
- Actual dates the earlier version had and the later one has changed or lost: 1. UID 12
- Percent complete lower than before: none.
- Baseline dates or duration changed: none.
- The same UID under another name, a task renamed or its number given to another task: none.
- Gone, with a new row of the same name: none.
- Tasks with a link this tool did not follow, so that link is not compared: none.

WHERE THE MOVEMENT STARTS lists each task whose finish moved although nothing it depends on moved
the same way. Every other task that moved has a predecessor that moved the same way. It says where
a movement begins in the file. It does not say why, and a task that was pushed and then lost more
time of its own is not in it. Least slack first, here and in the tables below.

WHERE THE MOVEMENT STARTS, Substation_Jan.mpp TO Substation_Feb.mpp
Columns: UID|Name|Finish was (17:00 unless shown)|Finish now (17:00 unless shown)|Moved|Critical|Total slack was|Total slack now|What else differs
14|Deliver switchgear|2026-03-13|2026-04-03|+21|yes|0|0|started
13|Pour footings|2026-02-06|2026-02-13|+7||25|0|finished

PLAN CHANGES, Substation_Jan.mpp TO Substation_Feb.mpp
Columns: UID|Name|Kind|What differs|Critical|Moved
16|Install switchgear|task|Duration 25 -> 20; Remaining 25 -> 20; Predecessors gained 18FS|yes|+21

ROWS IN ONE VERSION ONLY, Substation_Jan.mpp TO Substation_Feb.mpp: empty for every row, so not shown: Flags, Actual start, Actual finish, Constraint, Deadline.

ROWS IN ONE VERSION ONLY, Substation_Jan.mpp TO Substation_Feb.mpp
Columns: UID|Only in|ID|WBS|Outline level|Name|Kind|Duration|Start (08:00 unless shown)|Finish (17:00 unless shown)|Complete|Remaining|Total slack|Free slack|Critical|Baseline start (08:00 unless shown)|Baseline finish (17:00 unless shown)|Baseline duration|Predecessors|Resources
15|Substation_Jan.mpp|5|1.4|2|Paint fence|task|5|2026-02-09|2026-02-13|0|5|55|55|no|2026-02-09|2026-02-13|5|13FS|Civil crew
18|Substation_Feb.mpp|5|1.4|2|Factory test|task|5|2026-04-06|2026-04-10|0|5|0|0|yes||||14FS|Electrical crew

PROGRESS, Substation_Jan.mpp TO Substation_Feb.mpp
Columns: UID|Name|Complete was|Complete now|Remaining was|Remaining now|Duration was|Duration now|Actual start was (08:00 unless shown)|Actual start now (08:00 unless shown)|Actual finish was (17:00 unless shown)|Actual finish now (17:00 unless shown)
14|Deliver switchgear|0|17|30|25|30|30||2026-02-23||
13|Pour footings|50|100|5|0|10|15|2026-01-26|2026-01-26||2026-02-13
12|Excavate|100|100|0|0|15|13|2026-01-05|2026-01-07|2026-01-23|2026-01-23

SUMMARY ROWS, Substation_Jan.mpp TO Substation_Feb.mpp
Columns: UID|Name|Start was (08:00 unless shown)|Start now (08:00 unless shown)|Finish was (17:00 unless shown)|Finish now (17:00 unless shown)|Moved|Complete was|Complete now|Total slack was|Total slack now
10|Substation|2026-01-05|2026-01-05|2026-05-01|2026-05-22|+21|22|39|0|0

DATES AND SLACK, Substation_Jan.mpp TO Substation_Feb.mpp
Columns: UID|Name|Start was (08:00 unless shown)|Start now (08:00 unless shown)|Finish was (17:00 unless shown)|Finish now (17:00 unless shown)|Moved|Total slack was|Total slack now|Free slack was|Free slack now|Critical
14|Deliver switchgear|2026-02-02|2026-02-23|2026-03-13|2026-04-03|+21|0|0|0|0|yes
16|Install switchgear|2026-03-16|2026-04-13|2026-04-17|2026-05-08|+21|0|0|0|0|yes
17|Energise|2026-05-01 17:00|2026-05-22 17:00|2026-05-01|2026-05-22|+21|0|0|0|0|yes
19|Test relays|2026-04-20|2026-05-11|2026-05-01|2026-05-22|+21|0|0|0|0|yes
13|Pour footings|2026-01-26|2026-01-26|2026-02-06|2026-02-13|+7|25|0|0|0|
12|Excavate|2026-01-05|2026-01-07|2026-01-23|2026-01-23||0|0|0|0|
```

### 4.3 One question to three models (E2 to E4)

```text
YOU
  What holds the project finish, and how many tasks that have not started have 5 days of slack or less?
     Sent to 3 models with Crane-Refit-July.mpp in full.   [Show exactly what was sent]

THE FILE SAYS OTHERWISE                    looked up by this tool, no model took part
  Tasks with Complete = 0 and Total slack <= 5:  the file has 23.   [show the 23]
      All three said 21, in their conclusions too.
  UID 4502, row 1733, Hand over crane, Constraint:  the file has Start No Earlier Than 2027-01-04.
      gpt-large said Must Finish On 2027-03-12.
  The other 30 dates, figures and counts it could look up in the three answers are the file's.

ALL THREE CONCLUDE                         sorted by model-a   . Three readings that agree are not a check.
  The load test (UID 4417) holds the finish of 2027-03-12.
      gpt-large and gemini-pro name the same UID and the same date.   [their words]
      The file: UID 4417, row 1702, Load test, finish 2027-03-12, total slack 0, critical.

THEY DO NOT AGREE                          sorted by model-a   . This tool cannot say who is right.
  model-a   :  The late hoist motor (UID 2210) is what moved the finish.
  gemini-pro:   The finish moved because the hoist motor, UID 2210, came late.
     against
  gpt-large:    A constraint on UID 4502 holds the finish, not the motor.     It has UID 4502 wrong, see above.
      The file: UID 2210, row 806, Deliver hoist motor, finish 2026-11-20, total slack 0, critical.
                UID 4502, row 1733, Hand over crane, finish 2027-03-12, total slack 0, critical.

SAID BY ONE ONLY   2   [show]

               against the file       conclusions opposed, or its own only
model-a       11 right, 1 wrong      2 of 4      [its answer]
gpt-large       9 right, 2 wrong      2 of 4      [its answer]
gemini-pro     10 right, 1 wrong      1 of 3      [its answer]

Ring leader: model-a     [change]      To see a row in Microsoft Project: F5, then its row number.
```

What the operator can take from it: the first block is looked up in the file and not judged by anyone. The other two are readings, each with the file's own rows under it to check in Project. The page never says that a conclusion is right.

## 5. Specification

### 5.1 T1. The task list in fewer tokens

In `app/documents/schedule_text.py`, function `_table`, which every table of a schedule goes through:

- One separator, `_SEPARATOR = "|"`, in place of `" | "`, also in `_split_long_row`. `_cell` already turns a `|` inside a value into `/`.
- A column in which **every** value that is not blank is a date with a time gets its commonest time of day said once, in its heading: `Finish (17:00 unless shown)`. A value with that time is printed as the date alone, any other in full. A column with one value of another kind is left alone.
- Titles, blocks of `MAX_BLOCK_CHARS`, the heading repeated in every block and the line about empty columns stay. One layout serves the chat and the workspaces.

Why: at 2,125 rows the present layout spends about 106,000 of its 309,000 tokens on separators, and dates cost ten tokens each with the time and six without. Measured on one file: 634,000 characters become 482,600, and at least 327,600 tokens become 238,000. `unit_C.md` measured a similar layout and made no unit of it. C's check is not touched: it works on `task_cells`, which keep their full dates, and takes a date without its time.

Tests. `_rows` in `tests/test_schedule_text.py` reads the table back; teach it to put the usual time back, so that the existing tests go on reading full values. New: a time that differs is printed; a blank stays blank; a column with one value that is no date is untouched; a random schedule read back gives every cell of `task_cells` (5.3); the passage tests still pass (longest passage measured: 4,605 of 6,000 characters).

Breakages to try: shorten a time that is not the usual one; shorten a column with a text in it; separator left as it was in `_split_long_row` only.

F1 changes the same function, to count the heading in the size of a block. Whichever comes second keeps both.

Not checked: whether a model reads the tighter form as well as the looser one. Look at it in the sitting.

### 5.2 E1. A client fit for more than one model

`app/ai/gateway_client.py`:

- `class GatewayError(RuntimeError)` with `status: int | None` and `oversized: bool`. Raise it where the client raises `RuntimeError` today. Callers that catch `RuntimeError` go on working.
- `DEFAULT_MAX_TOKENS` becomes 64,000. No recorded reason exists for 131,072 (searched `docs/STATE` and the history).
- **A second send, once, when a 400 or 422 is about the reply limit.** That is when its body has "max_tokens", "max_completion_tokens", "completion tokens", "output tokens" or "in the completion". If the body says the setting is "not supported" or "unsupported", send without it. Otherwise send with the largest number in the body between 1,000 and the limit just sent, and with 16,000 when there is none. Look at this before `_looks_oversized`. Both sends are recorded in the egress log. On eight refusals of made-up wording this chose rightly (measured).
- `_looks_oversized` also takes "context limit" and "context window".
- Keep `choices[0].finish_reason` on the client as `finish_reason`, beside `content_deltas`. Nothing reads it today.
- A frame `{"error": {...}}` inside a 200 stream raises `GatewayError` with up to 400 characters of the gateway's words. Today it is dropped, and the page only says that no answer came (measured).

`app/ai/egress_log.py`: write the sink inside the lock in `EgressLog.record`. Today it is written after the lock is released, and several answers can end in the same moment. Whether Windows can then lose a line is not checked; the lock settles it.

`app/routes/chat.py`, in the stream:

- Yield `": waiting\n\n"` first. The page gets no response at all until the first frame (measured: the headers came with the first word, 1.5 s later), and a silent model can take minutes. `drainFrames` in `chat.js` skips a frame without data.
- After the text, when `getattr(client, "finish_reason", None)` is "length": send an `error` frame, "The answer stops here: the model reached the limit on the length of its reply.", and add the same sentence in square brackets to the stored answer, so that a reload, a download and the next question all know. For any other reason than "stop" that is not empty: "The model ended early (reason)."

`app/web/static/js/chat.js`, `testConnection`: remember `el.model.value` before the list is emptied, and select it again when the new list has it.

Tests: each refusal wording; a refusal, then a 200, gives two sends and two log lines; a real "prompt is too long" gives one send and `oversized`; "length" is said, stored and downloaded; an error frame is shown; the first bytes arrive before the model speaks; fifty threads recording lose no line; in the browser, "Test connection" then "Save" keeps the stored model.

Breakages to try: test `_looks_oversized` first; send a third time; leave the sentence out of the stored text; take the largest number in the body whatever its size.

### 5.3 What D and E need from C

| Who | What C gives | What is still missing for D and E |
|---|---|---|
| D3, E3 | `ExtractedDocument.schedules`, pairs of the path inside an archive and the parsed `Schedule`. The path is `""` for a plain file. Set in `MppExtractor.extract`, carried by `ZipExtractor.extract` and by `ExtractedDocument.renamed` | If D3 comes before C3, D3 adds this and the next row, about 45 lines. **Every upload passes through `renamed()`, which copies field by field, so a new field is lost there without an error.** Use `dataclasses.replace` |
| D1, D3, E3 | `Conversation.schedules()`: `(name, schedule)` for every attached schedule. The name is what `how_to_answer` tells the model to put in square brackets | The same name twice cannot be told apart. Give a second one ` (2)` **here**, so that the model, C's check and the lists of changes all use one name |
| D1 | `_task_columns(view)` and `task_cells(schedule)` in `schedule_text.py`: by UID, then by short heading, the cells of the task list with full dates | A second argument, `hours: float \| None = None`, that stands in for the schedule's own hours a day (`view.hours`) |
| D3 | `Sent`, `keep_sent` and the frame `sent` (C2) | `Sent.notes: tuple[str, ...] = ()`, shown under its line, for what was refused and left out |
| E3 | `answer_check.check(answer, files, question)`: `figures` as `[uid or None, heading, said, verdict, [(file, cell)]]`; `rules` with `text`, `said` and `found`; `unknown`. E reads these and nothing from the sentences | Wrong task names stand only in sentences. Add `"names": [[uid, given] ...]` from `Reading.names` |
| E2, E4 | `Conversation._turns`, which puts C's findings ahead of the next question and `how_to_answer(labels)` after the last one | The model it is for: section 5.8 |

A schedule takes about 6 to 9 MB of memory (the designers' figures). A workspace stores only text, metadata and warnings, so nothing new reaches the disk.

C's form for an answer about several files, one line for each file with its name in square brackets, is enough for a change to be checked. D needs no form of its own.

### 5.4 D1. What changed: `app/documents/schedule_versions.py`

Pure: no I/O, no logging, inputs unchanged. Leave `app/engine` alone. `compare_schedules` is no base for this: it compares 9 of a task's 36 other fields, and raises when two tasks have two links between them (both measured). Use it in the tests, as the floor.

```python
@dataclass(frozen=True, slots=True)
class Version:
    name: str                 # the file as the analyst knows it
    schedule: Schedule

@dataclass(frozen=True, slots=True)
class Pair:
    earlier: int              # positions in the sequence that was given
    later: int
    changes: str              # everything but the last table
    dates: str                # DATES AND SLACK, or "" when none differs

@dataclass(frozen=True, slots=True)
class Comparison:
    intro: str                # how to read it, and the counts side by side
    pairs: tuple[Pair, ...]   # oldest first
    newest: frozenset[int]    # positions of the versions that have no newer one
    lines: tuple[str, ...]    # for the screen

def compare_versions(versions: Sequence[Version]) -> Comparison | None: ...   # None for fewer than two
```

**1. Names.** Every heading names the files. No version numbers: another file would shift them and make earlier answers wrong. The names are those of `Conversation.schedules()` and never `Schedule.name`, which is the scratch copy's.

**2. Order.** If every file has a status date, by its day. If one has none, all of them by how many tasks have an actual start or finish, fewest first. Ties keep the order the files were added in. The intro and the screen say which rule was used: "oldest first by status date", or "oldest first by the number of tasks with actual dates, because Harbour_May.mpp states no status date". Every heading says FROM one file TO another, so a wrong order gives a true list read backwards, not a false one.

**3. One schedule or not.** Two files are versions of one schedule when at least half of the rows of the smaller one have the same name on the same UID in the other. Going through them in order, each file joins the first series whose last member it matches. A file that matches none is not compared, and a line says so with the figures: "Crane.mpp was not compared with Harbour_July.mpp: 3 of its 2,125 rows have the same name on the same Unique ID." If at least half of its names are in the other file under other UIDs, add: "Its Unique IDs look renumbered." Half is a judgement. Names decide only this. Rows are matched by UID alone.

**4. What is compared.** The text of the task list's cells, from `task_cells`. So what is compared is what is shown, and a column another unit adds is compared from that day.
- Give the earlier version the later one's hours a day. Otherwise a changed setting reads as a changed duration on every task. When the two differ, say it in the text: a duration here then differs from the one in the earlier file's own task list.
- Not compared: ID, WBS, Stop, Resume.
- Custom fields, once F1 is in: match columns by Microsoft's name (`Text1`), not by the heading, or a renamed field shows as a change on every row.

**5. Which table a difference goes into**, for a row in both versions:

| Table | Rows | What puts a row there |
|---|---|---|
| PLAN CHANGES | all, summary and inactive rows too | any compared column not named below. Also Duration and Remaining, when the row is no summary row and has begun in neither version |
| PROGRESS | no summary row, begun in either version | Complete, Remaining, Duration, Actual start, Actual finish |
| BASELINE DIFFERS | no summary row | Baseline start, finish or duration |
| SUMMARY ROWS | summary row in either version | Start, Finish, Complete, Total slack |
| DATES AND SLACK | no summary row | Start, Finish, Total slack, Free slack, Critical |

Begun means an actual start, or a percent complete above 0. A row can stand in several tables, a value that differs in one only. ROWS IN ONE VERSION ONLY gives whole rows, without Stop and Resume. A column nobody thought of lands in PLAN CHANGES and is not lost.

Every table but PLAN CHANGES has "was" and "now" for each column, **both always filled in, also when they are equal**. A blank then always means blank in the file. PLAN CHANGES says it in words: `Duration 25 -> 20`, `Constraint blank -> Start No Earlier Than 2026-02-23 08:00`, `Predecessors lost 13FS gained 18FS`, `Name "Test" -> "Test relays"`, joined with `; `. Links and resources are compared as sets. A name stands in double quotes, and a double quote inside it becomes a single one, so that a name holding `; Finish` cannot pass for a change.

**6. Where the movement starts.** Tasks are counted when they are in both versions, no summary row in either, and active in the later one.

```python
def _way(old, new):                       # 1 later, -1 earlier, 0 the same or not known
    return 0 if old is None or new is None else (new > old) - (new < old)

def _pushed(uid, way):                    # does something it depends on move the same way?
    for row in (uid, *above[uid]):        # above: the summary rows over it in the later version
        for link in links_into[row]:      # the later version's links, _View.links
            before = old.get(link.predecessor_unique_id)
            end = "finish" if link.relation_type in (RelationType.FS, RelationType.FF) else "start"
            if before is not None and _way(
                getattr(before, end), getattr(new[link.predecessor_unique_id], end)
            ) == way:
                return True
    return False

starts = [u for u in counted
          if (way := _way(_day(old[u].finish), _day(new[u].finish))) and not _pushed(u, way)]
```

The task is judged by the day, what it depends on to the minute. `above` comes from the outline level in the order of the rows: a link on a summary row holds the tasks under it.

"What else differs" gives, in this order and joined with `; `: the words of PLAN CHANGES; "another actual start or finish than before" when the earlier version had one that differs; then "finished", "started", or for a task in progress in both versions "in progress, Remaining 11 -> 2", also when the two are equal, because no progress moves a finish too; or, for a task not begun whose earlier start is on or before the later status date, "due to start by the later status date, and not started"; "has a leveling delay" when the later version's `tasks_delayed_by_leveling` has it. If nothing: "nothing else this tool reads". Never a cause.

In a made-up year this table had 25 to 87 rows a month, both directions together. In 2 of the 33 months with a slip neither such a task nor a changed one was on the chain to the finish. That is why the text claims a beginning and not a cause.

**7. Order of the rows, in every table.** Least slack first: the smaller total slack of the two versions, leaving out a version in which the task is complete; complete in both comes last. Then the larger move of the finish. Then the UID.

**8. The Critical column.** From Project's own flag: "yes", "now", "no longer", "was, now finished", or blank, as section 4.2 explains to the reader. Complete in the later version decides between the third and the fourth.

**9. LOOK AT THESE FIRST.** The six conditions of section 4.2, each through `_listing(label, uids, 0)`. The 0 keeps it from printing "all N tasks". "Gone, with a new row of the same name" only when the name is unique on both sides. The last one from `Schedule.tasks_with_unread_links` of either version.

**10. The counts.** Take the labelled conditions of `_points_to_check` out into `_checks(view)`, without changing its text, and print status date, project finish, tasks, complete, started, and the count of each condition, one column a version.

**11. `lines`.** As in section 4.1. For three or more versions: first "Project finish by version: 2027-11-30, 2027-12-14, 2027-12-29", then the block for the newest pair only. When nothing differs: "Nothing this tool compares differs between A and B."

When F2 is in, add "scheduled by hand" to the last column for such a task and take it out of the list of what is not compared.

Size of a pair (measured, five made-up pairs): 127,000 to 177,000 characters, at least 59,000 to 84,000 tokens. DATES AND SLACK is all but 26,000 to 30,000 characters of it. In a month that was re-baselined: 328,000 to 384,000 characters. Twelve versions take about 1.3 s.

Tests:
- **Nothing is lost.** Random pairs: change any column of any row, add and remove rows. Rebuild every compared cell of the earlier version from the later one and the lists. The prototype rebuilt 229,080 values from 300 such pairs, with names built to mislead, and none was wrong. (A double quote inside a name comes back as a single one.)
- Every finding of `compare_schedules` is in the lists, on pairs without double links.
- Each table rule; a value that becomes blank; two links between two tasks; a changed number of hours; a row that turns from task to summary row; a name with `|`, with `"` and with `; Finish 2026-01-01`.
- The start of a movement with each of the four link types, through a summary row, with a predecessor that moved by an hour, and next to an inactive one.
- Order: equal dates, one file without a status date, none with one. Unrelated and renumbered files. Fewer than two.
- The tables of section 4.2, letter for letter. They were held against a fresh run after this file was written.

Breakages to try: take every link as from the finish; forget the summary rows above; sort by the move; compare with each file's own hours; leave "now" blank when equal; call a finished task "no longer" critical; count summary rows.

### 5.5 D3. Send it, show it, and make it fit

C1 is rewriting `send_message`, `add_attachment` and the upload code of `chat.js`. Read them as they stand when you start.

**Send.**
- `Conversation.comparison() -> Comparison | None` makes one `Version` for each entry of `Conversation.schedules()`. Keep the last result with the attachment ids it came from.
- It is the last block of `render_attachment_context`, after every document and so nearest the question: `=== Comparison made by this tool ===`, then the intro under `--- Versions of one schedule ---`, then each pair under `--- Changes, A to B ---`.
- `SYSTEM_PROMPT` stays. It already tells a model to credit figures to whatever a section says produced them.

**Make it fit.** New `app/chat/fit.py`, pure but for one small memory:

```python
PIECE = re.compile(r"[^\r\n\w]?[^\W\d_]+|\d{1,3}|_+| ?[^\s\w]+[\r\n]*|\s*[\r\n]+|\s+(?!\S)|\s+")

def at_least_tokens(text: str) -> int:        # 0.07 s for 650,000 characters
    return sum(1 for _ in PIECE.finditer(text))

@dataclass(frozen=True, slots=True)
class Part:
    text: str
    turn: int = 0        # 0 is never left out; 1 goes first, then 2, and so on
    name: str = ""       # "the task list of Harbour_June.mpp"
    instead: str = ""    # the sentence that takes its place
```

`Conversation.context_parts()` gives the context in parts, and `render_attachment_context` joins them. The task list of a schedule is the section labelled `Tasks`, or `<path> › Tasks` for a file in an archive. What can be left out goes in this order, one part at a time:

1. the task list of each version that has a newer one, the oldest first;
2. the table DATES AND SLACK of each pair but the newest, the oldest first;
3. the newest task list.

Nothing else is ever left out: no file outside the comparison, no "Points to check", no other list of a pair. Without a comparison there is nothing to leave out and everything is as today: a single file that does not fit is refused, not cut. The sentences that take the place of a part:

1. `[The task list of A was left out so that the request fits. To find a value A has, look for the task in the lists of changes from A on: the first list that names it has A's value under "was". If none names it, A has the value in the newest task list. A's ID, WBS, Stop and Resume were not sent.]` When a table of dates from A on was left out as well, add: `[A's dates and slack cannot be told from what was sent.]`
2. `[The table DATES AND SLACK from A to B was left out so that the request fits. Say so when a question needs it.]`
3. `[The task list of B was left out so that the request fits. Answer from the lists of changes, the summaries and the points to check, and say what cannot be told without it.]`

`build_wire_messages(..., leave_out=0)` takes the number of parts to leave out.

How the number is chosen, for a client that has a gateway:
- The room at first is `GATEWAY_CONTEXT_TOKENS` less `DEFAULT_MAX_TOKENS`, 936,000. Send the largest form that is within it by `at_least_tokens` over the whole request.
- No list of model windows is needed, and none is known. **When a model refuses for length** (`GatewayError.oversized`) nothing is on the screen yet. Take the next form that is at most seven tenths of the refused one and send again, three times at most. Call `keep_sent` again with the new request and a note (section 4.1), and send C2's frame `sent` again: the page replaces the line under the question. Every send is a line in the egress log.
- Remember for each gateway and model, in memory, the smallest size refused and the largest taken. The next question starts from the larger of the largest taken and seven tenths of the smallest refused.
- When no form is left, end with the gateway's own words and: "This model cannot take these files. Remove a version, or choose another model in AI Settings."
- If decision 1 is no, only the whole form is ever sent.
- `_refuse_if_impossible` stays as the outer stop and is applied to the form that was chosen.

At least this many tokens, in thousands, for 2,125 rows a version (measured, one made-up year):

| Versions | Today, not compared | Everything whole | Only the newest task list | And only the newest table of dates | No task list | Sent, if each is refused in turn |
|---|---|---|---|---|---|---|
| 2 | 654 | 548 | 322 | 322 | 94 | 548, 322, 94 |
| 3 | 978 | 862 | 411 | 346 | 118 | 862, 411, 118 |
| 6 | 1,935 | 1,750 | 647 | 414 | 187 | 873, 579, 187 |
| 12 | 3,793 | 3,628 | 1,283 | 567 | 340 | 875, 567, 340 |

So a window of 1,000,000 takes two or three versions whole and twelve in part. One of 272,000 or 200,000 takes two or three versions without their task lists: every change, and nothing about a task that did not change beyond the points to check. Six fit 272,000 only, and twelve neither.

**Show.**
- `read_conversation` gains `"comparison"`: `{"lines": [...], "url": "/chat/conversations/<id>/changes"}`, or null. `chat.js` draws the lines below the attachment tray whenever it redraws the tray.
- `GET /chat/conversations/<conversation_id>/changes`: `text/plain; charset=utf-8`, `no-store`, `nosniff`, in a new tab. It is word for word the text the model is given. 404 without a comparison and for another session. C2's page shows the same text inside the whole request, where it is hard to find; this one opens before a question has been asked and costs nothing.
- `Sent.summary()` carries the notes and `drawSent` shows them, so they are there after a reload too.
- The download's `notes` get `Comparison.lines` and what was left out. The rule of `app/export/base.py` is that a document must not imply the model saw more than it saw.

Tests, through `create_app()` and a reader that returns made-up schedules (`MppExtractor(ScheduleReader("A Reader", ...))` in the registry):
- two files: the text of `/changes` is in the request word for word, after the documents; one file: 404 and no block; removing a file recomputes; two versions in one zip; another session gets 404;
- a stub model that refuses for length twice and then answers: three sends, the right parts left out each time, the notes said, stored and downloaded, and the next question starts at the size that was taken;
- a refusal for another reason is not sent again; a file outside the comparison is always whole; no comparison, nothing left out;
- in the browser: the lines, the link, the note under the question.

Breakages to try: leave out the newest list first; forget the sentence; start each question from the whole again; put the block before the documents.

### 5.6 The sitting

For the operator, once, when D3 is merged. `final_C.md` plans a sitting of its own after C5. Hold one for both: when C5 and D3 are both in, with C's three questions as step 2. It also pays the question they already owe.

1. Load the last two versions of one schedule. Are the two project finish dates under "Compared by this tool" the ones Project shows? Open "Show the changes" and look up the first two rows under WHERE THE MOVEMENT STARTS in both files: finish, critical, total slack.
2. Ask one short question with the model in use. For example: "Where does the movement of the project finish start? Name three tasks."
3. In AI Settings: Test connection, choose another model, Save. Ask the same question in the same chat. Do it once more with a third model. (The later models read the earlier answers. That does not matter here: this is about which of them take the files.)
4. Send back how many models the list has, any note or error that stood under the questions, and the egress log's lines for them. The log holds no content.

| What is seen | What it means |
|---|---|
| At least two models answer about a version | Build E2 |
| Fewer than two do | E2 waits. A way to send rows on request comes first (C6 in `unit_C.md`, which `final_C.md` leaves out until the size makes it necessary) |
| The third question fails where the first passed | "1 million per session" is an allowance and not a window. Then start every question from the smaller form. One question to three models would use most of it |
| A refusal for length that was not taken for one | Add its words to `_looks_oversized` |

### 5.7 D5. Three versions or more

In `Comparison.intro`, from three versions on: MILESTONES AND CRITICAL TASKS BY VERSION. Rows: milestones that the oldest version does not have as complete, and tasks critical in the newest, least slack first. Columns: UID, name, the finish in each version, moved in all, times it moved later. A second table with the same rows gives total slack by version. "Not in it" stands where a version lacks the row, because a blank means blank in the file. Tests: every value equals its own file's; the last two columns checked by hand on five rows; two versions add nothing.

### 5.8 E2. The same question to several models

**Choosing.** In AI Settings "Model" stays, and is the ring leader unless changed on the page. Below it, "Ask these as well": tick boxes filled by "Test connection", three at most, kept in the session as `also_ask` beside `gateway_model` and dropped when the gateway changes. Beside Send, a tick box "Ask 3 models" with the real number, there only when one is ticked, and off at every page load because such a question costs that many times as much.

**Data.** `app/chat/question.py`:

```python
@dataclass(frozen=True, slots=True)
class Answer:
    model: str
    text: str = ""
    problem: str = ""                 # why there is none, or why it stops early
    sent: Sent | None = None          # what this model was given, with D3's notes
    check: dict | None = None         # what C's check found in this answer

@dataclass
class Question:
    question_id: str                  # the message_id of the analyst's turn (C2)
    models: tuple[str, ...]           # the first is the ring leader
    classification: str               # as it was when the question was made
    answers: dict[str, Answer] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)
```

`Conversation.questions: dict[str, Question]`. `Answer` names `Sent`, and `Message` names `Answer`: import both under `TYPE_CHECKING`, or the two modules import each other. `Message` gains `answers: tuple[Answer, ...] = ()` and `model: str = ""`; the second names the model of a single answer, and the download can then say who answered each turn instead of naming the model selected at that moment. The analyst's turn is appended when the question is made. The assistant's turn is appended with the first answer and replaced, under `lock`, with each further one. Its `content` is what is downloaded: each answer in full under its model's name, and from E4 on the page above them.

**Each model reads only itself.** `Message.to_wire(model)`: for a turn with `answers`, that model's own answer, or "(This question was put to several models. You gave no answer to it.)". `Conversation._turns(kept, model)` puts ahead of the next question what C's check found in that model's own answer, and not in another's. A turn with a single answer goes to every model as it is. `build_wire_messages(..., model="")`. The big text of the documents is built once and shared by all requests. C2's page takes `?model=` for a question that went to several.

**Routes.** Take `_client_for(conversation, model, classification)` and `_stream_reply(client, forms, keep)` out of `send_message`, and let the old route and the new ones use them.
1. `POST /chat/conversations/<conversation_id>/questions` with `content`: every check of `send_message`, then 400 without a gateway or with fewer than two models, then the gate for every model, which sends nothing. Only then is the turn kept. 201 with `question_id` and `models`. A refusal keeps nothing.
2. `POST .../questions/<question_id>/answers` with `model`: that model's request, streamed with the frames of `send_message`, fitted as in D3, and kept. The page calls it for all models at once. A second call is "Ask again" and replaces the answer.

**Traps.**
- Gate each send on `effective_classification(question.classification, _effective_classification(conversation))`. Otherwise a question made on a workspace marked ITAR could be asked again under CUI once the workspace is taken off.
- One HTTP stream for each model, not threads behind one stream. The server is threaded, and four slow answers at once took as long as one (measured).
- "Go on without it" ends the browser's stream. The server notices at the next frame. The gateway may go on writing, and counting.
- `sending` in `chat.js` stays true until every stream has ended. Keep the source pins of `tests/test_js_terminal_error_handling.py`: no `.catch(`, one `console.`.

**The page at this stage.** Under the question one line for each model: name, state ("waiting", "thinking, 12,000 characters", "answered", or its problem), "Ask again" or "Go on without it", and the answer in a closed `<details>`.

Tests: all models get the same request; on the second question each gets its own first answer and nobody else's; a refused gate or size keeps and sends nothing; ITAR stays ITAR; one fails, one is mute, one is cut short; two answers that end together are both kept; the choice of models survives Save and falls with the gateway. In the browser: three overlapping streams, one dropped, a reload in between.

### 5.9 E3. What the file contradicts, over all the answers

New `app/chat/compiled_page.py`, pure. `pool(checks: dict[str, dict]) -> dict`, where `checks` holds what C's `check()` returned for each model's answer. The route runs `check()` when an answer is kept.

- Judged: an entry of `figures` whose verdict is "agree" or "differ"; an entry of `rules` with a number (`said`) and one file in `found`; an entry of `unknown`; a wrong name.
- One item for each file, UID and heading. For rules, one for each set of UIDs found, so that two wordings of one condition are one item.
- An item says what it is about (UID, row number, name, heading, or the condition as the first model wrote it), what the file has, and which models said what. "[show the 23]" gives the tasks with their UID, row number and the file's values. Items most models got wrong come first.
- Below them: "The other 30 dates, figures and counts it could look up in the three answers are the file's.", and when there are some, "12 more could not be looked up."
- For each model: how many right, how many wrong.
- Without an `.mpp`: "Nothing was looked up: no .mpp file is attached to this conversation."

This is the only part of the page that agreement cannot fool: three models that miscount the same rows agree, and the page says that all three are wrong.

Tests: every kind of item; two wordings of one rule; the same wrong value from one, two and three models; the right ones counted; two versions attached and a line that names its file.

### 5.10 E4. The ring leader sorts, and the one page

**What the models are asked.** After C's `how_to_answer` text, on the wire and not in the stored question:

```text
Close your answer with your conclusions, the most important first, five at most. Give each a line
of its own, in one sentence that can be read alone and names the tasks it is about by UID. Write
dates as 2026-06-30:
CONCLUSION: <the sentence>
```

**What the ring leader is asked.** `POST .../questions/<question_id>/sorting` with `leader`, called by the page when the streams have ended. A route of its own, so that a failed sorting or another ring leader costs a few thousand characters and not the files again. The ring leader gets the question and the sentences, numbered with one letter for each model. It gets no file, no whole answer, no model's name, and is not told which sentences are its own:

```text
You sort conclusions. Several assistants answered one question about the same documents, and each
closed with the numbered sentences below. You do not have the documents. Do not answer the
question, do not say who is right, and write no sentence of your own. Reply only with lines of
these two forms:
SAME | A1 B3 C2
DIFFERENT | A2 C4 / B1
SAME: they say the same thing. DIFFERENT: they are about the same point and cannot all be true; a
slash parts the sides. Use each number once. Leave out a sentence that no other assistant speaks to.
```

New `app/chat/ring_leader.py`, pure. This much was written and run while designing:

```python
import re

_CONCLUSION = re.compile(r"^\W*CONCLUSION\s*\d*\W*?[:|]\W*(\w.*)$", re.I)
_MONTHS = {m: i for i, m in enumerate(
    "january february march april may june july august september october november december".split(), 1)}
_MONTH = "|".join(_MONTHS)
_TURNS = frozenset(
    "not no never none nor neither without cannot except instead unless earlier later before after "
    "more fewer less least most increase increased decrease decreased gained lost longer shorter "
    "ahead behind above below over under".split())
_REASON = re.compile(
    r"\b(?:because|due to|caused by|owing to|as a result of|driven by|thanks to|since|so that)\b", re.I)


def conclusions(answer: str) -> list[str]:
    """The sentences a model closed with, five at most."""
    found = (_CONCLUSION.match(line) for line in answer.splitlines())
    return [m[1].strip(" *_`") for m in found if m][:5]


def ground(sentence: str) -> tuple[frozenset, frozenset, frozenset, frozenset]:
    """UIDs, dates, other figures, and the words that turn a claim round."""
    low = sentence.lower().replace("\u2019", "'")
    low = re.sub(rf"\b(\d{{1,2}}) ({_MONTH}),? (\d{{4}})\b",
                 lambda m: f"{m[3]}-{_MONTHS[m[2]]:02}-{int(m[1]):02}", low)
    low = re.sub(rf"\b({_MONTH}) (\d{{1,2}}),? (\d{{4}})\b",
                 lambda m: f"{m[3]}-{_MONTHS[m[1]]:02}-{int(m[2]):02}", low)
    uids: set[int] = set()

    def take(m: re.Match) -> str:
        uids.update(int(n) for n in re.findall(r"\d+", m[0]))
        return " "

    low = re.sub(r"\buids?:? ?\d+(?:(?:, ?and |, ?| and | & )(?:uid ?)?\d+(?![\d-]))*", take, low)
    dates = set(re.findall(r"\d{4}-\d\d-\d\d", low))
    low = re.sub(r"\d{4}-\d\d-\d\d(?: \d\d:\d\d)?", " ", low)
    figures = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", low)}
    turns = {w for w in re.findall(r"[a-z']+", low) if w in _TURNS or w.endswith("n't")}
    return frozenset(uids), frozenset(dates), frozenset(figures), frozenset(turns)


def same_ground(sentences: list[str]) -> bool:
    """Do all name the same UIDs, dates and figures, at least one of them, and no reason?"""
    if any(_REASON.search(s) for s in sentences):
        return False
    first, *others = (ground(s) for s in sentences)
    return any(first[:3]) and all(o == first for o in others)


def read_sorting(reply: str, numbers: list[str]) -> tuple[list[tuple[str, list[list[str]]]], list[str]]:
    """The groups, and the numbers in none. Every number comes out exactly once."""
    left, groups = set(numbers), []
    for line in reply.splitlines():
        m = re.match(r"\W*(SAME|DIFFERENT)\W*?[|:]\s*(.+)", line.strip(), re.I)
        if not m:
            continue
        kind, sides = m[1].upper(), []
        for side in m[2].split("/") if m[1].upper() == "DIFFERENT" else [m[2]]:
            kept = []
            for n in (x.upper() for x in re.findall(r"\b[A-Za-z]\d\b", side)):
                if n in left:
                    left.discard(n)
                    kept.append(n)
            if kept:
                sides.append(kept)
        models = {n[0] for side in sides for n in side}
        if len(models) > 1 and (kind == "SAME" or len(sides) > 1):
            groups.append((kind, sides))
        else:
            left.update(n for side in sides for n in side)
    return groups, [n for n in numbers if n in left]
```

**The page**, `build_page(question, checks, sorting)` in `app/chat/compiled_page.py`, from the first rule that fits:

1. **A conclusion the file contradicts** goes into the first block, under the item it rests on, and leaves its group. It is contradicted when it gives a number of tasks that its own model had wrong under a rule (use C's pattern: a number, at most four words, then tasks, activities or milestones), or a UID no attached file has. A bare number is not enough: "slipped 21 days" must not fall with "21 tasks". The sentence is shown there in full.
2. **A SAME group with a sentence from every model that gave conclusions** goes under "ALL THREE CONCLUDE" (or "BOTH CONCLUDE"). When `same_ground` holds, show one sentence, the ring leader's own if it has one, and say what code compared: "gpt-large and gemini-pro name the same UID and the same date. [their words]". **When it does not hold, show every model's sentence, open.** A sentence that gives a reason is never folded: two models can name one UID and give two causes, and no code here can tell. Never write that they say the same.
3. **A DIFFERENT group** goes under "THEY DO NOT AGREE", each side under its models, every sentence open.
4. **A SAME group without one of the models** goes under "SAID BY SOME", closed. **A number in no group** goes under "SAID BY ONE ONLY", closed.
5. Under each group, for at most three UIDs it names: the file's row of the newest version (UID, row number, name, finish, total slack, critical), from `File.cells`.
6. A sentence that names a UID its own model had wrong gets "It has UID 4502 wrong, see above."
7. At most five entries of a block are open, then "3 more".
8. The table: right and wrong from E3; conclusions opposed or in no group, of how many.

The headings carry who sorted: "sorted by model-a   . Three readings that agree are not a check." That sentence stays.

`as_text(page)` writes the same as plain lines, for the stored turn and so for the download. The three export writers stay as they are.

Tests: the replies clean, with unknown and repeated numbers, one model only, bullets and lower case, prose, empty; every conclusion on the page exactly once, whatever the reply; a denial, an opposite direction, another date, a cause only one gives and two causes for one UID are each shown open; a wrong count agreed by all stands in the first block and in no other, and "slipped 21 days" beside a wrong "21 tasks" stays where it was; another ring leader changes the sorting and nothing in the first block; section 4.3 drawn in a browser from its own data, and read back from a download.

Breakages to try: fold without `same_ground`; let a wrong conclusion stay in its group; drop the numbers in no group; print a word of the ring leader's reply.

### 5.11 When something goes wrong with several models

| What happens | What the page does |
|---|---|
| A model refuses the files as too long | Several versions: the next smaller form, as in D3, with the note. One version: "gemini-small refused Crane-Refit-July.mpp as too long (at least 238,000 tokens). Nothing is cut from a single file." The others go on |
| Another error, or an answer without text | Its line says why, with "Ask again" |
| 429, too many requests or tokens in a minute | The page asks it again once, when the others have ended |
| It is slow | Its line counts time and characters of thinking, with "Go on without it". No limit but the client's hour |
| No CONCLUSION lines | "gemini-pro closed without conclusions." Its figures are still looked up. The headings count only the models that were sorted |
| Fewer than two models with conclusions | No ring leader is asked. The first block and the answers stand |
| The ring leader fails, or replies in another form | "The ring leader did not sort them." Each model's conclusions stand under its name, with "Try again" and a choice of another |
| The page is reloaded in between | What was kept is drawn. A model without an answer has "Ask again" |

### 5.12 What it costs

For a version of 2,125 rows: one question to three models is at least 714,000 tokens, and a few thousand for the ring leader. With two versions whole it is at least 1,644,000. If "1 million per session" is an allowance, the first uses most of it and the second is not possible.

### 5.13 Left out on purpose

- Comparing files in a project workspace, and `.xml` or `.xer` files: neither has a parsed schedule.
- The driving path through the network, an Excel copy of the lists, charts.
- Any score or verdict on which model is right.
- A setting for each model's window: the gateway says it by refusing.
- Calling a change a manipulation. The lists show changed actual dates and baselines and call nothing a finding.

### 5.14 Not checked

- Which models the gateway has, their windows, how it words a refusal, whether it refuses 64,000 for a reply, and how many requests it takes at once.
- How well any model follows the lists, the closing lines or the sorting, and whether it reads the tighter layout as well.
- What Project gives as total slack for a finished task. The lists print the file's value and sort finished tasks last.
- What cutting and pasting a row, or copying tasks into a new file, does to a UID. Microsoft calls it "a constant reference" and the pages the designer read say nothing about reuse. Rule 3 and the list to look at first would show it.
- That F5 opens Go To in Project and takes the row number. A web search found it on Microsoft's page of shortcuts, and `Application.EditGoTo` takes the ID. Nobody has tried it on the workstation.
- The gain of the tighter layout for tokenizers other than OpenAI's.

## 6. What was run

All on made-up schedules, on stdin, in the container. A simulated project of 2,000 tasks in 125 groups, about 2,600 links, starts late and works slower than planned on some tasks. Its forecast is made again each month, and about 25 edits a month are put in: durations, links, constraints, names, five tasks taken out, eight to ten new.

- The design's list, rendered as described, on five pairs; its first row against the chain to the finish on 33 months with a slip out of 40; the start of the movement on the same months and on 30 more with all four link types.
- The corrected list on the same five pairs, on five re-baselined ones and on a year of twelve versions; 300 random pairs from which every value of the earlier version was rebuilt; the snippet of rule 6, taken out of this file, on ten small cases.
- Sizes and token pieces of the present layout, the tighter one and every form in the table of 5.5.
- The client's handling of eight refusals, a cut-off answer and an error inside a stream; the page's wait for a silent model; four answers at once; the settings panel in Chromium.
- The code of 5.10, taken out of this file, on the sentences and replies named in its tests.
- Carried over from the earlier attacker, whose run was stopped: the count in "Points to check" of a rendered file, that a finished task loses the critical flag, and what Microsoft says of F5 and `EditGoTo`.
