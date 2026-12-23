# Units C2 to C5: accurate answers in the chat

Designed 2026-12-23 against commit `0108a3f` on `claude/laughing-noether-dd4qua`, which holds Unit A. Not built. C1 was built after this was written (`HANDOFF.md §8.1as`, its last section) and moved `send()`, `open()` and `send_message()`: line numbers of `chat.js`, `chat.py` and `conversation.py` below are from before it. Paths are relative to the repository.

How sure each thing is:

- **run**: run here, in memory, on made-up schedules and on answers I wrote myself. The code blocks of section 5 were taken out of this file, put into the repository's own modules while those were being imported, and driven through the real routes and the real page in Chromium. The repository was not changed. Its test suite was not run.
- **read**: read in the code at that commit. What carries no mark is this.
- **not checked**: nothing here could settle it. No model has seen these writing rules, and no real file was used.

## In short

**Only C4 puts something more accurate on the screen than the model wrote**: the model writes a condition as a rule, the tool runs it over the file, and the number and the list then come from code. C2, C3 and C5 correct nothing. C2 shows whether the file went with the question. C3 puts the file's own values and row numbers under the answer. C5 marks a figure that was copied wrong. What is found goes to the model with the next question, so that it does not go on from its own wrong figure. Whether later answers get better by that is not checked.

All of it leans on the model writing as it is asked. Where it does not, the screen says how much was not checked. It never calls right what it did not hold against the file.

## 1. What was wrong, and is corrected

1. **C5 called true figures wrong and wrong ones right.** Built as its text says and run on 45 answers in which every figure was true, it flagged 25 of 118. In "was due to finish on 2026-07-14" it took the baseline date for the finish, and in "60% design review" the task's name for its progress. Of 9 false claims it called 6 right, because a figure with no column heading beside it passed when the task had it anywhere in its row: "10 days behind" is right for any task that lasts 10 days. Now a figure is judged only straight after a column heading, once the task's name is cut away. Same answers: none flagged, no false claim called right. The price: 54 figures are counted as not checked, and of the 9 false claims it marks the one that is written in the asked form, where the old one marked three. (run)
2. **C4's own numbers could be wrong.** `Kind = milestone` let inactive milestones in. `Constraint = Must Finish On` gave 0, because that cell holds a date as well, and `Constraint = As Soon As Possible` gave 0, because that cell is blank. `Predecessors is blank` named the wrong tasks: a link the reader could not follow leaves the cell blank, and a link from an inactive task fills it (run). Nothing said whether two dates are compared by the day or by the minute.
3. **C4 never looked at the number the answer gives**, and it called every Unique ID mentioned later in the answer a miss against the rule.
4. **C4 could not say the commonest question**, "slipped by more than 30 days", nor any "or". It can now, and covers 7 of the 10 conditions in "Points to check" where it covered 5.
5. **"Give no count" is gone.** It would have stopped the model from quoting the counts this tool itself puts under "Points to check".
6. **A model that ignored the rules left nothing on the screen.** Section 4 has what stands there now. Two slips are caught by name: the row number given as the Unique ID, and a resource's Unique ID taken for a task's. Dates and minus signs written with typographic hyphens were not seen, or were read without their sign (run).
7. **With two files attached, a figure passed when it was right in the other one**, and nothing said which file a rule runs over. Now the file's name stands at the head of the line. Without it, only what is wrong in every file is marked. Two versions saved under one file name could not be told apart by anybody; the second now gets a number.
8. **The finding stopped at the screen.** The wrong answer went back to the model as its own words, and out in the Word, Excel and PDF download with nothing said. Both now carry the finding.
9. **Smaller.** The name kept beside a schedule would have been the scratch file's 32 hexadecimal characters. "Sent with no file attached" would have stood under a question that drew on a project workspace. The file's text was kept once more for every question. The writing rules stood beside the question only for the first one. The table had no baseline finish.
10. **C6 is left out.** The ruling does not need it unless the whole file does not fit the model, which nobody knows before one real question has been asked.

## 2. Units, in build order

Nothing below needs a run on the operator's workstation to be accepted. Each unit updates `docs/STATE/HANDOFF.md` and `docs/STATE/NEXT-SESSION-PROMPT.md` in its own commit. C3 to C5 are one module, written and run here as one: three pull requests keep each small, one of about 900 lines saves two rounds of review.

### C2. What was sent (about 100 lines)

- **What it does.** One line under each question says which files and which project workspace went with it, and how many characters. A link opens the exact text the model was given, part by part, in a new tab.
- **Accuracy.** None. It shows a question that went without its file, and it is where the analyst looks when an answer seems to come from nowhere.
- **Files.** `app/chat/conversation.py`, `app/routes/chat.py`, `app/web/static/js/chat.js`, `app/web/static/css/chat.css`.
- **After** C1, which changes the same functions.
- **Proven here by** tests through the Flask client: the page holds every part of what a stub client was handed, word for word, also after the file is removed; a question refused for its size keeps nothing; another session gets 404; two questions about one file keep its text once. In Chromium: the line, the link, and the chat still there afterwards. (All run.)
- **Breakages to try.** Build the page from the attachments instead of the kept parts. Keep before the size check. Leave out the session check.
- **Workstation: no.**

### C3. Tasks by Unique ID (about 600 lines, 400 of them in the new module)

- **What it does.** Keeps the parsed schedule beside the text. Sends the writing rules after the question. Under each answer: a Unique ID no file has, a name that belongs to another task, a row number given as a Unique ID, names without a Unique ID, and a closed table of the named tasks with the file's own values and row numbers. The same lines go into the download, and the findings go ahead of the next question.
- **Accuracy.** It does not change the answer in front of the analyst. It lets them check it in Project, and it tells the model what was found before the next question.
- **Files.** `app/documents/base.py`, `app/documents/mpp.py`, `app/documents/zip_archive.py`, `app/documents/schedule_text.py`, `app/chat/answer_check.py` (new), `app/chat/conversation.py`, `app/routes/chat.py`, `app/web/static/js/chat.js`, `app/web/static/css/chat.css`, `README.md`.
- **After** C1 and C2, which change the same functions, and Unit A.
- **Proven here by** the cases in 5.6; a test that the rendered text is the same to the byte (run: 12 schedules, the same); a schedule that survives the renaming and a zip; a second file of the same name, numbered in the prompt too; an answer cut off by a closed page, which is stored and not checked; a check that raises, which costs one line and not the answer. (All run.)
- **Breakages to try.** Build `ExtractedDocument` field by field in `renamed()` again. Put the file's name into `schedules` in `MppExtractor`. Check an answer that did not come to its end. Write the writing rules into the stored question.
- **Workstation: no.**

### C4. Rules (about 200 lines)

- **What it does.** The model writes the condition behind a number or a list as a `RULE:` line. The tool runs it, compares the number the answer states, names the tasks a list leaves out, and lists every task that meets the rule.
- **Accuracy.** Yes, for the question the rule asks. The number and the list then come from the file. Whether the rule asks what the analyst asked, no code can see, and the screen says so.
- **Files.** `app/chat/answer_check.py`.
- **After** C3.
- **Proven here by** the cases in 5.6, and by two tests on random schedules. The rules that can say a condition in "Points to check" give the same tasks as the renderer (run: 30 schedules, 10,825 rows, 210 of 210 the same), and ten more rules give the same as a plain loop over the `Schedule` (run: 300 of 300).
- **Breakages to try.** Let either of Kind and Flags lift both exclusions. Compare two headings by the minute. Take a refused rule for one that gives 0. Ignore the number the answer states.
- **Workstation: no.**

### C5. Figures (about 120 lines, may go in one pull request with C4)

