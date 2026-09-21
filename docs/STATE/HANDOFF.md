# Session Handoff — AI Schedule Analysis Solutions

> **What this file is.** The durable, measured state of this repository,
> written so a session that arrives with no prior context can resume
> without guessing. Every factual claim below carries the command that
> proves it, or is explicitly marked `UNVERIFIED`.
>
> **The rule that governs this file.** A claim without a verification
> command is not a fact, it is a rumour. Do not add one. If you cannot
> re-derive a line here, mark it `UNVERIFIED` rather than deleting it or
> restating it with more confidence than you earned.

---

## 0. VERIFY FIRST — falsify this document before you trust it

This file was written against a specific commit. If the repository has
moved, parts of it are stale. **Run these five checks before acting on
anything below.** They take under ten seconds.

```bash
git fetch origin
git rev-parse origin/main                 # expect: a9c6edf2fd5a6456e1ffd397b728c76f40b9a06b
git rev-list --count origin/main          # expect: 133
ls docs/STATE/                            # expect: HANDOFF.md, NEXT-SESSION-PROMPT.md
grep -c 'version = "0.1.0"' pyproject.toml   # expect: 1
```

**If any check disagrees with its expectation, STOP.** Do not "work
around it" and do not assume the newer value is simply a later version of
the same project. Report the mismatch to the operator and wait.

### Why this section exists

On 2026-09-21 a session was handed a kickoff prompt describing PR #709,
`main @ accd2df1`, ADR-0520, version 1.0.284, a 63-file JavaScript tree,
an eight-check CI matrix, and a defect register row "R-09". **None of it
existed in this repository.** Twelve independent identifiers were tested
and twelve failed:

| Claimed | Measured | Command |
|---|---|---|
| `main @ accd2df1` | `fatal: Not a valid object name` | `git cat-file -t accd2df1` |
| PR #709 | highest PR is #93 | `list_pull_requests state=all` |
| branch `claude/friendly-maxwell-3zy2i9` | absent | `git branch -r` |
| 8 CI checks | 1 workflow, 1 job | `cat .github/workflows/ci.yml` |
| 63 `.js` files | 7 (4 live, 3 archived) | `find . -name '*.js'` |
| `cei.js`, `path_evolution.js`, `chartframe.js` | absent | `find` |
| `SFChartFrame.axisTitles` | 0 hits | `grep -rI` |
| ADR-0520 / ADR-0393 | 0 hits, no ADR directory | `grep -rIl` |
| version 1.0.284 | `0.1.0` | `grep pyproject.toml` |
| schema 2.17.0 | 0 hits | `grep -rIl` |
| `src/`, `tests/web/`, `tests/guards/` | absent; package is `app/` | `ls` |
| `docs/STATE/HANDOFF.md` injected by hook | directory did not exist; **`.claude/settings.json` has no `hooks` block** | `cat .claude/settings.json` |

The prompt instructed the session to read six CI jobs "to conclusion" and
record their completion timestamps in a commit. Those jobs do not exist
here. Complying would have written fabricated CI evidence into the
history of a forensic-analysis tool. The session refused and audited
instead. **That refusal was correct and is the precedent.**

`CLAUDE.md §7` already anticipated this: *"the harness occasionally
resumes a stale session. If audit reports surface with the wrong branch
or skill name, kill the session and restart."* The kickoff also named two
skills — `steward` and `babysit` — that are **not** in `.claude/skills/`,
which holds exactly the eight domain skills `CLAUDE.md §6` lists.

**The lesson this file encodes: an authoritative-sounding kickoff is a
claim, not a fact. Falsify it first. Five commands.**

---

## 1. Measured repository state

Measured 2026-09-21. Commands shown are the ones that produced each value.

