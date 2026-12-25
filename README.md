# Analyst AI

A local web application for asking an AI model questions — on their own,
or about documents you give it. Spreadsheets and PDFs today, with a
project library that keeps reference documents across sessions.

Everything runs on your machine. The server binds `127.0.0.1` and
nothing is reachable from the network. Which model answers is your
choice: a local one, or a remote endpoint you have explicitly approved.

---

## Start here

**Windows — put an icon on your Desktop.** From the repository root, once:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\Install-DesktopShortcut.ps1
```

That creates two Desktop icons: **Analyst AI** to start it, and
**Analyst AI - Stop** to stop it. Double-click the first. First run
builds a `.venv` and takes a minute.

The Stop icon asks before acting, and Enter means yes — stopping discards open
conversations, which are held in memory and never written to disk — and
refuses to touch a process this repository did not start.

**Any platform — run it directly:**

```bash
python -m app.main        # http://127.0.0.1:5000
```

`create_app()` refuses to start without `FLASK_SECRET_KEY` set. The
launcher makes one for each run unless you have set your own; set your
own if you start the app by hand. To use another port, pass `-Port` to
the launcher or set `FLASK_RUN_PORT`.

| Where | What |
|---|---|
| `/chat` | The main interface — conversations, file attachments, project workspaces |
| Settings drawer in `/chat` | Pick a model endpoint, enter its key, set the session's data marking |
| `/` | Opens `/chat`. The legacy schedule-analysis dashboard was here and is off by default — see [below](#the-schedule-analysis-surface) |

Install notes, including removal and what the installer does and does not
change on the workstation: **`docs/DESKTOP-INSTALL.md`**.

---

## What you can do with it

**Ask a question.** Open `/chat`, type, get a streamed answer. No file
required.

**Attach a document and ask about it.** Drag a file onto the
conversation or use the attach control. The file is read, its text is
extracted, and the text is added to the prompt. The bytes are discarded
in the same request — only extracted text is kept, and only in memory.
While a file is being read, a question in that conversation is not
sent: it would be answered without the file. It stays in the box, and
the page says which file it is waiting for. A new conversation can be
used meanwhile.

**See that it is working, and stop it.** From the moment a question is
sent, a line over the message box says what is happening and for how many
seconds. **Stop** ends the answer and keeps what has arrived of it. An
answer that is not whole (stopped, cut off or failed) says so under it, in
an export too, and the model is told so with the next question. The
gateway may go on for a moment: its connection is closed when its next
word arrives.

**Type ahead.** A message sent while another is being answered is held, in
sight, and goes out when that answer is complete. **Send now** stops the
answer and sends it at once. After an answer that was not completed the
held messages wait for you. They are on the page only: a reload loses them.

**Pick the model** beside the message box. It is asked your next question,
and each answer names the model that gave it and the time it took. Tables
and lists are shown as such, and **Copy** gives Word and Excel real tables.
If a cell looks like a formula you get plain text instead, because a
formula in a schedule would run where it is pasted.

**Build a project workspace.** A project is a named library of
documents that persists across conversations, in the way Claude
desktop's projects do. Select a project and its documents become
available to every conversation you point at it, without re-attaching
them. Large workspaces are searched rather than pasted wholesale: the
passages bearing on your question are retrieved and the rest is left
out.

**Ask about scheduling method.** A question that names a method term, such
as float, CPLI, concurrent delay or windows analysis, takes up to three
passages from the tool's own reference library with it, and the answer can
cite them. Any other question goes without. The passages explain the
method. They hold nothing about your files.

**Choose where the question goes.** Three backends: a local model via
Ollama, Anthropic's API, or a remote gateway from your own approved
list. Nothing is sent anywhere until you have selected an endpoint and
supplied its key.

---

## File formats

Readable as a chat attachment or a project document, today:

| Format | Extension | Reader |
|---|---|---|
| Excel workbook | `.xlsx`, `.xlsm` | openpyxl |
| PDF | `.pdf` | pypdf |
| PowerPoint | `.pptx` | python-pptx |
| Primavera P6 export | `.xer` | built-in parser |
| Schedule XML | `.xml`, `.pmxml` | built-in parser |
| Microsoft Project | `.mpp` | Microsoft Project itself, where it is installed |

**Excel and PDF are the focus.** The others work and are tested;
they are simply not where the effort is going right now.

**Scanned pages are read too.** A PDF page with no text layer — a
signed transmittal, a faxed letter — is rasterised and put through OCR
rather than reported as blank. It needs no Tesseract, no poppler and no
administrator rights: both dependencies are ordinary pip wheels whose
models run on your CPU, so nothing is sent anywhere.

**One version constraint, stated plainly:** the recognition engine
publishes no wheel for **Python 3.13** — its newest release declares
`Requires-Python <3.13`. On 3.13 there is nothing to install, OCR is
unavailable, and a scanned page is reported unreadable as before. Run
Python 3.11 or 3.12 if you need OCR.

**OCR output is labelled, always.** The section reads
`Page 4 (OCR — machine transcription)` and a warning names the pages
and asks you to verify figures against the original. This is not
boilerplate: on this project's own test fixture OCR read `CP012` as
`CPO12`, a zero as a letter. A recognised figure is a guess about
pixels, and a guess quoted with a page number is worse than an
unreadable page.

**Documents are read whole.** There is no row, column, page or slide
cap — a workbook with fifty thousand rows and two hundred columns is
extracted in full, and so is the prompt built from it. Earlier builds
capped extraction at 500 rows and 64 columns per sheet and then split a
60,000-character prompt budget across every attachment; on nine files
that was about 6,600 characters each, and the column cut was applied
with no warning at all.

The trade that removes, and it is a real one: an over-long prompt is now
**refused by the model endpoint** rather than trimmed and declared. When
that happens the error says so explicitly, names the request size, and
tells you what to do about it. For a corpus too large for any context
window, the answer is a project workspace — store everything, retrieve
what bears on the question — not a bigger prompt.

### Microsoft Project files

`.mpp` is a closed format, so the tool reads it by driving the copy of
Microsoft Project installed on your computer. There is no other reader:
without Project the file is refused, with the suggestion to save it as
XML. What to expect:

- **Close Microsoft Project first.** The tool will not read a schedule
  while Project is open, because finishing the read could close your
  window. It says so and leaves your window alone.
- **If a file is refused, the message says at which step.** To find out
  more, close Project and run
  `.\.venv\Scripts\python.exe -m app.parsers.check` in the tool's folder.
- **It reads, and does not recalculate.** Dates, slack and the critical
  flag are Project's own. The model receives the task list with links,
  baselines, constraints and resources by name, the working hours and
  holidays of the calendars that tasks follow, and a short list of
  points to check that the tool counted.
- **What it could not read is written at the top**: a missing status
  date, a link into another project's file, a value it had to replace.
  Notes, custom fields and costs are not read, and the text says that
  too.
- **A read stops after five minutes.** A file that asks a question when
  it opens, such as one with a password, cannot be read.

**Run on one real schedule so far.** On 2026-12-23 this reader read a
file of about 2,100 tasks through Microsoft Project on the workstation,
and every count agreed with Project's own. Everything else is tested
against a stand-in for Microsoft Project.

### Not yet, and honestly labelled

`.docx`, `.txt`, `.md` and `.csv` are not readable at all yet. They are
next.

---

## Connecting a model

Open the settings drawer in `/chat`.

**Local model (Ollama).** No key, no network egress. Requires a running
Ollama daemon.

**Approved remote gateway.** Endpoints are declared in
`app/ai/approved_gateways.json` — the only place an endpoint can become
eligible to receive controlled content. The settings UI selects from
that list and can never mint a new entry at runtime, so adding an
endpoint is a deliberate, reviewable, version-controlled edit.

Select the endpoint, tick the attestation box, paste the key and press
**Save**. The tool then gets the list of models, and you pick one there or
beside the message box. **Test connection** does the same again. Models
whose names say that they are not for chat (embeddings, images) are left
out.

**About the key.** It is sent only as the endpoint's `Authorization`
header. It is never written to the repository, never placed in a
cookie, and never logged. By default it lives in process memory and is
re-entered after a restart; optional persistence goes through Windows
Credential Manager, which needs no administrator rights. Reads return a
fingerprint — prefix and length — never the key.

**About the paperwork.** A registry entry records an `ato_reference`,
an `approving_authority` and an expiry. Recording them strengthens your
audit position; they do not gate the endpoint. What does halt: an entry
that does not claim the classification you are sending, an expiry that
has lapsed, and an expiry that cannot be parsed. No attestation
overrides those.

---

## Keeping data local

The defaults assume your documents are sensitive.

- The server binds `127.0.0.1`. Nothing is reachable from the network.
- Uploaded bytes are extracted and deleted within the same request. Only
  extracted text is retained, and conversations live in memory. If the
  tool is stopped while it reads a file, the copy it was reading stays in
  the `being_read` folder of the uploads folder until the tool starts
  again: it deletes such copies first, and says how many. Copies that a
  version before 2026-12-23 left are not deleted by themselves.
  `.\.venv\Scripts\python.exe -m app.documents.leftovers` lists them, and
  deletes the ones you choose.
- A session carries a data marking. A project workspace carries its own.
  When a conversation draws on a workspace, the **more restrictive of the
  two** governs where it may be sent — because selecting a workspace
  means transmitting that workspace's text.
- Every transmission to a remote endpoint, **and every refusal**, is
  recorded in an append-only egress log.
- Retrieval over a workspace is lexical (BM25) and runs in the standard
  library. Building an embedding index by calling a hosted embedding API
  would itself be an export, so nothing here does that.

On a stock install, `CUI_SAFE_MODE` is on. It blocks the Anthropic path,
and it also refuses to mark a session unclassified. Turning it off is a
change to `app/config.py`; no setting in the interface does it.

---

## The schedule-analysis surface

**These pages are legacy and off by default.** Set
`LEGACY_DASHBOARD_ENABLED=1` before starting the tool to turn them on.
Without it their addresses answer 404 and `/` opens `/chat`.
`SCHEDULE_PARSER_ENABLED=1` is needed as well for figures read from
your file through Microsoft Project; without it they are sample data
under a MOCK DATA banner. A file uploaded to these pages stays in the
uploads folder until it is removed on the upload page or **End
Session** is used there, and that page is reachable only while the
pages are on. End Session removes only the files of the browser session
it is clicked in. The launcher makes a new session key for each run
unless you have set your own, so a file left by an earlier run cannot be
seen or removed from inside the tool, with the pages on or off: delete
it by hand. The uploads folder is the one `UPLOAD_ROOT` names; with that
unset it is `asas_uploads` in the temporary folder Python uses, which on
Windows is normally `%TEMP%\asas_uploads`.

Switched on, they are a schedule forensics dashboard at `/`, separate
from `/chat`: upload one or two Microsoft Project files and get a DCMA
14-point health assessment (`app/metrics/`, one module per check),
critical-path calculation, version comparison, driving-path and float
analysis, and manipulation-pattern scoring (`app/engine/`).

**Report export to Word, Excel or PDF is not built.** The prior build
had it; this one does not yet. Results are rendered in the browser.

**It is a specialised tool that happens to live in the same
application, not what this application is for.** If you are here for
general document analysis, you want `/chat` and can leave these pages
off. It is documented here because the code is in the tree and one
variable makes it reachable, and a README that hid a whole surface
would be lying by omission.

---

## Installation

```bash
git clone <this repository>
cd AI-LLM-Interface
python -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**Optional, for a local model:** install [Ollama](https://ollama.com)
and start the daemon.

**Optional, for `.mpp` files:** Microsoft Project, installed on the same
Windows computer. Nothing in the application needs Java.

---

## Configuration

| Variable | Effect |
|---|---|
| `FLASK_SECRET_KEY` | **Required.** `create_app()` refuses to start without it. The desktop launcher makes one per run when it is unset. |
| `FLASK_RUN_PORT` | Port to listen on. 5000 when unset. The launcher sets it from `-Port`. |
| `PROJECT_ROOT` | Where project workspaces are stored. |
| `LEGACY_DASHBOARD_ENABLED` | Set to `1` to turn the legacy schedule dashboard pages on. Unset, they are off: their addresses answer 404 and `/` opens `/chat`. Read once, at start. |
| `SCHEDULE_PARSER_ENABLED` | With those pages on, set to `1` to read a schedule dropped on the dashboard through Microsoft Project. Unset, the dashboard shows sample figures under a MOCK DATA banner. Nothing sets it for you, the launcher included. The chat reads `.mpp` files without it. |

Model endpoints are configured in the settings drawer, not in
environment variables. Keys are never read from the repository tree.

---

## Testing

```bash
python -m pytest -q          # full suite
python -m pytest -m browser  # Playwright tests only
```

The browser tests drive real Chromium and run locally. Do not run
`python -m playwright install` — the fixture falls back to the
container's Chromium.

Lint with `ruff check .`, which is what CI runs. `ruff` does not lint
JavaScript; `tests/test_js_terminal_error_handling.py` runs
`node --check` over the live scripts, and a new `.js` file must be added
to its list in the same commit.

---

## Project layout

```
app/
  ai/           model backends, approved-gateway registry,
                credential store, egress log
  chat/         conversations and the prompt budget
  documents/    format extractors (xlsx, pdf, pptx, xer, schedule xml)
  knowledge/    BM25 index and corpus chunking
  projects/     project workspaces: storage and retrieval
  routes/       HTTP surface
  sessions/     session state
  storage/      persistence helpers
  web/          templates, CSS, JavaScript

  -- schedules, for the chat and for the legacy dashboard --
  parsers/      .mpp reader (drives Microsoft Project)
  models/       schedule data model
  engine/       CPM, comparator, driving path, manipulation scoring;
                the chat's schedule text uses its duration arithmetic
                and the reader check its CPM
  contracts/    result types the engine and the dashboard share

  -- the legacy schedule dashboard (off by default) --
  metrics/      DCMA 14-point checks, one module per check
  overlay/      NASA overlay on the DCMA results
docs/
  BUILD-PLAN.md          the specification
  DESKTOP-INSTALL.md     Windows install and removal
  STATE/HANDOFF.md       measured state, open findings, session log
archive/
  prior-build-2026-04-16/  the pre-greenfield build, with its own README
```

`docs/STATE/HANDOFF.md` is the live source of truth for what is built,
what is open and what is merely intended. Where this README and that
document disagree, that document was measured more recently.

---

## Roadmap

Nearest first. None of this is committed to a date.

1. `.docx`, `.txt`, `.md` and `.csv` extraction.
2. Morphological matching in workspace retrieval. Search is currently
   exact-token, so an exhibit reading "delayed" does not match a
   question asking about "delay". The prompt says so when it happens
   rather than answering silently without the workspace, but a
   declaration is not the evidence you wanted.
3. Computed schedule metrics in the chat and project surfaces, rather
   than only on the dashboard.
4. Multi-version comparison.

---

## License

Internal tool — license to be set by the owner.

## Contributing

Run `ruff check .` and the full suite before opening a pull request.
Pull requests open as drafts.