- **What it does.** Holds each figure that stands straight after a column heading, on a task's own line or in a table, against the file. Shows only those that differ, with the file's value.
- **Accuracy.** It changes no answer. It catches a value copied from the wrong row or column. A wrong figure in a sentence is not caught, only counted as not checked.
- **Files.** `app/chat/answer_check.py`.
- **After** C3.
- **Proven here by** the cases in 5.6, and by a test that writes three figures of random tasks in twelve styles and changes one (run: 10,000 tasks. Of the true lines none was flagged. Of the changed values none was called right, and 42 were not read. All 42 are tasks whose own name holds a Unique ID, such as "UID 77 tie-in", written before the task's own).
- **Breakages to try.** Judge before the name is cut away. Judge a figure that has no heading. Leave out the table of signs.
- **Workstation: no.**

### One sitting on the workstation, after C5

One, not one for each unit, and the same one as in `final_D_E.md` if D3 is in by then. It is the real question the operator already owes, and it settles three things nothing here can: whether the whole file fits the model, whether "1 million per session" is a window or a quota, and whether this model writes the way it is asked.

1. Attach the file, and ask these three in one chat. "How many unfinished tasks have negative total slack? Name the five worst." "Which milestones finish in the 60 days after the status date, and which are later than their baseline?" "What drives the project finish?"
2. Send back, for each, the one line of counts under the answer ("4 tasks named by Unique ID. 8 figures held against the file: ..."), and any error. That line holds counts only: no name, no date, no Unique ID.
3. If a line says LOOK, find that row in Project by its row number and say whether the file's value is the one Project shows.

A file of 2,125 made-up tasks is 628,000 characters and at least 321,000 tokens (an estimate, from the splitting rule of GPT-type tokenizers written from memory). Three questions therefore come to about a million. If the third is refused after two answers, it is most likely a quota.

If the model does not write as it is asked, change the words of `HOW_TO_ANSWER`, not the code.

## 3. Decisions left to the operator

One, and nothing waits for it. Build it as shown, and ask when they have seen it under an answer about their own file.

**Is this how you want an answer checked?**

1. Yes, as it is. Recommended.
2. Yes, but take the RULE line out of the answer and show it only in the block underneath.
3. Yes, but leave the findings out of the Word, Excel and PDF download.

It changes where things stand, not what is checked.

## 4. What the operator would see (made-up data)

Printed by the code in 5.5. First, a model that follows the writing rules and gets two things wrong:

```text
YOU
Which unfinished tasks have negative slack and finish after June 2026? Have they slipped from the
baseline?
   Sent with Rev B.mpp: 628,412 characters in all. Show exactly what was sent

ASSISTANT
RULE: Complete < 100 and Total slack < 0 and Finish > 2026-06-30; 4 tasks
UID 1412 Install pump skid - Unit 2: Finish 2026-07-08 17:00; Baseline finish 2026-06-17 17:00
UID 1415 Test valve manifold: Finish 2026-07-22 17:00; Baseline finish 2026-07-01 17:00
UID 977 Deliver control panel (Area B): Finish 2026-07-14 17:00; Baseline finish 2026-07-14 17:00
UID 2031 Issue closeout documentation: Finish 2026-08-28 17:00; Baseline finish 2026-08-07 17:00
Three of the four have slipped, each by 21 days. The control panel is on its baseline date.

   Held against Rev B.mpp by this tool. No model took part.
   LOOK  The rule gives 6 tasks. The answer says 4. It names 4 of them. Not named: UID 1533, UID 1610.
   LOOK  UID 977: the answer gives Finish 2026-07-14 17:00. The file has 2026-08-04 17:00. 2026-07-14
         17:00 is its Baseline finish.
   4 tasks named by Unique ID. 8 figures held against the file: 7 agree, 1 does not. 1 other figure not
   checked. 1 rule, 1 run.
   Not checked: the reasons given, and whether a rule asks what you asked.
   > The tasks the answer names, as the file has them
     Unique ID  ID (row)  Name                            Start             Finish            Baseline finish   Complete (%)  Total slack (days)
     1412       310       Install pump skid - Unit 2      2026-06-01 08:00  2026-07-08 17:00  2026-06-17 17:00  0             -20
     1415       313       Test valve manifold             2026-07-09 08:00  2026-07-22 17:00  2026-07-01 17:00  0             -20
     977        204       Deliver control panel (Area B)  2026-05-04 08:00  2026-08-04 17:00  2026-07-14 17:00  10            -5
     2031       498       Issue closeout documentation    2026-08-05 08:00  2026-08-28 17:00  2026-08-07 17:00  0             -3
   > The 6 tasks that meet the rule: milestones counted, summary and inactive rows left out
     Unique ID  ID (row)  Name                            Start             Finish            Baseline finish   Complete (%)  Total slack (days)
     1533       120       60% design review               2026-06-22 08:00  2026-07-03 17:00  2026-07-03 17:00  0             -1
     977        204       Deliver control panel (Area B)  2026-05-04 08:00  2026-08-04 17:00  2026-07-14 17:00  10            -5
     1412       310       Install pump skid - Unit 2      2026-06-01 08:00  2026-07-08 17:00  2026-06-17 17:00  0             -20
     1415       313       Test valve manifold             2026-07-09 08:00  2026-07-22 17:00  2026-07-01 17:00  0             -20
     1610       410       Cure slab 28 days - Pad 3       2026-06-10 08:00  2026-07-17 17:00  2026-07-10 17:00  25            -2
     2031       498       Issue closeout documentation    2026-08-05 08:00  2026-08-28 17:00  2026-08-07 17:00  0             -3
```

The two tables are closed until they are opened. The page and the download take the same sentences.

Then a model that ignores the rules, writes a table and gives no Unique ID:

```text
YOU
Which unfinished tasks have negative slack and finish after June 2026? Have they slipped from the
baseline?
   Sent with Rev B.mpp: 628,412 characters in all. Show exactly what was sent

ASSISTANT
There are 4 late tasks, among them:

| Task | Finish | Baseline | Float |
|---|---|---|---|
| Install pump skid - Unit 2 | 7/8/2026 | 6/17/2026 | -20 |
| Test valve manifold | 7/22/2026 | 7/1/2026 | -20 |

   Held against Rev B.mpp by this tool. No model took part.
   The answer gives a number of tasks (4) and no rule, so that number was not checked.
   2 task names without a Unique ID. More than one task has the name: Test valve manifold (UID 1415, UID
   2200).
   No task is named by its Unique ID. 4 other figures not checked.
   Not checked: the reasons given, and whether a rule asks what you asked.
   > The tasks the answer names, as the file has them
     Unique ID  ID (row)  Name                        Start             Finish            Baseline finish   Complete (%)  Total slack (days)
     1412       310       Install pump skid - Unit 2  2026-06-01 08:00  2026-07-08 17:00  2026-06-17 17:00  0             -20
```

### When the model does not do as it is asked

| The model | What the screen shows |
|---|---|
| writes its figures in sentences | the file's values for every task it names by Unique ID, and "N other figures not checked" |
| writes a table with a Unique ID column | the table is read by its headings, like the lines |
| writes a table without one | its task names are looked up, its figures are counted as not checked |
| names a task without its Unique ID | the task, if only one has that name; otherwise that several have it, and which |
| gives the row number (ID) as the Unique ID | LOOK, with the right Unique ID |
| gives a number of tasks and no rule | "that number was not checked" |
| writes a rule this tool cannot read | that it could not be run, and the words that stopped it. Never a number |
| with several files, names none | each file's number for a rule. A number or a figure is marked only when it is right in none of the files |
| does none of it | "No task is named by its Unique ID" |
| says nothing about tasks | nothing |

## 5. Specification

### 5.1 C2, what was sent

`app/chat/conversation.py`. `Message` gets `message_id: str = field(default_factory=lambda: uuid.uuid4().hex)`. `Conversation` gets `sent: dict[str, Sent] = field(default_factory=dict)` and `_texts: dict[str, str] = field(default_factory=dict, repr=False)`.

```python
# app/chat/conversation.py, before class Conversation
@dataclass(frozen=True, slots=True)
class Sent:
    """What went to the model with one question. Kept, never rebuilt: files get removed."""

    files: tuple[str, ...]
    workspace: str | None
    model: str
    parts: tuple[dict[str, str], ...]

    def summary(self) -> dict[str, object]:
        characters = sum(len(part["content"]) for part in self.parts)
        what = ", ".join(self.files) or "no file attached"
        if self.workspace:
            what += f", and the project workspace {self.workspace}"
        return {"line": f"Sent with {what}: {characters:,} characters in all."}

    def as_text(self) -> str:
        parts = [
            f"Sent to {self.model}. Below is every word this tool gave the model with this "
            f"question, in {len(self.parts)} parts. The request also carried the model's name "
            f"and settings. What a gateway adds of its own is not visible here."]
        for number, part in enumerate(self.parts, start=1):
            parts.append(
                f"===== PART {number} OF {len(self.parts)}: {part['role']}, "
                f"{len(part['content']):,} characters =====\n{part['content']}")
        return "\n\n".join(parts)
```

```python
# app/chat/conversation.py, a method of Conversation
    def keep_sent(
        self, question: Message, model: str, workspace: str | None, wire: Sequence[dict[str, str]]
    ) -> Sent:
        """Keep what went with ``question``, one copy of a text however often it went."""
        parts = tuple(
            {"role": part["role"],
             "content": self._texts.setdefault(part["content"], part["content"])}
            for part in wire)
        files = tuple(a.filename for a in self.attachments.values())
        sent = Sent(files=files, workspace=workspace, model=model, parts=parts)
        self.sent[question.message_id] = sent
        return sent
```

`app/routes/chat.py`, `send_message`:

- After the size check and before `def stream()`: `project = _project_summary(conversation)`, then `sent = conversation.keep_sent(question, _backend_label(client), project["name"] if project else None, wire)`. `question` is the `Message` that was appended; C1 already gives it that name.
- The first line inside `stream()`, before the `try`: `yield _sse("sent", {"conversation_id": conversation.conversation_id, "message_id": question.message_id, **sent.summary()})`.
- `read_conversation` gives each message its `message_id`, and `"sent"`: the summary or `None`.

```python
# app/routes/chat.py, a new route
@chat_bp.get("/chat/conversations/<conversation_id>/messages/<message_id>/sent")
def read_sent(conversation_id: str, message_id: str):
    """The exact text the model was given with one question.

    Shown in a tab and never as a download: a saved copy is a CUI file on
    disk. The text is untrusted, so the browser is told not to guess a type.
    """
    conversation = _conversation_or_404(conversation_id)
    sent = conversation.sent.get(message_id) if conversation is not None else None
    if sent is None:
        return _not_found()
    return Response(
        sent.as_text(),
        mimetype="text/plain",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
```

```javascript
// app/web/static/js/chat.js, after turn()
  /* Under a question: what went with it, and the exact text in a new tab. */
  function drawSent(body, conversationId, messageId, sent) {
    if (!sent) return;
    const line = document.createElement("div");
    line.className = "sent";
    line.textContent = `${sent.line} `;
    const link = document.createElement("a");
    link.href = `/chat/conversations/${conversationId}/messages/${messageId}/sent`;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "Show exactly what was sent";
    line.appendChild(link);
    body.parentElement.appendChild(line);
  }
```

`open()` keeps what `turn()` returns and calls `drawSent` with it. `send()` calls it on the frame `sent`, on the question's own turn. C1 does not keep it: write `const question = turn("user", run.text, "", run);`, which returns the element of its text.

### 5.2 C3, tasks by Unique ID

**Keep the schedule.**

- `app/documents/base.py`: `ExtractedDocument` gets `schedules: tuple[tuple[str, Schedule], ...] = ()`, importing `Schedule` under `TYPE_CHECKING`. The text beside each schedule is `""` for a file attached by itself, and the member's path for one out of a zip. Do not put the file's name there: `MppExtractor` only knows the scratch file's.
- `renamed()`, which every upload passes, builds the object field by field and would lose the new field in silence. Return `dataclasses.replace(self, source_name=..., sections=..., warnings=...)`. `app/documents/scratch.py` already uses `replace`.
- `app/documents/mpp.py`, `extract`: `schedules=(("", schedule),)`.
- `app/documents/zip_archive.py`, `extract`: collect `(name, schedule)` for every `(_, schedule)` in `member.schedules`, where the member's sections are collected.
- `app/projects/store.py` stays as it is. It builds its own record from the text, so nothing new reaches the disk.
- Say in `README.md`, under "Microsoft Project files", that an answer about an attached `.mpp` is held against the file, what is marked, and that sentences are not checked.
- Update two sentences that are no longer true: the second paragraph of the docstring of `app/documents/base.py`, and "only extracted text is kept" in `README.md`. A schedule of 2,125 tasks takes about 9 MB of memory until its conversation is dropped (run).

**The cells.** In `app/documents/schedule_text.py`, take the column list out of `_task_table` into `_task_columns(view)` and leave `return _table(f"TASKS ({view.identity})", _task_columns(view), view.tasks)`. Then add:

```python
# app/documents/schedule_text.py, after _task_table
def task_cells(schedule: Schedule) -> dict[int, dict[str, str]]:
    """Every task's cells as the task list shows them, by Unique ID and by heading.

    The heading stands without its bracket: "Total slack", not "Total slack (days)".
    """
    view = _View(schedule)
    columns: dict[str, Callable[[Task], str]] = {}
    for heading, read in _task_columns(view):
        short = heading.partition(" (")[0]
        columns[heading if short in columns else short] = read
    return {
        task.unique_id: {heading: _cell(read(task)) for heading, read in columns.items()}
        for task in view.tasks
    }


def project_dates(schedule: Schedule) -> dict[str, str]:
    """The project's own dates as the summary shows them."""
    return {
        "Status date": _date(schedule.status_date),
        "Project start": _date(schedule.project_start),
        "Project finish": _date(schedule.project_finish),
    }
```

So an answer is held against the very characters the model was given. For 2,125 tasks this and the check take 0.07 s (run).

**One name for one file.** Two versions of a schedule often have the same file name. Put this in place of `Conversation.attach`, and in `add_attachment` answer with what it returns. It needs `replace` from `dataclasses` and `PurePath`:

```python
# app/chat/conversation.py, in place of Conversation.attach
    def attach(self, attachment: Attachment) -> Attachment:
        """Add a file, and return it as it was added.

        A second file of one name gets a number, in the prompt as on the
        screen: the model, the analyst and the check tell files apart by it.
        """
        taken = {a.filename.lower() for a in self.attachments.values()}
        path, name, number = PurePath(attachment.filename), attachment.filename, 2
        while name.lower() in taken:
            name, number = f"{path.stem} ({number}){path.suffix}", number + 1
        if name != attachment.filename:
            attachment = replace(attachment, filename=name)
        self.attachments[attachment.attachment_id] = attachment
        self._touch()
        return attachment
```

**The wire.** `Message` gets `check: dict[str, object] | None = None`. In `build_wire_messages`, `wire.extend(message.to_wire() for message in kept)` becomes `wire.extend(self._turns(kept))`. The system prompt stays as it is: `tests/test_chat_copy.py` keeps it free of schedule words.

```python
# app/chat/conversation.py, two methods of Conversation
    def schedules(self) -> list[tuple[str, Schedule]]:
        """Every attached schedule, under the name the model knows it by."""
        return [
            (member or attachment.filename, schedule)
            for attachment in self.attachments.values()
            for member, schedule in attachment.document.schedules
        ]

    def _turns(self, kept: Sequence[Message]) -> list[dict[str, str]]:
        """The transcript on the wire. The stored turns stay as they were written.

        What the check found in an answer goes ahead of the next question, or
        the model takes its own wrong figure for settled. The writing rules
        stand after the last question: before the transcript they are far from
        it, and some endpoints move system text to the top.
        """
        turns, findings = [], ""
        for message in kept:
            turn = message.to_wire()
            if message.role is Role.USER and findings:
                turn["content"] = f"{findings}\n\n{turn['content']}"
            findings = for_next_question(message.check)
            turns.append(turn)
        labels = [label for label, _ in self.schedules()]
        if labels and kept and kept[-1].role is Role.USER:
            turns[-1]["content"] += f"\n\n{how_to_answer(labels)}"
        return turns
```

**The route.** In `send_message`:

- Before `def stream()`: `schedules = conversation.schedules()`. A file can be removed while the answer arrives.
- In `stream()`: `ended = False` and `result = None` beside `failed = False`, and `ended = True` as the last statement of the `try`, after the loop. A closed page also reaches `finally` with `failed` False.
- In `finally`, where the answer is stored: `result = _held_against(schedules, answer, question.content)` if `ended`, then `Message(role=Role.ASSISTANT, content=answer, check=result)`.
- Just before the frame `done`: `if result: yield _sse("check", _for_the_page(result))`.
- `read_conversation` gives each message `"check": _for_the_page(m.check)`.
- `_export_payload`: the content of a checked answer is `f"{message.content}\n\n{answer_check.as_text(message.check)}"`. The three writers do not change.

```python
# app/routes/chat.py, two helpers
def _held_against(
    schedules: Sequence[tuple[str, Schedule]], answer: str, question: str
) -> dict[str, object] | None:
    """Check an answer. A failure of the check is one line and never ends a stream."""
    try:
        files = [answer_check.File.of(label, schedule) for label, schedule in schedules]
        return answer_check.check(answer, files, question)
    except Exception as exc:  # noqa: BLE001 - the answer must reach the analyst whatever happens
        return {
            "title": f"This answer was not checked: the check itself failed ({type(exc).__name__}).",
            "look": [], "told": [], "counts": "", "closing": "", "tables": [],
        }


def _for_the_page(result: dict[str, object] | None) -> dict[str, object] | None:
    return {name: result[name] for name in answer_check.ON_THE_PAGE} if result else None
```

**The page.** `open()` calls `drawCheck` with what `turn()` returned. `send()` calls it on the frame `check`, on the answer's own turn. Keep the pins on the script: no `innerHTML`, no `.catch(`, one `console.` call.

```javascript
// app/web/static/js/chat.js, after drawSent()
  /* What the check found under an answer. The server writes every sentence,
   * and the download prints the same ones; this only sets them out. */
  function drawCheck(body, check) {
    if (!check) return;
    const box = document.createElement("div");
    box.className = "check";
    const line = (text, className) => {
      if (!text) return;
      const p = document.createElement("p");
      p.className = className;
      p.textContent = text;
      box.appendChild(p);
    };
    line(check.title, "check-title");
    for (const text of check.look) line(`LOOK  ${text}`, "look");
    for (const text of check.told) line(text, "told");
    line(check.counts, "counts");
    line(check.closing, "muted");
    for (const table of check.tables) box.appendChild(drawTable(table));
    body.parentElement.appendChild(box);
  }

  function drawTable({ title, columns, rows }) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = title;
    const table = document.createElement("table");
    for (const cells of [columns, ...rows]) {
      const row = table.insertRow();
      for (const text of cells) {
        const cell = document.createElement(cells === columns ? "th" : "td");
        cell.textContent = text;
        row.appendChild(cell);
      }
    }
    const scroll = document.createElement("div");
    scroll.className = "check-table";
    scroll.appendChild(table);
    details.append(summary, scroll);
    return details;
  }
```

```css
/* app/web/static/css/chat.css, after .turn.error .body */
.turn .sent { margin-top: 6px; font-size: 12px; color: var(--ink-faint); }
.turn .check {
  margin-top: 10px; padding: 10px 12px; font-size: 13px;
  background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius);
}
.turn .check p { margin: 0 0 4px; }
.turn .check .check-title { font-weight: 600; }
.turn .check .look {
  padding: 3px 8px; background: var(--warn-bg); border-left: 3px solid var(--warn-line);
}
.turn .check summary { cursor: pointer; }
.turn .check-table { overflow-x: auto; }
.turn .check table { border-collapse: collapse; white-space: nowrap; }
.turn .check th, .turn .check td {
  text-align: left; padding: 3px 12px 3px 0; border-bottom: 1px solid var(--line);
}
```

**What C3 takes from the module in 5.5**: everything except the functions under "rules" and what C4 and C5 list below. `HOW_TO_ANSWER` in C3 stops after the paragraph that begins "Name a task as UID", with the sentence about the file's name when there are several. A paragraph that asks for something this version cannot check comes with the unit that can.

**How a line is read.**

- `plain()` makes one spelling of both sides: dashes and minus signs of six kinds, two kinds of quotes, thin and non-breaking spaces, asterisks, underscores, backticks, and dates with a month's name. A date such as 7/8/2026 stays as it is, because it can be read two ways.
- Names are compared by their words and numbers alone (`key()`), so punctuation the model drops or adds does not count.
- `UID 1412`, `Unique ID 1412`, `UIDs 12, 15 and 18`, and a bare number followed by that task's own name all name a task. "Resource UID 5", or a number followed by that resource's name, does not.
- A task's own name is cut off the line before anything else is read from it.
- A line that starts with a Unique ID owns the lines beneath it that have none, also across a blank line when they are indented or have a bullet.
- A table is read by its heading row. Without one, each bar counts as a semicolon.
- With several files, `[Rev B.mpp]` at the head of a line, with or without the extension, says which one it speaks of.
- A Unique ID that no file has is not marked when the analyst's question names it: then the answer is likely to say the same.
- At most eight findings are marked. The rest go into a closed table. A table shows at most 200 rows, and the number in its title is always the whole.

### 5.3 C4, rules

The paragraph on rules in `HOW_TO_ANSWER`, `parse`, `run`, `meets`, and the part of `check()` that begins `ran = 0`.

| In a rule | Means |
|---|---|
| `RULE: test and test or test; 6 tasks` | "and" binds before "or". Brackets are refused. After the semicolon, the number the answer states |
| a heading | any column of the task list, without its bracket, in any case, and "Total float", "Free float", "% complete" |
| `= <> < <= > >=` | dates and numbers. For text only `=` and `<>` |
| `contains`, `does not contain`, `starts with` | text only. `WBS starts with 1.2` is 1.2 and 1.2.3, not 1.20 |
| `is blank`, `is not blank` | refused for Predecessors: use "Points to check" |
| a value | `2026`, `2026-06`, `2026-06-30` or `2026-06-30 17:00`, compared at that precision; a number with or without "days", "d" or "%" |
| another heading, Status date, Project start or Project finish | dates by the day, with calendar days added if wanted: `Finish > Baseline finish + 30 days`. A task with a blank on either side does not meet it |
| Constraint | by its name, with its date or without. Blank is As Soon As Possible |
| Predecessors | `contains 1412` finds the tasks that follow UID 1412, and not 14121 |
| Critical, Kind | only yes or no; only task, milestone or summary |

- Summary rows are left out unless the rule names Kind, and inactive rows unless it names Flags. Each heading lifts its own exclusion only.
- Anything else raises `NotFollowed` with the words that stopped it. Never let a rule that was not understood give a number.
- The list a rule is held to is what follows it: lines that start with a Unique ID, or table rows, up to the first sentence. A task mentioned further down is not "in the list".
- A number that differs is marked LOOK. A list that is short is marked only when the answer gives no number or a wrong one. An answer that says 41 and shows ten is right.
- With several files and none named, each file's number is shown. It is marked only when the number stated is none of them.
- An answer with a number of tasks and no rule gets the sentence that the number was not checked.

### 5.4 C5, figures

The paragraph in `HOW_TO_ANSWER` that begins "Give each task your answer rests on", `says`, `Reading._judge`, `Reading._pairs`, the two loops over `r.figures` in `check()`, and the count of stray dates.

- A line is cut at semicolons, commas, brackets, " - ", "and", "vs", "versus", "against" and "with". A piece is judged only when all of it is a heading and a value. "was due to finish on 2026-07-14" is not, "Finish 2026-07-14" is.
- A value followed by a bracket such as "(baseline)" or "(previous)" speaks of another time and is not judged.
- Rounding is accepted: 59 for 59.4. A clock time that is left out is not held against the answer.
- Predecessors are right when every link named is in the file's list. A constraint is right with its date or without. A resource, a WBS code or a flag given wrong is not noticed.
- On a line that names no file, with several attached: right in one and wrong in another is counted and not marked, wrong in all is marked.
- A date in a sentence that no task named beside it has, nor the project, nor the question, is mentioned without the mark: it may be worked out, assumed or wrong.

### 5.5 The module, as it ran here

`app/chat/answer_check.py`. It passes `ruff` with the repository's settings. The functions inside `Reading` still want their types, and the parts their comments in the house style.

```python
"""Hold an answer against the schedules that went with its question. Pure: no I/O, no logging."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, timedelta
from functools import lru_cache

from app.documents.schedule_text import project_dates, task_cells
from app.models import Schedule

DATES = ("Start", "Finish", "Baseline start", "Baseline finish", "Actual start",
         "Actual finish", "Stop", "Resume", "Deadline")
DAYS = ("Duration", "Remaining", "Total slack", "Free slack", "Baseline duration")
NUMBERS = (*DAYS, "Complete", "ID", "UID", "Outline level")
TEXTS = ("Name", "WBS", "Kind", "Flags", "Critical", "Constraint", "Predecessors", "Resources")
PROJECT = ("Status date", "Project start", "Project finish")
KINDS = ("task", "milestone", "summary")
SAME = {"total float": "Total slack", "free float": "Free slack", "% complete": "Complete",
        "percent complete": "Complete", "unique id": "UID",
        **{f"{heading.lower()} date": heading for heading in DATES}}
NAME_HEADINGS = {"task", "name", "task name", "activity", "activity name", "description"}


def _one_of(words) -> str:
    return "(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?!\w)"


class Words:
    """The patterns that depend on the columns the task list has. One it does not know is text."""

    def __init__(self, headings: tuple[str, ...]) -> None:
        self.column = {h.lower(): h for h in headings} | SAME
        self.every = self.column | {p.lower(): p for p in PROJECT}
        column, every = _one_of(self.column), _one_of(self.every)
        unit = r"(?: ?\((?:days|%|[A-Za-z]+\d+)\))?"
        self.pair = re.compile(rf"(?P<h>{every}){unit} ?[:=]? ?(?P<v>[^\s:=].*)", re.I)
        self.test = re.compile(rf"(?P<h>{column}){unit} ?(?P<op>{_TESTS}) ?(?P<v>.*)", re.I)
        self.right = re.compile(
            rf"(?P<h>{every})(?: ?(?P<s>[+-]) ?(?P<n>\d+) ?(?:calendar )?(?:days?|d)?)?", re.I)


_TESTS = (r"(?:does not contain|contains|starts with|is not blank|is blank|is not empty|is empty"
          r"|is not|is)(?!\w)|<=|>=|<>|!=|=|<|>")
_SAME_TEST = {"!=": "<>", "is not": "<>", "is": "=", "is empty": "is blank",
              "is not empty": "is not blank"}
words_for = lru_cache(maxsize=16)(Words)


# ---------------------------------------------------------------- one spelling for both sides
_SIGNS = {
    **dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-"),
    **dict.fromkeys(map(ord, "*_`\u200b\u2060\ufeff"), None),
    0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2264: "<=", 0x2265: ">=", 0x2260: "<>",
    0x2192: "->"}
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH = "|".join(_MONTHS)
_MDY = re.compile(rf"\b({_MONTH})[a-z]*\.? (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})\b", re.I)
_DMY = re.compile(rf"\b(\d{{1,2}})[ -]({_MONTH})[a-z]*\.?[ -](\d{{4}})\b", re.I)