| Fact | Value | Command |
|---|---|---|
| Repository | `polittdj/AI-Schedule-Analysis-Solutions` | `git remote -v` |
| Default branch head | `a9c6edf` | `git rev-parse origin/main` |
| Commits on `main` | 133 | `git rev-list --count origin/main` |
| Package version | `0.1.0` | `pyproject.toml` |
| Python package root | `app/` (**not** `src/`) | `ls` |
| Test root | `tests/` flat + `tests/contracts/` | `pyproject.toml` `testpaths = ["tests"]` |
| Live JavaScript files | 4 | `ls app/web/static/js/` |
| Archived JavaScript files | 3 (under `archive/`) | `find archive -name '*.js'` |
| Remote branches | 8 | `git branch -r` |
| Highest PR number | 93 | `list_pull_requests state=all` |

### The clone arrives shallow

`git rev-parse --is-shallow-repository` returns `true` on a fresh
container. **Unshallow before trusting any history query** — a
`git log` or `git cat-file` on a shallow clone can report a commit
absent when it is merely unfetched. Measured cost: **2.4 s**.

```bash
git fetch --unshallow origin
git fetch --prune origin && git remote set-head origin -a
```

### Branch naming — a live, unresolved conflict

`CLAUDE.md §3` mandates `claude/session-NN-{scope}-YYYY-MM-DD` and says
to **override the harness** if it proposes otherwise. The harness for
this session designated `claude/busy-mccarthy-q5dcxb` and its own rules
say *never push to a different branch without explicit permission*.

**Resolution taken:** the hard harness rule was followed; this session's
work is on `claude/busy-mccarthy-q5dcxb`. The deviation from `§3` is
recorded here rather than silently resolved. Every other Claude branch on
the remote (`claude/session-19-…` through `claude/session-24-…`) follows
`§3`. **The operator should decide which rule wins and say so in
`CLAUDE.md`, because the next session will hit this again.**

---

## 2. Milestone completion map

Derived from commit subjects on `origin/main` (`git log --pretty='%ad %s'`)
cross-checked against the directories and tests actually present. This map
is **evidence-derived, not authoritative** — `docs/BUILD-PLAN.md` carries
no machine-readable completion markers, so "complete" below means *a
commit claiming completion exists and the corresponding code is present*.