def _iso(year: str, month: str, day: str) -> str:
    return f"{year}-{_MONTHS.index(month.lower()[:3]) + 1:02}-{int(day):02}"


def plain(text: str) -> str:
    """One line, plain signs, and a date with a month's name as 2026-07-08."""
    text = " ".join(text.translate(_SIGNS).split())
    text = _MDY.sub(lambda m: _iso(m[3], m[1], m[2]), text)
    return _DMY.sub(lambda m: _iso(m[3], m[2], m[1]), text)


def key(text: str) -> str:
    """A name as its words and numbers alone, so that punctuation cannot make two of it."""
    return " ".join(re.findall(r"[^\W_]+", plain(text).lower()))


class File:
    """One schedule as the check needs it: ``cells`` from ``task_cells``, by Unique ID."""

    def __init__(self, label: str, cells: dict[int, dict[str, str]], project: dict[str, str],
                 resources: dict[int, str]) -> None:
        self.label, self.cells, self.project = label, cells, project
        self.resources = {uid: key(name) for uid, name in resources.items()}
        self.keys = {uid: key(c["Name"]) for uid, c in cells.items()}
        self.headings = tuple(next(iter(cells.values()), dict.fromkeys(DATES + NUMBERS + TEXTS)))
        self.by_key: dict[str, list[int]] = {}
        self.by_row: dict[int, int] = {}
        for uid, k in self.keys.items():
            self.by_key.setdefault(k, []).append(uid)
            self.by_row[int(cells[uid]["ID"])] = uid

    @classmethod
    def of(cls, label: str, schedule: Schedule) -> File:
        return cls(label, task_cells(schedule), project_dates(schedule),
                   {r.unique_id: r.name for r in schedule.resources})


# ---------------------------------------------------------------- reading the answer
_ISO = re.compile(r"(\d{4}-\d\d-\d\d)(?:[ T](\d\d:\d\d)(?::\d\d)?)?")
_NUM = re.compile(r"([-+]?\d[\d,]*(?:\.\d+)?) ?(?:%|(?:working |work )?(?:days?|d))?", re.I)
_FIGURE = re.compile(
    r"\d{4}-\d\d-\d\d(?: \d\d:\d\d)?|\d+/\d+/\d+"
    r"|[-+]?\d[\d,.]*(?= ?(?:%|(?:working |work |calendar )?(?:days?|d)\b))", re.I)
_CUT = re.compile(r";|,(?!\d{3}\b)|[()\[\]]| - | (?:and|vs\.?|versus|against|with) ", re.I)
_OTHER_TIME = re.compile(
    r"\s*[(\[][^)\]\d]*\b(?:baselined?|original|previous|prior|old|was|planned|earlier)\b"
    r"[^)\]\d]*[)\]]", re.I)
_UID = re.compile(
    r"(?<!resource )\b(?:UID|Unique ?ID)\b[ :#=]*(\d+)"
    r"|(?<!resource )\b(?:UIDs|Unique ?IDs)\b[ :#=]*"
    r"(\d+(?:(?:, ?and |, ?| and | & |; ?)(?:UID )?\d+(?![\d-]| ?(?:days?|d\b|%|:)))*)", re.I)
_NEXT_TASK = re.compile(r"(?<=[.;]) (?=(?:UID|Unique ?ID) ?\d)", re.I)
_UNIT = re.compile(r" ?\((?:days|%|[a-z]+\d+)\)$")  # "Finish (baseline)" is not the Finish
_BULLET = re.compile(r"^(?:[-+>#\u2022\u00b7\u25aa\u25e6\u2023]+|\(?\d{1,3}[.)])\s+")
_BENEATH = re.compile(r"\s+\S|[-+*\u2022\u00b7\u25aa\u25e6\u2023]\s")
_NAME_ENDS = re.compile(r"[:;,(\[]")
_RULE = re.compile(r"RULE ?\d* ?: ?(.+)", re.I)
_LINK = r"\d+(?:FS|SS|FF|SF)(?:[+-][\d.]+d)?"
_LINKS = re.compile(rf"({_LINK}), ?(?={_LINK})")
_CONSTRAINT = re.compile(r"as (?:soon|late) as|must (?:start|finish) on|(?:start|finish) no ")
_NUMBER_OF_TASKS = re.compile(  # not "Phase 2 tasks"
    r"(?:^|[.:;,(] ?|\b(?:are|is|has|have|with|of|the|only|all|about|total|these|those|and) )"
    r"(\d[\d,]*) (?:[\w-]+ ){0,4}(?:tasks|activities|milestones)\b", re.I)