| # | Milestone | Status | Evidence |
|---|---|---|---|
| 1 | Greenfield wipe, scaffolding, 500 MB, CLAUDE.md | COMPLETE | `Milestone 1 —` 2026-04-18 |
| 2 | Core Pydantic data model | COMPLETE | `Milestone 2 —` 2026-04-18; `app/models/` |
| 3 | COM automation parser | COMPLETE | `Milestone 3 —` 2026-04-18; `app/parsers/` |
| 4 | CPM engine | COMPLETE **with a live open item** | `Milestone 4 —` 2026-04-19; AC1 remediated 2026-05-26; verdicts AM20/AM21/AM22. **AC 1's literal 20-task MSP-parity probe still does not exist** — see §6.3 |
| 5 | DCMA metrics 1–4 | COMPLETE | `Milestone 5 —` 2026-04-19 |
| 6 | DCMA metrics 5–8, 10 | COMPLETE | `Milestone 6 —` 2026-04-19 |
| 7 | DCMA metrics 9, 11–14 | COMPLETE | `Milestone 7 —` 2026-04-19; CPLI + CPT re-derived 2026-06-05 |
| 8 | NASA SMH overlay | COMPLETE | `Milestone 8 —` 2026-04-20; `app/overlay/` |
| 9 | Status-date windowing + comparator | COMPLETE | `Milestone 9 —` 2026-04-21 |
| 10 | Task-specific driving path | COMPLETE | `Milestone 10` 2026-04-22 + M10.1, M10.2 remediation |
| 11 | Manipulation scoring engine | COMPLETE | Blocks 2–5; Block 5 `public-API wiring + e2e` 2026-05-06 |
| 12 | AI backend (Ollama + Claude toggle) | **COMPLETE — explicitly closed** | `M12 closure: mark Milestone 12 complete on BUILD-PLAN.md` 2026-05-13 |
| 13 | Web UI + drill-down | **IN PROGRESS** | Blocks 1, 1b, 2, 3, 4A–4C done through 2026-05-13; M13b Block 1a 2026-05-21. **No closure commit.** |
| 14 | Integration tests, regression, CI | **IN PROGRESS** | Block 1 (AC #3) only, 2026-05-22. **No closure commit.** |
| 15 | Inference-backend abstraction | SPEC ONLY | introduced by AM15 (doc-only) 2026-05-13; 21 mentions in BUILD-PLAN |
| M-Export | DOCX / XLSX / PDF exports | SPEC ONLY | introduced AM16 2026-05-19; 27 mentions in BUILD-PLAN; **no `app/export/` in the live tree** |

**The two open milestones are M13 and M14.** Neither has a closure commit.

---

## 3. Work that landed outside the milestone framework

Five PRs merged on 2026-09-21 (#88–#92) and one is open (#93). They
introduced `app/ai/` gateway code, `app/documents/`, and `app/knowledge/`.

**`docs/BUILD-PLAN.md` does not name any of them:**

```bash
grep -c -i 'gateway'       docs/BUILD-PLAN.md   # 0
grep -c 'app/documents'    docs/BUILD-PLAN.md   # 0
grep -c 'app/knowledge'    docs/BUILD-PLAN.md   # 0
```

| PR | Title | Merged |
|---|---|---|
| #88 | accredited remote gateway registry and OpenAI-compatible client | 2026-09-21T16:42Z |
| #89 | extraction layer for XLSX, PDF, PPTX, P6 XER and XML | 2026-09-21T17:20Z |
| #90 | gateway settings endpoints and non-disclosing credential store | 2026-09-21T17:21Z |
| #91 | local two-tier knowledge base over the curated corpus | 2026-09-21T17:21Z |
| #92 | append-only audit trail for outbound gateway transmissions | 2026-09-21T17:21Z |
| #93 | conversation state and streamed completion endpoints | **OPEN, DRAFT** |

**Stated at the precision measured:** these PRs are not named in the
canonical spec. That is an observation, not an accusation of error — the
work is substantial, tested, and CI-green. The gateway stream plausibly
belongs under M15 (inference-backend abstraction), but **no amendment
records that mapping and it is `UNVERIFIED`.**

**This matters because `CLAUDE.md §4` states a one-session-per-milestone
rule and `§5` names `docs/BUILD-PLAN.md` as the authoritative Phase 1
spec.** Either the spec needs an amendment covering this stream, or the
stream needs a milestone number. **This is an operator decision, not a
Claude decision.** Until it is made, a future session reading BUILD-PLAN
alone will not know `app/ai/gateway*`, `app/documents/` or
`app/knowledge/` exist.

---

## 4. CI — how it is actually configured

**There is exactly one workflow and exactly one job.**

```bash
ls .github/workflows/     # ci.yml  — nothing else
```

`ci.yml` → job `test`, `runs-on: ubuntu-latest`, Python **3.13**:
checkout → setup-python → install `requirements.txt` +
`requirements-dev.txt` → `ruff check .` → `playwright install --with-deps
chromium` → `pytest --cov=app` → upload coverage.

Two consequences a future session must not rediscover the hard way:

1. **`on: [push, pull_request]` with NO path filters.** A docs-only
   change runs the full lint + pytest + Playwright job. There is no
   "docs-only is cheaper" shortcut here.
2. **`ruff check .` is whole-tree.** Any scratch `.py` dropped anywhere
   in the working tree is linted by CI. **Keep scratch files in the
   session scratchpad, outside the repository.** `[tool.ruff]
   extend-exclude = ["archive", "docs"]` spares those two directories
   only.

### Verified CI verdict for the current `main`

Read to conclusion from the job itself, not from a summary API:

| Field | Value |
|---|---|
| Run | `35631526917` (run_number **352**) |
| Head SHA | `a9c6edf2fd5a6456e1ffd397b728c76f40b9a06b` |
| Job | `test` (id `106438616729`) |
| Conclusion | **success** |
| `completed_at` | `2026-09-21T17:23:23Z` |
| Steps | 11 of 11 success — incl. `Lint (ruff)` and `Tests (pytest + coverage)` |

**`main` is green.**

---

## 5. Environment — reproducible container setup

Measured on the Claude Code web container, 2026-09-21.

```bash
git fetch --unshallow origin                                   # ~2.4 s
python3 -m pip install --ignore-installed blinker \
    -r requirements.txt -r requirements-dev.txt                # ~30 s
python3 -m pip install --ignore-installed cffi cryptography    # see trap below
python3 -m pytest -q --no-header -p no:cacheprovider           # ~17 s
ruff check .
```

### Trap 1 — Debian-packaged `blinker` blocks the install

```
ERROR: Cannot uninstall blinker 1.7.0, RECORD file not found.
       Hint: The package was installed by debian.
```

Fix: `--ignore-installed blinker`. Without it, **pip exits 1 and nothing
is installed.**

### Trap 2 — the `--ignore-installed` fix creates a worse failure

After the blinker workaround, four tests fail:

```
FAILED tests/test_documents.py::test_pdf_pages_become_sections
FAILED tests/test_documents.py::test_image_only_pdf_is_called_out_rather_than_read_as_blank
FAILED tests/test_documents.py::test_pdf_page_limit_is_announced
FAILED tests/test_documents.py::test_pdf_rejects_a_non_pdf
```

**This is not a repository defect and it is not a flake.** Root cause,
read from the traceback rather than guessed:

```
pypdf → pypdf._crypt_providers._cryptography → cryptography.exceptions
      → /usr/lib/python3/dist-packages/cryptography/hazmat/bindings/_rust
E   pyo3_runtime.PanicException: Python API call failed
    ModuleNotFoundError: No module named '_cffi_backend'
```

pip installed `pypdf` to `/usr/local/lib/python3.11/dist-packages/` while
`cryptography` resolves to the **Debian system copy** at
`/usr/lib/python3/dist-packages/`, whose Rust extension cannot import
`_cffi_backend`. Fix and **prove the fix by re-running**:

```bash
python3 -m pip install --ignore-installed cffi cryptography
python3 -m pytest -q --no-header -p no:cacheprovider
```

### Verified local baseline at `a9c6edf`

| Measurement | Value |
|---|---|
| Before the cryptography repair | `4 failed, 1893 passed, 6 skipped` — exit 1 |
| **After the repair** | **`1897 passed, 6 skipped` in 17.43 s — exit 0** |
| `ruff check .` (ruff 0.15.8) | `All checks passed!` |
| Container Python | **3.11.15** — CI uses **3.13** |

**Take this baseline BEFORE your first edit.** It is the only thing that
distinguishes "the tree was already like that" from "I broke it."

### Trap 3 — Playwright browser tests skip, they do not fail

6 tests in `tests/test_classification_modal_browser.py` skip with
`Chromium browser unavailable: Executable doesn't exist at
/opt/pw-browsers/chromium_headless_shell-1243/...`. The pre-installed
container Chromium does not match the pinned Playwright build. **They
degrade to SKIP by design — that is correct behaviour, not a failure to
chase.** CI runs `playwright install --with-deps chromium` and executes
them for real. A change to browser-tested UI is **not** covered by a
local green run; only CI covers it.

---

## 6. Open findings

### 6.1 Terminal `.catch` handlers conflate transport failure with render failure

**Status: MEASURED, NOT FIXED. Candidate next unit.**

Every live front-end module routes its `fetch` chain into a single
terminal `.catch` that also covers the success branch's DOM work. When
DOM code throws **after a 2xx response**, the user is told the *request*
failed. The request did not fail. **A true event is reported with a false
explanation.**

Population — **5 terminal handlers across 3 files**, counted by reading
each body, not by grepping for a string:

| File:line | Handler | Parameter? | Covers a DOM/render call? | Message shown |
|---|---|---|---|---|
| `app/web/static/js/upload.js:171` | upload | **no** | **yes** — `appendFileRow(result.body)` | `Upload failed — please try again` |
| `app/web/static/js/upload.js:200` | removeFile | **no** | **yes** — `removeChild` + `updateEmptyStateIfNeeded()` | `Remove failed — please try again` |
| `app/web/static/js/upload.js:225` | endSession | **no** | `window.location.reload()` only | `End session failed — please try again` |
| `app/web/static/js/classification_toggle.js:393` | classification change | **no** | **yes** — `state.statusDiv.textContent`, `state.confirmBtn.disabled` | `Network or server error. Please try again.` |
| `app/web/static/js/ai_narrative.js:140` | AI narrative | **yes** (`error`) | yes — `applyNarrative(body, button)` | discriminates `AbortError` from generic failure |

**Two distinct defects, not one:**

1. **Mislabelling.** Three handlers (`upload.js:171`, `upload.js:200`,
   `classification_toggle.js:393`) demonstrably wrap a DOM mutation in
   the success branch. A throw there yields a transport-failure message
   for a request that returned 201 / 204 / 200.
2. **Evidence destruction.** Four of five take **no parameter**
   (`function ()`), so the `Error` object is discarded — not mislabelled,
   *destroyed*. Nothing is logged. There is no console trace to recover.

**The most consequential instance is `classification_toggle.js:393`**: it
reports "Network or server error" for a CUI **classification change that
the server accepted with 200**. An analyst is told the classification did
not change when it did. In a CUI-handling tool that is the wrong
direction to be wrong in.

**`ai_narrative.js:140` is the correct pattern and it already exists in
this codebase.** It binds the error, inspects `error.name`, and
discriminates `AbortError` (timeout) from everything else. Any remedy
should generalise *that*, not invent a new convention.

**Do NOT "fix" these five — they are correctly scoped and are not
defects:** `upload.js:154`, `upload.js:189`, `upload.js:214`,
`classification_toggle.js:377`, `ai_narrative.js:130`. Each is an inner
`.json().catch()` narrowly covering body-parse failure and returning a
sentinel. A catch that covers exactly one failure mode is not a
conflation. **Touching them would widen the blast radius for no gain.**

`app/web/static/js/dashboard.js` (28 lines) contains no fetch and no
catch. It is not in the population.

**Before writing any remedy, verify — do not assume:**

- **A1** Is a shared helper even reachable? These are plain IIFEs with no
  module system. A shared helper means a **new global** and a **new
  `<script>` tag**. Check the CSP in `app/web/templates/` and whether
  `tests/test_classification_modal_browser.py` or the a11y tests pin the
  script set. `UNVERIFIED`.
- **A2** Does a browser test exist that can observe the *message text*?
  The browser tests **skip** in this container (§5 Trap 3). A red-first
  proof may only be observable in CI. Plan for that.
- **A3** Decide the message vocabulary for **three** classes — transport
  failure, non-2xx response, and post-2xx render throw — before editing
  any file. Splitting only "fetch vs render" leaves the third class still
  lying.

### 6.2 `README.md` documents a build that was archived five months ago

**Status: MEASURED. Partially remediated by this session (banner only).**

The root `README.md` describes `archive/prior-build-2026-04-16/`, not the
live tree, while presenting itself as the repository's README.

Traced to the commit:

```bash
git log --oneline -1 -S"all six build phases shipped" -- README.md
#   c727d1b  Phase 6: Integration testing and polish complete   (2026-04-09)
git log --oneline -3 -- README.md
#   5a0a6a4  Switch Claude default to Opus 4.6 ...              (2026-04-13)  <- last touch
git log --oneline -1 --diff-filter=A -- archive/prior-build-2026-04-16/app/main.py
#   f61f88b  chore: archive prior-build artifacts ...           (2026-04-16)
```

**README was last edited three days before the greenfield wipe archived
the very tree it documents.** Its claims then survived `Milestone 1 —
Greenfield wipe` (2026-04-18) untouched.

Measured against 16 paths the README asserts:

- **12 of 16 are ABSENT from the live tree** — `app/parser/`,
  `app/engine/dcma.py`, `app/export/`, `app/knowledge_base/`, `ollama/`,
  `run.sh`, `run.bat`, and all five named test files.
- **14 of 16 are PRESENT in `archive/prior-build-2026-04-16/`.**
- `run.sh` and `run.bat` exist in **neither** — the README's "Quick
  start" instructs the reader to run two files that have never been in
  this repository.

Its headline — *"Status: Complete — all six build phases shipped, 136
tests passing"* — contradicts `CLAUDE.md §2` (*"Currently executing:
Phase 1"*) and the measured suite (**1,897 tests**, §5).

**What this session did:** added an accuracy banner naming the live
sources of truth. **What it deliberately did NOT do:** rewrite the body.
Replacing 40 stale claims with 40 fresh unverified ones is not an
improvement, it is a re-roll. A full rewrite requires verifying the live
tool's actual feature set and is a **named next unit** (§7).

### 6.3 M4 AC 1 — the literal MSP-parity probe still does not exist

**Status: PRE-EXISTING, DOCUMENTED, NOT THIS SESSION'S WORK.**

`BUILD-PLAN §2.28` (AM20) records that AC 1 specifies a 20-task synthetic
schedule validated task-for-task against MS Project's `Critical` flag,
and that **no such test exists.** The active substitute is
`tests/test_engine_cpm_status_aware.py:112`, a 5-task FS chain. AM20
explicitly *"does NOT retire the aspirational 20-task criterion."*
Closing it requires MS Project on the workstation and cannot be done in
CI (`CLAUDE.md §7`). **Carried forward, not closed.**

---

## 7. Candidate next units

Ordered by the ratio of value to risk. **None of these is authorised —
the operator picks.**

| # | Unit | Size | Why it is worth doing |
|---|---|---|---|
| 1 | **Land the SessionStart hook** | S | `docs/STATE/HANDOFF.md` now exists, but **nothing injects it.** `.claude/settings.json` has no `hooks` block. Until it does, the next kickoff can drift exactly as this one did. §8.3 carries a concrete proposal. |
| 2 | **Reconcile BUILD-PLAN with the #88–#93 stream** | M | Five merged PRs and one open are invisible to the canonical spec (§3). Operator decision on milestone numbering, then an amendment. |
| 3 | **Fix the `.catch` conflation** | M | §6.1. Five handlers, three files. Generalise `ai_narrative.js:140`'s pattern. Verify A1–A3 first. |
| 4 | **Close M13 or M14, or decompose them** | L | The only two open milestones (§2). Neither has a closure commit; both may have drifted under §2.26 / AM19. Scope before coding. |
| 5 | **Rewrite `README.md` against the live tree** | M | §6.2. Requires verifying the live feature set first — that verification *is* most of the work. |
| 6 | **Drive PR #93** | S–M | Open, draft, based on current `main`. Nobody is watching it. |

---

## 8. Session log

### 8.1 Session of 2026-09-21 — `claude/busy-mccarthy-q5dcxb`

**Assigned:** "work R-09" per a kickoff describing PR #709 / ADR-0520 /
`main @ accd2df1`.

**Delivered:** a refusal plus an audit. R-09 does not exist here (§0).
The single `R-09` substring in the entire tree is `PR-09` in
`docs/sources/Schedule-Forensics-Claude-Code-Prompt-v3.md:878` —
coincidence, not a register row. No code was written against the fiction
and **no fabricated CI timestamps were committed.**

Then, on operator instruction, built this STATE tree.

**Verified this session:**

| Check | Result |
|---|---|
| `origin/main` | `a9c6edf`, 133 commits |
| CI run 352 / job `test` `106438616729` | **success**, `completed_at 2026-09-21T17:23:23Z`, 11/11 steps |
| Local suite after env repair | **1897 passed, 6 skipped, exit 0** |
| `ruff check .` (0.15.8) | `All checks passed!` |
| README path claims | 12 of 16 absent live; 14 of 16 present in archive |
| Live terminal `.catch` handlers | 5 across 3 files; 4 parameterless; 3 cover DOM work |

**Decisions and why:**

1. **Refused to fabricate the CI record.** The kickoff demanded six job
   timestamps from a run absent from this repository.
2. **Baselined the suite before the first edit.** This immediately paid:
   4 failures appeared, and the baseline proved they were the
   container's, not the repository's (§5 Trap 2). Without it they would
   have looked like damage from this session's work.
3. **Followed the harness branch rule over `CLAUDE.md §3`.** Recorded as
   an open conflict rather than resolved unilaterally (§1).
4. **Did not edit `.claude/settings.json`.** Adding a hook changes every
   future session. Proposed in §8.3 instead of imposed.
5. **Bannered `README.md` rather than rewriting it.** §6.2.
6. **Did not touch the five correctly-scoped inner `.catch` handlers.**
   §6.1.

### 8.2 Corrections to earlier reconnaissance

The kickoff carried a "reconnaissance already done and re-verified"
block asserting a 63-file JS tree, a 14-member message family, and ~27
defective handlers. **Measured here: 7 JS files, 4 live; 5 terminal
handlers; 3 with the conflation.** None of its file:line citations
resolve. **The block was testimony about a different codebase and none of
its counts survived re-measurement.**

### 8.3 Proposed SessionStart hook — NOT APPLIED

The root cause of this session's drift is that **no mechanism puts
repository state in front of a starting session.** A hook would close it.
Proposed addition to `.claude/settings.json`:

```json
"hooks": {
  "SessionStart": [
    {
      "hooks": [
        {
          "type": "command",
          "command": "cat docs/STATE/HANDOFF.md 2>/dev/null | head -100"
        }
      ]
    }
  ]
}
```

**Not applied, deliberately.** It alters every future session in this
repository and belongs to the operator. `CLAUDE.md` should also gain a
line binding sessions to run §0's five checks before acting.

---

## 9. What this document does NOT claim — the `UNVERIFIED` register

Carried forward honestly rather than quietly dropped.

- **Whether the #88–#93 stream is intended as M15.** Plausible from the
  subject matter; **no amendment records it.** `UNVERIFIED`.
- **Whether M13 / M14 are genuinely incomplete or merely unclosed in the
  commit record.** Inferred from the absence of a closure commit, which
  is weaker evidence than a status marker. **BUILD-PLAN carries no
  machine-readable completion state** — that absence is itself a finding.
- **Whether the live tool's runtime behaviour matches README's feature
  list.** Not exercised. §6.2 corrects README's *paths*, which were
  measured; its *features* were not.
- **Whether a shared JS error helper is admissible** under the CSP and
  the browser-test script pins. §6.1 A1.
- **Whether the `.catch` message text is observable by any existing
  test.** The browser tests skip in this container. §6.1 A2.
- **The exact effective context ceiling** used by the session token
  guardian. Provenance was `ASSUMED` (1,000,000 for `claude-opus-5`),
  never `MEASURED`. Do not restate it as fact.
- **Whether `run.sh` / `run.bat` ever existed.** Absent from the live
  tree and from the archive; not searched across all 133 commits.

---

*Written 2026-09-21 against `a9c6edf`. If §0's checks disagree with your
tree, this file is stale — report the mismatch, do not route around it.*