def _number(heading: str, text: str) -> str | None:
    """The digits of ``text``, or None where it is no number of that column: 5% is no slack."""
    m = _NUM.fullmatch(text)
    if not m or ("%" in text and heading != "Complete") or ("d" in text.lower()
                                                           and heading not in DAYS):
        return None
    return m[1].replace(",", "")


def says(heading: str, said: str, cell: str) -> bool | None:
    """True or False where it can be told, None where ``said`` is no value of that column."""
    said = said.strip().rstrip(".")
    if heading in DATES or heading in PROJECT:
        m = _ISO.fullmatch(said)
        return cell.startswith(m[1] + (f" {m[2]}" if m[2] else "")) if m else None
    if heading in NUMBERS:
        digits = _number(heading, said)
        if digits is None:
            return None
        places = len(digits.partition(".")[2])
        room = 0.5 * 10**-places if places < 2 else 0  # 59 is right for 59.4
        return cell != "" and abs(float(digits) - float(cell)) <= room + 1e-9
    if heading == "Predecessors" and re.fullmatch(rf"{_LINK}(?: {_LINK})*", said):
        return set(said.split()) <= set(cell.split(", "))  # some of them will do
    said, cell = said.lower(), plain(cell).lower()
    if heading in ("Critical", "Kind"):
        return cell == said if said in ("yes", "no", *KINDS) else None
    if heading == "Constraint" and _CONSTRAINT.match(said):  # with its date or without
        return (cell or "as soon as possible").startswith(said)
    return True if said == cell else None


class Reading:
    """What one answer says, line by line, held against ``files``."""

    def __init__(self, answer: str, files: Sequence[File]) -> None:
        self.files = list(files)
        self.words = words_for(tuple(dict.fromkeys(h for f in files for h in f.headings)))
        self.named: dict[int, bool] = {}  # uid: whether its own name stood beside it
        self.unknown: list[int] = []  # no file has them
        self.names: list[tuple] = []  # uid, why, the name given, the uids of that name, file
        self.figures: list[tuple] = []  # uid or None, heading, said, verdict, [(label, cell)]
        self.loose = 0  # figures held against nothing
        self.stray: list[str] = []  # dates in sentences that no task named beside them has
        self.rules: list[dict] = []
        self.unnamed: list[tuple] = []  # a task's name with no Unique ID in the answer
        self._owner: tuple | None = None
        self._header: list | None = None
        self._block: list[int] = []
        self._listing = gap = False
        for raw in answer.split("\n"):
            if not raw.strip():
                self._header, gap = None, True
                continue
            if gap and not _BENEATH.match(raw):
                self._owner, self._block = None, []
            gap = False
            beneath = bool(_BENEATH.match(raw))
            if raw.count("|") < 2:
                self._header = None
                for line in _NEXT_TASK.split(plain(raw)):
                    self._line(line, beneath)
            elif not self._row([plain(c) for c in raw.strip().strip("|").split("|")]):
                self._line(plain(raw.strip().strip("|").replace("|", ";")), beneath)
        self._names_alone(f" {key(answer)} ")

    def _has(self, uid, only):
        return [f for f in only or self.files if uid in f.cells]

    def _judge(self, uid, only, heading, said) -> bool:
        of_project = heading in PROJECT
        files = (only or self.files) if of_project else self._has(uid, only)
        if not of_project and any(heading not in f.headings for f in files):
            return False
        cells = [f.project[heading] if of_project else f.cells[uid][heading] for f in files]
        got = [says(heading, said, cell) for cell in cells]
        if not got or None in got:
            return False
        verdict = "agree" if all(got) else "unclear" if any(got) else "differ"
        self.figures.append((None if of_project else uid, heading, said.strip().rstrip("."),
                             verdict, [(f.label, c) for f, c in zip(files, cells, strict=True)]))
        return True

    def _pairs(self, uid, only, text) -> int:
        """Judge each ``heading value`` that alone fills the space between two separators."""
        settled = at = 0
        text = _LINKS.sub(r"\1 ", text)
        for m in [*_CUT.finditer(text), None]:
            piece = text[at:m.start() if m else None].strip(" ,;.:-")
            after = text[m.start():] if m else ""
            at = m.end() if m else at
            pair = self.words.pair.fullmatch(piece)
            if not pair or _OTHER_TIME.match(after):
                continue
            heading = self.words.every[pair["h"].lower()]
            if (uid is not None or heading in PROJECT) and heading != "UID":
                if self._judge(uid, only, heading, pair["v"]):
                    settled += len(_FIGURE.findall(pair["v"]))
        return settled

    def _own_name(self, uid, only, text) -> int:
        """How much of the start of ``text`` is the task's own name, whatever its punctuation."""
        best = 0
        for f in self._has(uid, only):
            words = [re.escape(w) for w in f.keys[uid].split()]
            m = words and re.match(
                r"[\W_]*" + r"[\W_]*".join(words) + r"(?![^\W_])[\"')\]]*", text, re.I)
            best = max(best, m.end() if m else 0)
        return best

    def _is_column(self, given) -> bool:
        """``Finish 2026-07-08`` or ``Critical``, where a name was expected."""
        given = given.strip()
        return given.lower() in self.words.every or bool(self.words.pair.fullmatch(given))

    def _called(self, uid, only, given, sure) -> bool:
        """Judge the words where the name belongs. False: the line is about a resource."""
        k, files, mine = key(given), only or self.files, self._has(uid, only)
        if not k:
            return True

        def begins(name) -> bool:  # "Paint fence is late" begins with a name, "Painting" does not
            return bool(name) and (k == name or (len(name) >= 8 and k.startswith(f"{name} ")))

        if any(begins(f.resources.get(uid)) for f in files):
            return False
        if any(f" {k} " in f" {f.keys[uid]} " for f in mine):  # a part of its own name will do
            self.named[uid] = True
            return True
        for f in files:
            row = f.by_row.get(uid)
            other = [row] if row and begins(f.keys[row]) else f.by_key.get(
                max((name for name in f.by_key if begins(name)), key=len, default=""), [])
            if other:
                why = "row" if other == [row] else "other"
                self.names.append((uid, why, f.cells[other[0]]["Name"], other, f))
                return True
        if sure and mine and " " in k and re.match(r"[A-Z0-9]", given.strip()):
            self.names.append((uid, "differs", given.strip(), [], mine[0]))
        return True

    def _mention(self, uid, only, listed) -> None:
        self._block.append(uid)
        if self._has(uid, only):
            self.named.setdefault(uid, False)
        elif uid not in self.unknown:
            self.unknown.append(uid)
        if listed and self._listing:
            self.rules[-1]["listed"].append(uid)

    def _row(self, row) -> bool:
        """A table's row. False where no heading row says how to read it."""
        if all(set(c) <= set("-: ") for c in row):
            return True
        words = [_UNIT.sub("", c.lower().removeprefix("columns: ")) for c in row]
        headings = ["Name" if w in NAME_HEADINGS else self.words.column.get(w) for w in words]
        no_figures = not re.search(r"\d", "".join(row))
        if "UID" in headings or (no_figures and sum(map(bool, headings)) >= 2):
            self._header = headings
            return True
        by = dict(zip(self._header or [], row, strict=False))
        cell = by.get("UID") or next((c for c in row if _UID.match(c)), "")
        m = re.match(r"(?:UID ?)?(\d+)\b(.*)", cell, re.I) if by else None
        if not m:
            return False
        uid, name = int(m[1]), by.get("Name", "")
        if self._called(uid, None, name if name != cell else m[2], True):
            self._mention(uid, None, True)
            for heading, said in zip(self._header, row, strict=False):
                if said and heading not in ("UID", "Name"):
                    if not (heading and self._judge(uid, None, heading, said)):
                        self.loose += len(_FIGURE.findall(said))
        return True

    def _line(self, line, beneath) -> None:
        line, only = _BULLET.sub("", line), None
        for f in self.files:
            for tag in (f.label, f.label.rsplit(".", 1)[0]):
                if not only and line.lower().startswith(f"[{tag.lower()}]"):
                    only = [g for g in self.files if g.label == f.label]
                    line = line[len(tag) + 2:].strip(" :")
        if m := _RULE.match(line):
            self.rules.append({"text": m[1], "listed": [], "only": only})
            self._listing, self._owner = True, None
            return
        first, uid, settled = _UID.search(line), None, 0
        if first and first[1]:
            uid, starts, end = int(first[1]), first.start() == 0, first.end()
        elif not first and (m := re.match(r"(\d+)\b", line)):
            if self._own_name(int(m[1]), only, line[m.end():]):
                uid, starts, end = int(m[1]), True, m.end()  # no "UID", and the file's own name
        rest, mentions = _UID.sub(" ", line), list(_UID.finditer(line))
        if uid is not None:
            body = line[end:]
            cut = self._own_name(uid, only, body)
            if cut:
                self.named[uid], body = True, body[cut:]
            mentions = list(_UID.finditer(body))
            if starts or not mentions:
                rest = body
                if not cut:
                    if starts:
                        body = body.lstrip(" -:;,(")
                        given = _NAME_ENDS.split(body, maxsplit=1)[0]
                        if self._is_column(given):
                            given = ""
                        body = body[len(given):]
                    else:  # "Test valve manifold (UID 1412)"
                        before = f" {key(line[:first.start()])}"
                        names = [k for f in self.files for k in f.by_key
                                 if len(k) >= 8 and before.endswith(f" {k}")]
                        given = max(names, key=len, default="")
                    if not self._called(uid, only, given, starts and body[:1] == ":"):
                        return
                    mentions = list(_UID.finditer(body))
                settled = self._pairs(uid, only, body[:mentions[0].start() if mentions else None])
            self._owner = (uid, only) if starts else None
            self._listing = self._listing and starts
            self._mention(uid, only, starts)
        elif first:
            self._owner, self._listing = None, False
        else:
            owner, of_owner = self._owner or (None, None)
            settled = self._pairs(owner, only or of_owner, line)
            if not settled and not (beneath and owner) and self.rules and self.rules[-1]["listed"]:
                self._listing = False  # a sentence ends the list that follows a rule
        for m in mentions:
            for other in map(int, re.findall(r"\d+", m[1] or m[2])):
                self._mention(other, only, False)
        left = _FIGURE.findall(_UID.sub(" ", rest))
        self.loose += max(len(left) - settled, 0)
        if len(left) > settled and self._block and not set(self._block) & set(self.unknown):
            known = {c[:10] for u in self._block for f in self._has(u, only)
                     for c in f.cells[u].values()}
            known |= {c[:10] for f in self.files for c in f.project.values()}
            self.stray += [d[:10] for d in left if _ISO.match(d) and d[:10] not in known]

    def _names_alone(self, text) -> None:
        for f in self.files:
            found = [k for k in f.by_key if len(k) >= 10 and " " in k and f" {k} " in text]
            for k in sorted(found, key=len, reverse=True):
                if f" {k} " in text:  # not inside a longer name already taken out
                    text = text.replace(f" {k} ", " | ")
                    told = any(given[2] == f.cells[f.by_key[k][0]]["Name"] for given in self.names)
                    if not told and not set(f.by_key[k]) & set(self.named):
                        self.unnamed.append((f.cells[f.by_key[k][0]]["Name"], f.by_key[k], f))


# ---------------------------------------------------------------- rules
_JOIN = re.compile(r'\s+(and|or)\s+(?=(?:[^"]*"[^"]*")*[^"]*$)', re.I)
_ORDER = ("<", "<=", ">", ">=")


class NotFollowed(ValueError):
    """Carries the words that stopped the rule."""


def parse(text: str, file: File) -> tuple[list[list[tuple]], int | None]:
    """The tests, lists of "and" joined by "or", and the number the answer states."""
    words = words_for(file.headings)
    condition, _, tail = plain(text).replace("->", ";").partition(";")
    m = re.match(r" ?(?:about |approximately |~ ?)?(\d[\d,]*)\b", tail)
    said = int(m[1].replace(",", "")) if m else None
    if len(condition) > 500:
        raise NotFollowed("more than 500 characters")
    groups: list[list[tuple]] = [[]]
    for i, part in enumerate(_JOIN.split(condition.rstrip(". "))):
        if i % 2:
            groups += [[]] if part.lower() == "or" else []
            continue
        part = part.strip()
        m = words.test.fullmatch(part)
        if not m:
            raise NotFollowed(part)
        heading, op = words.column[m["h"].lower()], m["op"].lower()
        op = _SAME_TEST.get(op, op)
        value = _value(heading, op, m["v"].strip(" :\"'"), file.project, words, part)
        groups[-1].append((heading, op, value))
    return groups, said


def _value(heading, op, value, project, words, part):
    if op in ("is blank", "is not blank"):
        # A link that was not followed leaves the cell blank, and a link to an
        # inactive row fills it. "Points to check" counts both cases rightly.
        if value or heading == "Predecessors":
            raise NotFollowed(part)
        return None
    counted = heading in DATES or heading in NUMBERS
    if not value or (counted and op in ("contains", "does not contain", "starts with")):
        raise NotFollowed(part)
    right = words.right.fullmatch(value)
    if right and (heading in DATES or heading in DAYS):
        other = words.every[right["h"].lower()]
        if not (other in (*DATES, *PROJECT) if heading in DATES else other in DAYS):
            raise NotFollowed(part)
        if other in PROJECT and not project[other]:
            raise NotFollowed(f"{part} (the file has no {other.lower()})")
        return other, int((right["s"] or "+") + (right["n"] or "0"))
    if heading in DATES:
        if not re.fullmatch(r"\d{4}(-\d\d(-\d\d( \d\d:\d\d)?)?)?", value):
            raise NotFollowed(part)
        return value
    if heading in NUMBERS:
        digits = _number(heading, value)
        if digits is None:
            raise NotFollowed(part)
        return float(digits)
    value = value.lower()
    if heading == "Critical":
        value = {"true": "yes", "false": "no"}.get(value, value)
    if (op in _ORDER or (heading == "Critical" and value not in ("yes", "no"))
            or (heading == "Kind" and value not in KINDS)):
        raise NotFollowed(part)
    return value


def _holds(a, op, b) -> bool:
    return {"=": a == b, "<>": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def meets(cells: dict[str, str], test: tuple, project: dict[str, str]) -> bool:
    heading, op, value = test
    cell = cells[heading]
    if op in ("is blank", "is not blank"):
        return (cell == "") == (op == "is blank")
    if isinstance(value, tuple):  # another heading, or a date of the project, with days added
        other, days = value
        right = project[other] if other in PROJECT else cells[other]
        if cell == "" or right == "":
            return False
        if heading in DATES:  # by the day
            moved = date.fromisoformat(right[:10]) + timedelta(days=days)
            return _holds(cell[:10], op, moved.isoformat())
        return _holds(float(cell), op, float(right) + days)
    if heading == "Constraint":  # the cell is a name and a date; blank is As Soon As Possible
        cell = plain(cell).lower() or "as soon as possible"
        if op in ("=", "<>"):
            dated = re.search(r"\d{4}-", value)
            same = cell.startswith(value) if dated else re.sub(r" \d{4}-.*$", "", cell) == value
            return same == (op == "=")
    if cell == "":
        return op in ("<>", "does not contain")
    if heading in DATES:
        return _holds(cell[:len(value)], op, value)
    if heading in NUMBERS:
        return _holds(float(cell), op, value)
    cell = plain(cell).lower()
    if heading == "Predecessors":  # 141 is not in 1412FS
        found = any(re.match(rf"{re.escape(value)}(?!\d)", item) for item in cell.split(", "))
        return found == (op in ("=", "contains"))
    if heading == "Resources" and op in ("=", "<>"):
        return (value in cell.split("; ")) == (op == "=")
    if op == "starts with":  # WBS 1.2 is not the start of 1.20
        whole = value.endswith(".") or cell[len(value):len(value) + 1] in ("", ".")
        return cell.startswith(value) and (heading != "WBS" or whole)
    if op in ("contains", "does not contain"):
        return (value in cell) == (op == "contains")
    return _holds(cell, op, value)


def run(groups: list[list[tuple]], file: File) -> list[int]:
    """The Unique IDs that meet the rule, in the file's order."""
    named = {heading for group in groups for heading, _, _ in group}
    return [
        uid for uid, c in file.cells.items()
        if ("Kind" in named or c["Kind"] != "summary")
        and ("Flags" in named or "INACTIVE" not in c["Flags"])
        and any(all(meets(c, test, file.project) for test in group) for group in groups)]


# ---------------------------------------------------------------- the words
SHOWN = ("ID", "Name", "Start", "Finish", "Baseline finish", "Complete", "Total slack")
MOST_ROWS = 200
MOST_LOOKS = 8
NOT_COVERED = "Not checked: the reasons given, and whether a rule asks what you asked."


def _n(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def _uids(uids: Sequence[int], most: int = 20) -> str:
    more = f" and {len(uids) - most:,} more" if len(uids) > most else ""
    return ", ".join(f"UID {u}" for u in uids[:most]) + more


def _join(words: Sequence[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _shown(heading: str, cell: str) -> str:
    if cell == "":
        return "nothing there"
    if len(cell) > 120:  # a finish milestone can have nine hundred predecessors
        return f"{cell[:120]} ..."
    return f"{cell} days" if heading in DAYS else f"{cell}%" if heading == "Complete" else cell


def check(answer: str, files: Sequence[File], question: str = "") -> dict | None:
    """What the screen, the download and the next question say about ``answer``."""
    if not files:
        return None
    r = Reading(answer, files)
    many, used, tables = len(files) > 1, [], []
    where = _join([f.label for f in files])
    look: list[str] = []
    told: list[str] = []

    def table(title, rows, extra=()):
        show = [*SHOWN, *(h for h in dict.fromkeys(extra) if h not in (*SHOWN, "UID"))]
        heads = {"Complete": "Complete (%)", "ID": "ID (row)"} | {h: f"{h} (days)" for h in DAYS}
        tables.append({
            "title": title,
            "columns": (["File"] if many else []) + ["Unique ID", *(heads.get(h, h) for h in show)],
            "rows": [([f.label] if many else []) + [str(u), *(f.cells[u].get(h, "") for h in show)]
                     for f, u in rows]})

    ran = 0
    for i, rule in enumerate(r.rules, 1):
        name, found = "The rule" if len(r.rules) == 1 else f"Rule {i}", []
        try:
            for f in rule["only"] or files:
                groups, said = parse(rule["text"], f)
                found.append((f, run(groups, f)))
        except NotFollowed as stop:
            rule["stopped_at"] = str(stop)
            told.append(f"{name} could not be run, so its number was not checked. "
                        f"It stopped at: {stop}")
            continue
        ran += 1
        rule["said"], rule["found"] = said, [(f.label, uids) for f, uids in found]
        columns = [h for group in groups for h, _, _ in group]
        used += columns
        for f, uids in found:
            if uids:
                title = f"The {_n(len(uids), 'task')} that meet{'s' if len(uids) == 1 else ''} "
                title += "the rule" if len(r.rules) == 1 else f"rule {i}"
                title += f" in {f.label}" if many else ""
                title += ": milestones counted, summary and inactive rows left out" \
                    if not {"Kind", "Flags"} & set(columns) else ""
                title += f"; the first {MOST_ROWS} are shown" if len(uids) > MOST_ROWS else ""
                table(title, [(f, u) for u in uids[:MOST_ROWS]], columns)
        if len(found) > 1:
            text = f"{name} gives " + _join([f"{len(u):,} in {f.label}" for f, u in found]) + "."
            if said is not None and said not in [len(uids) for _, uids in found]:
                look.append(f"{text} The answer says {said:,}.")
            else:
                told.append(f"{text} The answer does not say which file it means.")
            continue
        f, uids = found[0]
        short = [u for u in uids if u not in r.named] if rule["listed"] else []
        wrong = said is not None and said != len(uids)
        text = f"{name} gives {_n(len(uids), 'task')}."
        text += f" The answer says {said:,}." if wrong else ""
        text += f" It names {len(uids) - len(short):,} of them." if short else ""
        if short and (wrong or said is None):
            text += f" Not named: {_uids(short)}."
            wrong = True
        (look if wrong else told).append(text)
        extra = [u for u in dict.fromkeys(rule["listed"]) if u in f.cells and u not in uids]
        if extra:
            look.append(f"Listed under {name[0].lower()}{name[1:]}, and not meeting it: "
                        f"{_uids(extra, 8)}.")

    settled = set()
    for uid, why, given, uids, f in r.names:
        settled.add(uid)
        text = (f"UID {uid} is {f.cells[uid]['Name']}." if uid in f.cells
                else f"There is no UID {uid} in {f.label}.") + f" The answer calls it {given}"
        text += (f": {uid} is the row number (ID) of that task, and its Unique ID is {uids[0]}."
                 if why == "row" else f", which is {_uids(uids, 5)}." if why == "other" else ".")
        look.append(text)
    asked = {int(n) for n in re.findall(r"\d+", question)}
    for uid in r.unknown:
        if uid not in settled:
            (told if uid in asked else look).append(f"There is no UID {uid} in {where}.")
    for uid, heading, said, verdict, cells in r.figures:
        used += [heading] if heading not in PROJECT else []
        if verdict != "differ":
            continue
        has = "; ".join((f"{label}: " if many else "") + _shown(heading, c) for label, c in cells)
        text = f"{f'UID {uid}: the' if uid else 'The'} answer gives {heading} {said}."
        text += f" The file has {has}."
        if uid and heading in DATES:
            row = next(f for f in files if uid in f.cells).cells[uid]
            other = next((h for h in DATES if h != heading and says(h, said, row[h])), None)
            text += f" {said} is its {other}." if other else ""
        look.append(text)

    number = _NUMBER_OF_TASKS.search(_UID.sub(" ", plain(answer)))
    if number and not r.rules:
        told.append(f"The answer gives a number of tasks ({number[1]}) and no rule, "
                    f"so that number was not checked.")
    stray = [d for d in dict.fromkeys(r.stray) if d not in plain(question)]
    if stray:
        told.append(f"{_n(len(stray), 'date')} in sentences that no task named beside "
                    f"{'it' if len(stray) == 1 else 'them'} has: {', '.join(stray[:5])}. "
                    f"Worked out, assumed or wrong.")
    if r.unnamed:
        double = [f"{name} ({_uids(uids, 3)})" for name, uids, _ in r.unnamed if len(uids) > 1]
        text = f"{_n(len(r.unnamed), 'task name')} without a Unique ID."
        text += f" More than one task has the name: {'; '.join(double[:3])}." if double else ""
        told.append(text)

    verdicts = [figure[3] for figure in r.figures]
    if not (r.named or r.unknown or r.unnamed or verdicts or r.rules or r.loose or told):
        return None
    counts = [_n(len(r.named), "task") + " named by Unique ID" if r.named
              else "No task is named by its Unique ID"]
    if verdicts:
        agree, differ, unclear = (verdicts.count(v) for v in ("agree", "differ", "unclear"))
        text = f"{_n(len(verdicts), 'figure')} held against the file: {agree} agree"
        text += f", {differ} do{'es' if differ == 1 else ''} not" if differ else ""
        counts.append(text + (f", {unclear} on a line that names no file" if unclear else ""))
    counts += [f"{_n(r.loose, 'other figure')} not checked"] if r.loose else []
    counts += [f"{_n(len(r.rules), 'rule')}, {ran} run"] if r.rules else []

    alone = [u for _, uids, _ in r.unnamed if len(uids) == 1 for u in uids]
    rows = [(f, u) for u in dict.fromkeys([*r.named, *alone]) for f in files if u in f.cells]
    if rows:
        table("The tasks the answer names, as the file has them", rows, used)
        tables.insert(0, tables.pop())
    if len(look) > MOST_LOOKS:
        tables.insert(0, {"title": f"All {len(look)} findings", "columns": ["Finding"],
                          "rows": [[text] for text in look]})
        look[MOST_LOOKS:] = [f"{len(look) - MOST_LOOKS} more findings are in the list below."]
    return {
        "title": f"Held against {where} by this tool. No model took part.",
        "look": look, "told": told, "counts": ". ".join(counts) + ".", "closing": NOT_COVERED,
        "tables": tables, "named": list(r.named), "unknown": r.unknown,
        "names": [[uid, given] for uid, _, given, _, _ in r.names],
        "figures": [list(figure) for figure in r.figures],
        "rules": [{k: v for k, v in rule.items() if k != "only"} for rule in r.rules]}


ON_THE_PAGE = ("title", "look", "told", "counts", "closing", "tables")


def as_text(result: dict) -> str:
    """The block as plain lines, for the download."""
    look = [f"LOOK: {text}" for text in result["look"]]
    return "\n".join([result["title"], *look, *result["told"], result["counts"], result["closing"]])


def for_next_question(result: dict | None) -> str:
    """What the model is told ahead of the next question. Empty when nothing differed."""
    if not result or not result["look"]:
        return ""
    return f"[{result['title']} Its findings on your last answer: {' '.join(result['look'])}]"


# ---------------------------------------------------------------- the writing rules
def how_to_answer(labels: Sequence[str]) -> str:
    """Goes to the model after the question, on the wire and not in the stored question."""
    several = """
More than one schedule is attached. Start each of these lines with the file's name in square \
brackets, and write one line for each file:
[Rev B.mpp] UID 1412 Install pump skid: Finish 2026-05-08 17:00
""" if len(labels) > 1 else ""
    return HOW_TO_ANSWER + several


HOW_TO_ANSWER = """\
[Added by this tool, not by the analyst.]
How to write an answer about the tasks of an attached schedule. The analyst checks answers in \
Microsoft Project, and this tool holds them against the file. It can hold only what is written in \
the forms below.

Write plain text. The screen shows asterisks, hash signs and table bars as they are.

Name a task as UID, its Unique ID (the UID column, not the ID column), then its name as the task \
list has it. UID is for tasks only: name a resource by its name. The UID is citation enough. Under \
your answer this tool lists the start, finish, baseline finish, progress and total slack of every \
task you name, from the file, so do not repeat them all.

Give each task your answer rests on a line of its own, with the figures the answer turns on, each \
straight after its column heading and copied as shown, with semicolons between them:
UID 1412 Install pump skid: Finish 2026-05-08 17:00; Baseline finish 2026-04-17 17:00; \
Total slack -20 days
Write the project's own dates the same way:
Project finish 2026-08-28 17:00; Status date 2026-04-30 17:00

Before you say how many tasks meet a condition, or list them, write the condition on a line of its \
own, and after it the number of tasks in the whole file that meet it:
RULE: Complete < 100 and Total slack < 0; 6 tasks
This tool runs the rule over the file and lists every task that meets it. So name only the tasks \
that matter, 20 at most, on the lines straight after the rule. A rule is one or more tests joined \
by and, or by or, without brackets. A test is a column heading, then one of = <> < <= > >= \
contains, starts with, is blank, is not blank, then a value. Write dates as 2026-06-30. In place \
of a value you may write another heading or Status date, with days added:
RULE: Finish > Baseline finish + 30 days; 12 tasks
Dates are compared by the day. Summary rows are left out unless the rule names Kind, and inactive \
rows unless it names Flags. For the longest, the latest or the worst, write the rule that gives \
exactly the tasks you name:
RULE: Duration >= 45; 10 tasks
For the tasks that follow a task:
RULE: Predecessors contains 1412; 3 tasks
The counts under "Points to check" were made by this tool. Quote them as they stand, without a rule.
If no rule can say it, answer all the same, and say that you counted by reading.
"""
```

### 5.6 Cases for the tests

The made-up file, status date 2026-06-30 17:00, project finish 2026-10-02 17:00, and one resource, Unique ID 5, "Crane crew". Slack in days.

| UID | ID | Name | Kind | Start | Finish | Baseline finish | Duration | Complete | Remaining | Total slack | Also |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 12 | 1 | Pump station | summary | 2026-03-02 08:00 | 2026-08-28 17:00 | 2026-08-07 17:00 | 130 | 22 | 101 | -20 |  |
| 88 | 12 | 30 Day Notice | milestone | 2026-03-02 08:00 | 2026-03-02 08:00 | 2026-03-02 08:00 | 0 | 100 | 0 | 0 |  |
| 90 | 13 | Old notice | milestone | 2026-03-09 08:00 | 2026-03-09 08:00 | 2026-03-09 08:00 | 0 | 0 | 0 | 0 | Flags INACTIVE |
| 310 | 55 | Paint fence | task | 2026-09-28 08:00 | 2026-10-02 17:00 | 2026-10-02 17:00 | 5 | 0 | 5 | 64 |  |
| 1533 | 120 | 60% design review | task | 2026-06-22 08:00 | 2026-07-03 17:00 | 2026-07-03 17:00 | 10 | 0 | 10 | -1 |  |
| 977 | 204 | Deliver control panel (Area B) | task | 2026-05-04 08:00 | 2026-08-04 17:00 | 2026-07-14 17:00 | 66 | 10 | 59.4 | -5 |  |
| 1412 | 310 | Install pump skid - Unit 2 | task | 2026-06-01 08:00 | 2026-07-08 17:00 | 2026-06-17 17:00 | 28 | 0 | 28 | -20 |  |
| 1415 | 313 | Test valve manifold | task | 2026-07-09 08:00 | 2026-07-22 17:00 | 2026-07-01 17:00 | 10 | 0 | 10 | -20 | Predecessors 1412FS |
| 1610 | 410 | Cure slab 28 days - Pad 3 | task | 2026-06-10 08:00 | 2026-07-17 17:00 | 2026-07-10 17:00 | 28 | 25 | 21 | -2 | Constraint Must Finish On 2026-07-17 17:00 |
| 2031 | 498 | Issue closeout documentation | task | 2026-08-05 08:00 | 2026-08-28 17:00 | 2026-08-07 17:00 | 18 | 0 | 18 | -3 |  |
| 2200 | 700 | Test valve manifold | task | 2026-09-17 08:00 | 2026-09-30 17:00 | 2026-09-30 17:00 | 10 | 0 | 10 | 15 |  |

In the tables, " / " stands for a line break, and `\u2011` and the like for the characters themselves.

Unique IDs and names, C3. "Named" is what `Reading.named` holds; LOOK is what the screen marks.

| Answer | Named | On the screen |
|---|---|---|
| `UID 1412 Install pump skid: late` | 1412 | nothing marked |
| `**UID 1412 \u2013 Install pump skid \u2013 Unit 2**` | 1412 | nothing marked |
| `1412 Install pump skid - Unit 2 is late` | 1412 | nothing marked |
| `UIDs 1412, 1415 and 977 are late` | 1412, 1415, 977 | nothing marked |
| `UID 977 Test valve manifold finishes late` | 977 | LOOK UID 977 is Deliver control panel (Area B). The answer calls it Test valve manifold, which is UID 1415, UID 2200. |
| `Test valve manifold (UID 1412) is late` | 1412 | LOOK UID 1412 is Install pump skid - Unit 2. The answer calls it Test valve manifold, which is UID 1415, UID 2200. |
| `UID 313 Test valve manifold is late` | none | LOOK There is no UID 313 in Rev B.mpp. The answer calls it Test valve manifold: 313 is the row number (ID) of that task, and its Unique ID is 1415. |
| `UID 1412 Pump work: late` | 1412 | LOOK UID 1412 is Install pump skid - Unit 2. The answer calls it Pump work. |
| `UID 1412 Critical: yes` | 1412 | nothing marked |
| `UID 1412 has slipped: see above` | 1412 | nothing marked |
| `UID 5 Crane crew has two tasks` | none | no block |
| `UID 4242 is not in the file` | none | LOOK There is no UID 4242 in Rev B.mpp. |
| `UID 4242 is not in the file` (the question: What about UID 4242?) | none | There is no UID 4242 in Rev B.mpp. |
| `Install pump skid - Unit 2 is late` | none | 1 task name without a Unique ID. |
| `Test valve manifold is late` | none | 1 task name without a Unique ID. More than one task has the name: Test valve manifold (UID 1415, UID 2200). |
| `You are welcome.` | none | no block |

Rules, C4.

| Rule | Tasks that meet it | Number stated |
|---|---|---|
| `Complete < 100 and Total slack < 0; 6 tasks` | 1533, 977, 1412, 1415, 1610, 2031 | 6 |
| `Kind = milestone` | 88 |  |
| `Kind = milestone and Flags contains INACTIVE` | 90 |  |
| `Constraint = Must Finish On` | 1610 |  |
| `Constraint = Must Finish On 2026-07-17` | 1610 |  |
| `Constraint = As Soon As Possible` | 8 tasks |  |
| `Constraint contains Must or Total slack > 60` | 310, 1610 |  |
| `Finish > Baseline finish + 20 days` | 977, 1412, 1415, 2031 |  |
| `Finish > Baseline finish + 21 days` | none |  |
| `Finish <> Deadline` | none |  |
| `Finish >= 2026-07 and Finish <= 2026-07` | 1533, 1412, 1415, 1610 |  |
| `Finish > Status date and Finish <= Status date + 30 days` | 1533, 1412, 1415, 1610 |  |
| `Predecessors contains 1412` | 1415 |  |
| `Predecessors contains 141` | none |  |
| `Duration >= 28 -> 3 tasks` | 977, 1412, 1610 | 3 |
| `complete (%) < 100% AND total float < -4d.` | 977, 1412, 1415 |  |
| `Name contains "valve manifold"` | 1415, 2200 |  |
| `Name contains pump and motor` | refused at `motor` | |
| `Predecessors is blank` | refused at `Predecessors is blank` | |
| `Complete < 100 and (Critical = yes or Total slack < 0)` | refused at `(Critical = yes` | |
| `Finish > June 30` | refused at `Finish > June 30` | |
| `Finish between 2026-07-01 and 2026-07-31` | refused at `Finish between 2026-07-01` | |
| `Duration > 8 weeks` | refused at `Duration > 8 weeks` | |
| `Status = late` | refused at `Status = late` | |
| `Critical = maybe` | refused at `Critical = maybe` | |
| `Total slack < Finish` | refused at `Total slack < Finish` | |

Figures, C5.

| Answer | Judged | Not checked |
|---|---|---|
| `UID 1412 Install pump skid - Unit 2: Finish 2026-07-08 17:00; Total slack -20 days` | Finish: agree; Total slack: agree | 0 |
| `UID 1412 Install pump skid - Unit 2: Finish 2026\u201107\u201108; Total slack \u221220\u202fdays` | Finish: agree; Total slack: agree | 0 |
| `UID 1412 Install pump skid - Unit 2 /  /   - **Finish:** July 8, 2026 /   - Total slack: -20 d` | Finish: agree; Total slack: agree | 0 |
| `Install pump skid - Unit 2 (UID 1412): Finish = 2026-07-08` | Finish: agree | 0 |
| `UID 1412 \| Install pump skid - Unit 2 \| Finish 2026-07-08 \| Total slack -20 days` | Finish: agree; Total slack: agree | 0 |
| `\| Unique ID \| Task \| Finish date \| Slip \| / \|---\|---\|---\|---\| / \| 1412 \| Install pump skid - Unit 2 \| 2026-07-08 \| 21 days \|` | Finish: agree | 1 |
| `\| UID \| Task \| Finish (baseline) \| / \|---\|---\|---\| / \| 1412 \| Install pump skid - Unit 2 \| 2026-06-17 \|` | nothing | 1 |
| `UID 977 Deliver control panel (Area B): Finish 2026-07-14` | Finish: differ | 0 |
| `UID 977 Deliver control panel (Area B): Finish 2026-07-14 (baseline)` | nothing | 1 |
| `UID 977 was due to finish on 2026-07-14` | nothing | 1 |
| `UID 977 is 90% complete` | nothing | 1 |
| `UID 1533 60% design review: Complete 0%` | Complete: agree | 0 |
| `UID 1610 Cure slab 28 days - Pad 3: Remaining 21 days` | Remaining: agree | 0 |
| `UID 977 Deliver control panel (Area B): Remaining 59 days` | Remaining: agree | 0 |
| `UID 1415 Test valve manifold: Predecessors 1412FS` | Predecessors: agree | 0 |
| `UID 1415 Test valve manifold: Predecessors 1411FS` | Predecessors: differ | 0 |
| `UID 1610 Cure slab 28 days - Pad 3: Constraint Must Finish On 2026-07-17` | Constraint: agree | 0 |
| `Project finish 2026-08-28; Status date 2026-06-30` | Project finish: differ; Status date: agree | 0 |
| `If UID 977 slips it ends on 2026-08-18` | nothing, and 2026-08-18 is mentioned | 1 |
| the same figure with two files attached, where Rev A.mpp has 2026-06-17 | Finish: unclear | 0 |
| the same again, with `[Rev A.mpp]` at the head of the line | Finish: differ | 0 |

Also: the examples in `HOW_TO_ANSWER`, read back by `Reading`, must all be understood (run). For a file without custom fields the headings of `task_cells` must be exactly `DATES`, `NUMBERS` and `TEXTS` (run): a column another unit adds then fails that test until someone decides what kind of value it holds.

### 5.7 What the other units take from here

- **D.** `_task_columns(view)` is the first of the two moves D1 asks for. `schedules` is D2, with the member's path where D2 has a prefix. A second file of the same name is told apart in `Conversation.attach`. The writing rules already ask for one line for each file.
- **E.** E3 needs no look-up and no FACT and COUNT lines of its own. `check()` returns `named`, `unknown`, `names`, `figures` and `rules` as plain data for each model's answer. When the check itself failed they are missing, so read them with `.get`. The request E2 keeps is `Sent.parts`.
- **F.** A new column is known to the rules at once, as text. `task_cells` keeps the bracket where two headings are the same without it, so a custom field that someone called "Finish" does not take the place of the finish.

### 5.8 What none of this can see

- Whether a rule asks what the analyst asked, and whether a reason or a cause is right. The last line of the block says so every time.
- Figures in sentences. They are counted.
- How many links or resources there are, and anything about the whole project but its three dates.
- Schedules in a project workspace, and `.xml` and `.xer` files: they give no `Schedule`. An answer about those gets no block at all.
- How well a real model keeps to the writing rules, and whether they make its answers better, worse or only different. Not checked.
