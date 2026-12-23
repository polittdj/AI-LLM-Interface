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
git fetch --unshallow origin 2>/dev/null; git fetch --prune origin
git rev-parse origin/main                 # expect: 440ad16
git rev-list --count origin/main          # expect: 184
ls docs/STATE/                            # expect: AUDIT-2026-12-21.md, HANDOFF.md, NEXT-SESSION-PROMPT.md, READER-UNIT-DESIGN.md, designs
grep -c 'version = "0.1.0"' pyproject.toml   # expect: 1
ls app/projects/                          # expect: __init__.py, retrieval.py, store.py
ls app/reconcile/                         # expect: engine, model, products, totals, tolerance
ls app/documents/xlsx_cache.py            # expect: present; absent means the cached-blank commit has not merged
ls tests/test_xlsx_unreliable_zero.py     # expect: present; absent means the stored-zero commit has not merged
ls app/documents/mpp.py                   # expect: present; absent means the native-.mpp commits have not merged
ls app/engine/network.py                  # expect: present; absent means the inactive-task commit has not merged
ls app/engine/project_result.py           # expect: present; absent means the Project-slack commit has not merged
ls tests/test_legacy_dashboard_switch.py  # expect: present; absent means the hidden-dashboard commit has not merged
ls tests/test_fake_project_shape.py       # expect: present; absent means the stand-in-for-Project commit has not merged
ls tests/test_parsers_read_check.py       # expect: present; absent means the whole-or-refused commit has not merged
ls tests/test_parsers_calendars.py        # expect: present; absent means the calendars commit has not merged
ls tests/test_question_before_the_file_browser.py  # expect: present; absent means the commit that holds a question back during a read has not merged
ls app/chat/listening.py                  # expect: present; absent means the commit that makes the chat show that it is working has not merged
ls tests/test_stop_script_runs.py         # expect: present; absent means the commit that made Enter stop Analyst AI has not merged
ls app/engine/driving_trace.py            # expect: present; absent means the driving-path commit has not merged
```

### Two outcomes, and they are not the same — corrected 2026-09-22

**This block used to say "if any check disagrees, STOP", full stop.**
That was wrong, and it contradicted `NEXT-SESSION-PROMPT.md §0`, which
carries the carve-out this one omitted: *"Expected drift is the normal
case. This file is written inside the commit it describes, so it is
stale by one the moment that commit merges."* Two §0 sections, one
telling a session to halt on the ordinary case and the other telling it
to carry on. A session that obeyed this file literally would stop on
every single run, which is how a control stops being followed.

Read it as two outcomes instead:

* **The head moved by a commit or two, and those commits are the ones
  `§8` names.** Ordinary. Re-derive, carry on, and refresh this file
  and `NEXT-SESSION-PROMPT.md` **inside your work commit** — never as a
  separate docs-only PR.
* **Nothing matches** — SHAs do not resolve, PR numbers are off by
  hundreds, named files are absent. **STOP.** Do not adapt, do not
  invent the missing structures. Report to the operator and wait. This
  is the case the audit below describes, and it has happened.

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

### The source of that kickoff — identified 2026-09-21T20:45Z

The incident above was recorded as twelve failed identifiers and no
explanation. There is now an explanation, and it is worth more than the
list was.

**`accd2df1` resolves.** Not here — in
`polittdj/Schedule-Manipulation-Analysis-Tool-Experiment`, a separate
repository under the same owner, whose `main` is
`accd2df172b79a28b96cf4da56f7bade0e41a095`.

```bash
git ls-remote https://github.com/polittdj/Schedule-Manipulation-Analysis-Tool-Experiment refs/heads/main
#   accd2df172b79a28b96cf4da56f7bade0e41a095   refs/heads/main
```

It is definitively a different repository, not a rename of this one:

| Check | Result |
|---|---|
| This session's branch `claude/compassionate-carson-8hauc4` | **absent** there |
| `8bf8ae4`, `c15716c`, `5a27665`, `1924cb5` | **all absent** there |
| Its branch set | `claude/clever-volta-wbnx0i`, `claude/continue-previous-rsq655`, `claude/elegant-thompson-7opMM`, `claude/nasa-itar-ai-desktop-launch-scx3gz`, … — **zero overlap with ours** |
| This repository, at the same moment | resolves with `main = 8bf8ae4` and every one of our branches |

**So the kickoff was not fabricated. It was real context from a real
repository, delivered to a session working in a different one.** That
changes what this section is for. The failure mode is not "a prompt
invented a SHA"; it is **cross-contamination between two of the owner's
repositories**, which is far more likely to recur and cannot be
detected by asking whether a claim sounds plausible — the claims were
all true somewhere.

**PR #709, ADR-0520, version 1.0.284, the 63-file JavaScript tree, the
eight-check CI matrix and `R-09` are presumed to belong to that
repository.** That is inference from the `accd2df` match, not
measurement; nothing in that tree was read, and this session was
explicitly kept out of it. **Do not go looking.** If a future kickoff
names those identifiers again, the correct response is unchanged —
falsify against *this* tree, then report — but you can now also name
where the context probably came from.

**The lesson this file encodes: an authoritative-sounding kickoff is a
claim, not a fact. Falsify it first. Five commands.** And the corollary
this section adds: **a claim that fails here may still be true
elsewhere. "Wrong repository" is a likelier explanation than
"hallucination," and it is the one that reproduces.**

---

## 1. Measured repository state

Measured 2026-09-22 (second session of that day). Commands shown are
the ones that produced each value.

| Fact | Value | Command |
|---|---|---|
| Repository | `polittdj/AI-Schedule-Analysis-Solutions` | `git remote -v` |
| Default branch head | `f1fc890` | `git rev-parse origin/main` |
| Commits on `main` | 147 | `git rev-list --count origin/main` |
| Package version | `0.1.0` | `pyproject.toml` |
| Python package root | `app/` (**not** `src/`) | `ls` |
| Test root | `tests/` flat + `tests/contracts/` | `pyproject.toml` `testpaths = ["tests"]` |
| Live JavaScript files | 5 | `ls app/web/static/js/` |
| Archived JavaScript files | 3 (under `archive/`) | `find archive -name '*.js'` |
| Remote branches | 9 | `git branch -r` |
| Highest PR number | 106 (all merged) | `list_pull_requests state=all` |

`main @ 5198576` is `feat(projects): project workspace UI, and gate the
send path on it (#100)`, merged 2026-09-22T02:21:09Z. The commit before
it, `2029fc3`, is #99 (storage + HTTP surface), merged
2026-09-21T23:00:44Z. Each merge staled the then-current revision of
this file by exactly one — the ordinary case §0 names, twice in a row.

### The clone arrives shallow

`git rev-parse --is-shallow-repository` returns `true` on a fresh
container. **Unshallow before trusting any history query** — a
`git log` or `git cat-file` on a shallow clone can report a commit
absent when it is merely unfetched. Measured cost: **2.4 s**.

```bash
git fetch --unshallow origin
git fetch --prune origin && git remote set-head origin -a
```

### Branch naming — RESOLVED by operator ruling, 2026-09-21

`CLAUDE.md §3` formerly mandated `claude/session-NN-{scope}-YYYY-MM-DD`
and instructed sessions to **override the harness**. The harness
designates its own branch name and forbids pushing anywhere else, so
every session was caught between a convention and a hard constraint.

**Operator ruling: the harness wins.** `CLAUDE.md §3` was amended in the
same commit as this line. The preferred names remain advisory; a session
on a harness-designated name records the deviation in its PR body and
proceeds rather than stopping to raise the conflict. The 2026-09-21
`.catch` session ran on `claude/compassionate-carson-8hauc4` under the
amended rule. **This is no longer an open item.**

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
| 15 | Inference-backend abstraction | **SPEC ONLY — but now the filing home for the #88–#93 stream** | introduced by AM15 (doc-only) 2026-05-13. **AM23 (§2.31, 2026-09-21) assigns PRs #88–#93 to it per operator ruling, and states in terms that this discharges none of its acceptance criteria.** Measured at that time: `InferenceBackend` **0 occurrences** in the tree, `Protocol`/`@runtime_checkable`/`backend_id` **0** in `app/ai/`, `llamacpp_client.py` absent. The stream extended `AIClient`, an ABC introduced by `962f89c` that predates M15 entirely. **Do not read "the stream folds under M15" as "M15 is done."** |
| M-Export | DOCX / XLSX / PDF exports | SPEC ONLY | introduced AM16 2026-05-19; 27 mentions in BUILD-PLAN; ~~no `app/export/` in the live tree~~ **Corrected 2026-12-21:** `app/export/` has existed since #113 and exports chat conversations; the forensic report this row specifies is unbuilt, 24 of 31 criteria not done (`AUDIT-2026-12-21.md §3.4`) |

**The two open milestones are M13 and M14.** Neither has a closure commit.
**Not to be closed or worked since 2026-12-22**: both specify the schedule
dashboard, which the operator switched off that day (`§8.1ar`,
`BUILD-PLAN.md §2.35`).

**Audited criterion by criterion on 2026-12-21: `AUDIT-2026-12-21.md §3`.**
This map calls M1, M4, M5, M8, M11 and M12 complete without their open
criteria, and M15 and M-Export are further from done than one row can
say. Where this map and the audit disagree, the audit was measured later.

---

## 3. Work that landed outside the milestone framework

Six PRs merged on 2026-09-21 (#88–#93). They introduced `app/ai/`
gateway code, `app/documents/`, `app/knowledge/` and `app/chat/`.

**`docs/BUILD-PLAN.md` does not name any of them:**

```bash
grep -c -i 'gateway'       docs/BUILD-PLAN.md   # 0
grep -c 'app/documents'    docs/BUILD-PLAN.md   # 0
grep -c 'app/knowledge'    docs/BUILD-PLAN.md   # 0
grep -c 'app/chat'         docs/BUILD-PLAN.md   # 0   (re-measured 2026-09-21)
```

| PR | Title | Merged |
|---|---|---|
| #88 | accredited remote gateway registry and OpenAI-compatible client | 2026-09-21T16:42Z |
| #89 | extraction layer for XLSX, PDF, PPTX, P6 XER and XML | 2026-09-21T17:20Z |
| #90 | gateway settings endpoints and non-disclosing credential store | 2026-09-21T17:21Z |
| #91 | local two-tier knowledge base over the curated corpus | 2026-09-21T17:21Z |
| #92 | append-only audit trail for outbound gateway transmissions | 2026-09-21T17:21Z |
| #93 | analyst chat — conversations, attachments, streaming, UI shell | 2026-09-21T18:52Z |
| #94 | durable handoff tree + README staleness banner | 2026-09-21T18:52Z |

**Stated at the precision measured:** these PRs are not named in the
canonical spec. That is an observation, not an accusation of error — the
work is substantial, tested, and CI-green. The gateway stream plausibly
belongs under M15 (inference-backend abstraction), but **no amendment
records that mapping and it is `UNVERIFIED`.**

**This matters because `CLAUDE.md §4` states a one-session-per-milestone
rule and `§5` names `docs/BUILD-PLAN.md` as the authoritative Phase 1
spec.**

**RESOLVED AND WRITTEN, 2026-09-21.** Operator ruling: the #88–#93
stream folds under **M15** (inference-backend abstraction). **The
amendment now exists** — `docs/BUILD-PLAN.md §2.31, Amendment AM23` —
and the spec names all four directories it previously did not:

```bash
grep -c -i 'gateway'    docs/BUILD-PLAN.md   # 5   (was 0)
grep -c 'app/documents' docs/BUILD-PLAN.md   # 2   (was 0)
grep -c 'app/knowledge' docs/BUILD-PLAN.md   # 2   (was 0)
grep -c 'app/chat'      docs/BUILD-PLAN.md   # 2   (was 0)
```

**Three things AM23 records that matter more than the filing itself:**

1. **The ruling discharges no M15 acceptance criterion.** Measured:
   `InferenceBackend` appears **0 times** in `app/` or `tests/` — it
   exists only in the spec. `Protocol`, `@runtime_checkable` and
   `backend_id` are **0** in `app/ai/`. `llamacpp_client.py` is absent.
   The stream subclassed `AIClient`, an ABC from commit `962f89c`
   ("Phase 3: AI Integration Layer complete") which **predates AM15's
   introduction of M15 entirely** — it is the interface M15 proposed to
   formalize, not the formalization. **M15 remains unimplemented.**
2. **The fit is uneven and AM23 says so.** #88/#90/#92 (gateway,
   credentials, egress audit) sit comfortably under an inference-backend
   heading. #93 (chat) is an application surface over it. **#89
   (document extraction) and #91 (BM25 retrieval) do not fit at all** —
   they are a context-assembly layer, filed here because the operator
   assigned the stream as a unit. A later decomposition should move
   those two first.
3. **`CLAUDE.md §4` is now exceeded by construction.** Six PRs from at
   least two sessions sit under one milestone; §4 names a milestone
   exceeding two sessions as a decomposition candidate at plan-review.
   M15 is one. AM23 makes that visible and deliberately does not settle
   it.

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
| Run | `35653025332` (run_number **372**) |
| Head SHA | `72eafccc4272fec700c16d118cea9ca11535b191` |
| Job | `test` (id `106509762299`) |
| Conclusion | **success** |
| `completed_at` | `2026-09-21T20:47:07Z` |
| Steps | 11 of 11 success — incl. `Lint (ruff)` and `Tests (pytest + coverage)` |

Superseded: run `35641262139` (**362**), job `106470859107`, head
`1924cb5`, success at `2026-09-21T18:54:16Z`; before that run
`35631526917` (**352**), job `106438616729`, head `a9c6edf`.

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

### The two traps below are now handled automatically

`.claude/hooks/session-start.sh` runs both `pip` commands on every web
session (see §8.3, now applied). **Read this section anyway** — when the
hook's install fails it says so in the session context and points here,
and you need to recognise Trap 2's signature rather than read four PDF
failures as damage you caused.

### Verified local baseline at `b4eef8d`

| Measurement | Value |
|---|---|
| **Pristine tree at `b4eef8d`** | **`2136 passed, 0 skipped` — exit 0** |
| With §8.1m on the branch | `2149 passed, 0 skipped` |
| Earlier: `5198576` | `2117 passed, 0 skipped` |
| Earlier: `2029fc3` | `2063 passed, 0 skipped` |
| Earlier: `72eafcc` | `2006 passed, 0 skipped` |
| Earlier: `8bf8ae4` | `1994 passed, 6 skipped` |
| Earlier: `5a27665` | `1983 passed, 6 skipped` |
| Earlier: `1924cb5` | `1950 passed, 6 skipped` |

**The skip count reaching zero is the notable line.** Every earlier row
carries six skipped browser tests that had never run in this container.
See §5 Trap 3.
| `ruff check .` | `All checks passed!` |
| Container Python | **3.11.15** — CI uses **3.13** |

Superseded baseline at `a9c6edf`: `4 failed, 1893 passed` before the
cryptography repair; `1897 passed, 6 skipped` after it. The count moved
to 1950 because PR #93 added `tests/test_chat.py` and
`tests/test_chat_view.py`. **Re-baseline on the tree you are handed —
do not carry a number forward from this file.**

**Take this baseline BEFORE your first edit.** It is the only thing that
distinguishes "the tree was already like that" from "I broke it."

### Trap 3 — SOLVED 2026-09-21: browser tests now run locally

**Previously:** six tests in `tests/test_classification_modal_browser.py`
skipped with `Chromium browser unavailable`, and that was recorded here
as correct behaviour to leave alone. It was not correct, it was merely
understood — and it meant **no test in this repository had ever observed
the front end at runtime.**

**Root cause, measured:** Playwright `1.63.0` pins Chromium build
**1243**; the container ships build **1194** at `/opt/pw-browsers/`.
`pw.chromium.launch()` therefore raises and the fixture skipped.
`python -m playwright install chromium` does **not** fix it here — the
download is blocked, and the environment's own notes say not to run it.

**Fix:** the shared `playwright_browser` fixture in `tests/conftest.py`
tries the pinned build first and falls back to
`executable_path="/opt/pw-browsers/chromium"`. In CI the first launch
succeeds, so nothing changes there. Locally the fallback launches
Chromium `141.0.7390.37` and **all twelve browser tests run**: the six
that had always skipped, plus the six added by the runtime-coverage
unit. It still skips — rather than erroring — when neither can launch,
so an environment with no browser at all runs the rest of the suite.

**Consequence for you:** a change to browser-tested UI *is* now covered
by a local run. That was not true before 2026-09-21.

## 6. Open findings

### 6.1 Terminal error handling — FIXED 2026-09-21

**Status: FIXED** on `claude/compassionate-carson-8hauc4`, base `1924cb5`.
Previously recorded here as MEASURED, NOT FIXED. What follows is kept as
the record of what was wrong and what the remedy actually had to account
for, because two things in the original write-up were not right.

**What was wrong.** Every live front-end module routed its `fetch` chain
into one terminal `.catch` that also covered the success branch's DOM
work, so a throw *after* a 2xx told the analyst the *request* failed.
Population: 5 terminal handlers across 3 files; 3 demonstrably wrapped a
DOM mutation in the success branch; 4 took no parameter, destroying the
`Error` rather than mislabelling it. The most consequential,
`classification_toggle.js`, reported "Network or server error" for a CUI
classification change the server accepted with **200**.

**Correction 1 — the prescribed model was itself defective.** This
section previously said *"`ai_narrative.js:140` is the correct pattern …
any remedy should generalise that."* It is correct on **evidence
handling** — it binds the error and discriminates `AbortError`. It is
**not** correct on the transport-versus-render split: a throw inside
`applyNarrative()` after a 200 landed in the same terminal handler and
was reported as "AI narrative request failed." Generalising it as
written would have propagated the primary defect to all five handlers.
The table in the original write-up recorded this accurately; the prose
around it overstated. The remedy generalised its error-binding
discipline and **added** the phase split it lacked.

**Correction 2 — the population was measured before PR #93.**
`app/web/static/js/chat.js` (513 lines, merged in #93) contributed zero
`.catch` handlers and was therefore absent from the count, which is why
the count of five survived re-census unchanged. It nonetheless carried
the same family of defect in a different shape: three bare
`await fetch(...)` with no `try`/`catch`, no terminal handler up the
chain, and no global `unhandledrejection` handler anywhere in the tree.
In `send()` the composer was disabled *before* the fetch, while the
`finally` that re-enables it guarded only the stream read loop — never
entered when the fetch itself rejects. A dropped connection therefore
rendered the analyst's message, showed **no error at all**, and left the
composer dead until the page was reloaded. `refreshRail()` destructured
only `body`, so a null body yielded an empty conversation list and
**blanked the rail** — on screen, indistinguishable from the analyst's
conversations having been deleted.

**The CUI constraint on the remedy.** The obvious fix for the destroyed
`Error` is `console.error(error)`. That is not permitted here.
`cui-compliance-constraints §2d` allows logging error *classes* and
forbids logging field values, because console output is copied into
enterprise observability stacks, shared in screenshots, and retained
beyond the analyst's session. An `Error`'s `message` and `stack` are
unbounded and can carry an uploaded schedule's filename, a fragment of
an extracted document, or a model reply. **Only `error.name` is
emitted.** Every call is funnelled through one `reportFailure` shim per
file so the rule stays checkable, and a contract test asserts the
`Error` object, `.message` and `.stack` never reach the console. The
trace is thinner than the original finding wanted. That is the correct
side to err on in this tool.

**A1 / A2 / A3 — resolved, with the measurements.**

- **A1 (is a shared helper reachable?) — YES, and deliberately not used.**
  There is no CSP anywhere in `app/` or `tests/`; `base.html:32` carries
  `{% block scripts %}`; no test pins an exhaustive script set — the
  three that touch script tags assert *presence*. A shared helper was
  therefore admissible but would have cost three template edits, three
  new `<script>` tags, a new global in an IIFE-only codebase, and a
  load-order hazard against `classification_toggle.js`'s `defer`. §6.1
  asked for the *pattern* to be generalised, and a pattern generalises
  without a shared file. Applied in place instead; the shim is duplicated
  per file, which is the accepted cost.
- **A2 (can any test observe the message text?) — NO, and that is now
  fixed.** Zero tests asserted any of these strings. The proof is direct:
  every terminal handler in the tree was rewritten and the suite went
  from 1950 passed to 1950 passed, unchanged. `tests/test_js_terminal_error_handling.py`
  adds 33 source-level contract tests in the established house style
  (`_code_only`, read the source, assert the implementation), of which
  **24 fail against the pre-fix tree** — verified by reverting the JS and
  re-running.
  **Runtime coverage now exists** — `tests/test_error_message_browser.py`,
  added 2026-09-21. Six Playwright tests drive a real Chromium and
  intercept the request with `page.route`: `abort()` for transport,
  `fulfill(500)` for non-2xx, and `fulfill(2xx)` with a DOM primitive
  made to throw for the post-success class. **All six fail against the
  pre-fix tree**, verified by checking the JavaScript out at `1924cb5`
  and re-running, and the failure output is the defect stated in the
  browser's own words: all three classification classes produced the
  identical string `"Network or server error. Please try again."`,
  including the 200 where the change had actually succeeded. The
  `chat.js` case fails by *timeout* rather than assertion — no error
  turn ever appears, which is the silent wedge.

  The injections are surgical by design rather than by luck.
  `upload.js`'s success path ends in `appendChild` while its error path
  writes `textContent` only, so breaking `appendChild` breaks exactly
  the render and leaves the message able to display.
  `classification_toggle.js` calls `window.setTimeout` after its success
  branch's DOM write and never from its catch, so breaking `setTimeout`
  lands in the post-success branch without disturbing the branch under
  test. **If you change either success path, check that its injection
  still lands where it is supposed to.**
- **A3 (message vocabulary) — three classes, distinct words.**
  *transport*: "could not reach the server" — nothing happened.
  *non-2xx*: the server answered and refused, reported with its status.
  *post-success render*: the server did the work and the page failed to
  redraw — "…completed on the server, but this page could not be
  updated. Reload…". The classification message names the direction
  explicitly: "The classification WAS changed on the server."

**A3 caught one more instance than the original finding listed.** The
`5xx` branch in `classification_toggle.js` — inside the `.then`, not a
terminal handler — also read "Network or server error. Please try
again." for a response the server demonstrably sent. §6.1's own A3 warned
that "splitting only fetch vs render leaves the third class still
lying"; this was that. It now reports the status and states the change
did not happen.

**The five inner `.json().catch()` handlers were not touched**, per the
original instruction. A contract test now asserts both populations — 6
parameterless inner handlers and 5 error-binding terminal ones — so a
later session cannot "fix" the half that was already correct. (Six, not
five: one was added deliberately, so that a 200 with an unparseable body
is classified as a bad response rather than as a post-success render
fault — reloading cannot help when the server is the thing emitting
garbage.)

**Still open, and deliberately not done here:** `refreshRail()` now
declines to blank the rail on a failed refresh, but there is no visible
notice surface for that case — the rail simply does not update, and the
failure reaches only the console. Adding one means new markup in
`chat.html` and belongs to a UI unit, not to an error-handling unit.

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

### 6.4 The session classification is no longer the only one — OPEN items

Fixed 2026-09-22 (§8.1i): the chat send path now gates on
:func:`app.ai.router.effective_classification`, the most restrictive of
the session's marking and the selected workspace's. Three things around
it are **not** closed, and none is a defect introduced by that change —
each was made visible by it.

1. **`chat.html`'s classification select offers `cui` and
   `unclassified` only.** `app/projects/store.py` allows `itar`. So a
   workspace can be marked ITAR and a session cannot, and the only way
   ITAR reaches the gate is by escalation from a workspace. That is
   safe — `resolve_gateway` refuses every endpoint not accredited for
   it, and `approved_gateways.json`'s only ITAR entry is inert — but it
   means **an analyst cannot mark a session ITAR directly.** Whether
   they should be able to is an operator decision, not a Claude one.

2. **Escalation is reported to the browser and enforced on the
   server.** `PUT /chat/conversations/<id>/project` returns
   `effective_classification` and the badge repaints from it, but that
   value is advisory. The gate recomputes server-side on every send. A
   client that ignores the field changes nothing about what is
   permitted; a client that *believes* it and is stale shows the wrong
   badge, which is a display defect and not a disclosure. Stated here
   so nobody later reads the JSON field as the control.

3. **Nothing gates the *upload* path on the workspace's
   classification.** Adding a document to a workspace is local
   extraction with no egress, so there is nothing to gate today. If a
   remote extraction service is ever added, `POST
   /projects/<id>/documents` becomes an egress point and must gate the
   same way. Recorded now because the absence of a gate there currently
   looks like an oversight and is not one.

### 6.5 "Any document" is seven extensions — OPEN, operator direction given

**Operator statement, 2026-09-22:** *"This tool is not focused on
schedules. I want to be able to analyze any documents that I drag and
drop into the tool or into a project document repository in the tool
for reference."*

Recorded rather than acted on, per the rule in
`NEXT-SESSION-PROMPT.md §3`: only the drag-and-drop unit was
authorised. The measured gap:

| Claim | Measured |
|---|---|
| "any documents" | **seven extensions**: `.pdf` `.pptx` `.xlsx` `.xlsm` `.xer` `.xml` `.pmxml`, from the `extensions` tuple on each extractor in `app/documents/` |
| Word documents | **not supported.** No `.docx` extractor, and `python-docx` is not in `requirements.txt` |
| Plain text / Markdown / CSV | **not supported.** No extractor, though none needs a dependency |
| "drag and drop" | **built 2026-09-22, §8.1j** — both surfaces |

**The blocker is not the file types, it is a provenance claim.**
`chat.html`'s empty state reads *"Figures are computed by the engine,
not by the model. Anything the model states that the engine did not
compute is marked as model-derived."* That is true of a schedule —
there is a CPM engine behind it. There is no engine behind a contract
or a memo, so the sentence becomes false the moment the input widens,
and it is a claim about auditability in a tool whose entire value is
auditability. **Widening the accepted formats without making that
claim conditional ships a false provenance guarantee.** The same
applies to `SYSTEM_PROMPT` in `app/routes/chat.py`, which instructs the
model in schedule terms.

**The CUI posture needs no change.** "CUI by default" defaults
restrictive, so an arbitrary dropped document is already treated as
controlled. Noted so a future session does not invent a compliance
objection here; there isn't one.

**Spec conflict to resolve before, not after.** `CLAUDE.md §1` records
the brand as ScheduleForensics LLC and `docs/BUILD-PLAN.md` is
milestone-for-milestone a schedule tool. Generalising the product
without amending both leaves the canonical spec contradicting the
thing it specifies. Operator decision.

### 6.6 Every local backend answered from the last message alone — FIXED 2026-09-22

**The worst defect found in this codebase to date, and it was invisible
because the answers looked plausible.**

`app/routes/chat.py` dispatched on `hasattr(client, "chat")` and fell
back to `generate(user_message.content)`. Measured:

| Client | `.chat()` | What it actually received |
|---|---|---|
| `GatewayClient` | yes | the full wire |
| `OllamaClient` | **no** | the latest user message, alone |
| `ClaudeClient` | **no** | the latest user message, alone |

So on **both local paths** — and `cui-compliance-constraints §2b` makes
Ollama the default for all CUI work — the system prompt, the attached
documents, the selected project workspace and the entire transcript were
computed by `build_wire_messages` and then **thrown away**. The model
answered from one sentence and returned something readable. Nothing
raised. Nothing logged.

**The project workspace shipped in #100 was therefore non-functional on
the only backend a CUI session can legally reach**, from the moment it
merged until this fix.

**Why the suite certified it.**
`tests/test_project_workspace.py::test_workspace_text_reaches_the_model_as_cited_context`
monkeypatches `select_client` with a stub defining `chat`. The stub took
the branch the real local clients could not, so the test proved the wire
was *assembled* correctly — never that any real backend receives it.
**A fake standing in for the thing under test cannot be less capable
than the thing under test, and this one was more.** That is the general
lesson; it is not specific to this route.

**Fix.** `chat()` is now part of the `AIClient` contract
(`app/ai/base.py`) with a default that flattens the role-tagged wire
into a labelled prompt and calls `generate()`. A backend may override it
for a native role-aware endpoint; a backend that does not still receives
everything. The `hasattr` probe is deleted — the route calls
`client.chat(wire)` unconditionally. A capability probe that silently
degrades is the wrong shape for that decision.

`tests/test_ai_chat_contract.py` asserts it against the **real client
classes**, stubbing only `generate` — the one method that opens a
socket. Mutation-tested: restoring the `hasattr` dispatch and removing
`chat` from the contract fails five of its eight tests, including the
end-to-end one.

### 6.7 The NASA FAST/LUNA gateway — inert, and possibly not a real endpoint

**Operator direction, 2026-09-22:** *"I don't want the tool to use
Ollama at all honestly. I want to access the list of models that are
available via the NASA API and gateway."*

**The model-listing feature already exists and is not the problem.**
`POST /ai-settings/test` runs the gate in full, then calls
`GatewayClient.list_models()` → `GET /v1/models`, and returns the list
that populates the Model dropdown. The repeated 409s the operator saw
are that feature declining to run, not its absence.

**What blocks it** is three fields on the `nasa-fast-luna` entry in
`app/ai/approved_gateways.json`: `ato_reference` and
`approving_authority` are both `UNVERIFIED`, and
`accreditation_expires` is `null`. `accreditation_problems()` reports
all three at once by design. **These are the operator's to supply and
must never be filled in by a session** — the file's own comment says
shipping an entry does not accredit it.

**RESOLVED 2026-09-22 — the endpoint is real.** The operator supplied a
screenshot of **POLARIS² BUILD 1.0.283** running on `127.0.0.1:8321`,
whose AI Settings page states that `https://proxy.fast.luna.nasa.gov`
*"is reachable and serving its approved model catalog"* and shows that
catalog populated: `claude-opus-5-itar`, `claude-sonnet-4.5-thinking-itar`,
`gpt-5.6-sol-itar`, `gemini-3.1-flash-image-itar` and some twenty more,
every one ITAR-suffixed. That is measurement, not inference, and it
retires the question this paragraph used to ask.

**It also closes `§0`.** `POLARIS²` and `version 1.0.284` sit on this
repository's do-not-re-chase list because a 2026-09-21 kickoff named
them and they were measured absent here. `§0` inferred they belonged to
`Schedule-Manipulation-Analysis-Tool-Experiment` and said plainly that
this was *"inference from the `accd2df` match, not measurement."*
**The operator has now shown POLARIS² running on their own machine at
build 1.0.283 — one behind the 1.0.284 the kickoff named.** The
cross-contamination theory is confirmed by direct observation. Nothing
was hallucinated; context from one of the owner's repositories reached
a session working in another. The standing instruction is unchanged:
**do not go looking in that repository.** A screenshot the operator
chose to share is not licence to read the tree.

**What POLARIS² does differently, and the ruling it produced.**
POLARIS² reaches the same endpoint with the same ITAR data on the same
laptop, gated on operator attestation plus an append-only transaction
log — no ATO recorded in a registry. This tool additionally required
`ato_reference`, `approving_authority` and `accreditation_expires`, and
the result was a tool that could not reach any model at all while the
operator used a different one of their own for the same work.

**Operator ruling 2026-09-22: match POLARIS² — attestation plus log.**
See `§6.8` for the condition that made it safe to apply, and
`app.ai.gateway_registry.ApprovedGateway.advisory_problems` for the
reasoning in the code. What still halts is unchanged and is not
paperwork: a classification the entry does not claim, a malformed
expiry, and an expiry that has lapsed. No attestation can cure those —
an analyst cannot assert an endpoint into covering a classification its
own registry entry excludes.

**Ollama was left in place.** The operator said they do not want to
*use* it; removing it would change the `§2b` compliance default, which
is a separate decision. It remains the no-gateway fallback. Its model
name is still hardcoded to `schedule-analyst` with no override
(`§7` row 5d), which is why the local path 404s on a stock install —
the operator's daemon holds eight models and none carries that name.

### 6.8 The audit trail had no caller — FIXED 2026-09-22

**The condition on §6.7's ruling, and it was not a formality.** The
operator traded the registry's ATO halt for "attestation plus an
append-only log". Measured at the moment of that decision:

| Claimed control | Reality |
|---|---|
| `EgressLog.attach_sink` writes JSONL | exists; **zero callers in `app/`** |
| `record_refusal` — *"the most interesting line in the file"* | exported; **never called** |
| `GatewayClient` records transmissions | only when passed `egress=`; **`router.py` passed nothing** |

So `app/ai/egress_log.py` — append-only, content-free by construction,
extensively tested — **was never reached by any code path.** The tool
logged nothing, and what it would have logged died with the process.

Downgrading the ATO halt without wiring this would have removed a hard
control and replaced it with a module that does not run. The log was
therefore wired **first**, and the gate loosened second:

* `egress_log_path()` resolves `EGRESS_LOG_PATH`, defaulting to a folder of
  the user's (`§8.1ax`; under the system temp directory until 2026-12-23),
  and never inside the repository so the trail cannot
  be committed. Per `CLAUDE.md §1` the operator's chosen path must be
  outside OneDrive: the records hold no content, but a synced trail
  still replicates evidence of CUI activity to cloud storage.
* `default_log()` attaches that sink on first use. An unwritable
  location does not prevent startup, and `sink_paths()` reports empty
  so a surface can say the trail is memory-only rather than imply it
  survives.
* `select_client` records every refusal — at the gate, not at the call
  sites, because a trail depending on each caller has gaps exactly
  where somebody was in a hurry — and threads the context into
  `GatewayClient` so successes are recorded too.
* `/ai-settings/test` records its own refusals and carries a context.

`tests/test_ai_egress_wiring.py` covers it, and one test there exists
because of `§6.6`: every other test in the file hands `select_client` a
context it built itself, which proves the gate records *when given one*
and says nothing about whether the application ever gives it one.
`test_the_chat_route_supplies_a_context_not_just_the_gate` goes through
the real route with nothing substituted. Mutation-tested — delete the
route's `egress=` argument and that test alone fails.

---

## 7. Candidate next units

Ordered by the ratio of value to risk. **None of these is authorised —
the operator picks.**

**Superseded as a queue on 2026-12-22.** The operator said what the tool
is for and switched the schedule dashboard off, `§8.1ar`. Rows 1 and 5
(closing or decomposing M13, M14 and M15) are not candidates unless the
operator asks, and none of the others is the current focus.

| # | Unit | Size | Why it is worth doing |
|---|---|---|---|
| 1 | **Close M13 or M14, or decompose them** | L | The only two open milestones with no closure commit (§2). Both may have drifted under §2.26 / AM19. Scope before coding. Now arguably joined by M15 as a decomposition candidate — see AM23 §2.31 and §3. |
| 2 | ~~Rewrite `README.md` against the live tree~~ | — | **DONE 2026-09-22, §8.1o.** Rewritten around the general document-analysis interface per the operator's repositioning; the archived build's documentation moved to `archive/prior-build-2026-04-16/README.md` rather than deleted, since the archive had no README of its own and those 324 lines were the only record of it. Two claims inherited from the old body were measured false and removed: Word/Excel/PDF report export does not exist in this tree, and `.mpp` is not readable as a chat attachment. Original row: | §6.2. **Partly relieved 2026-09-21:** a `Start here` section now sits above the banner with the working launcher command, the live document formats and the `/chat` entry point, so a reader is no longer sent to `run.sh`/`run.bat`. The stale *body* is still the archived build's documentation and still needs the rewrite. Cheaper than it was: the browser suite runs locally, so the feature set can be exercised rather than inferred. |
| 3 | **A visible notice when the conversation rail cannot refresh** | S | §6.1, last paragraph. `refreshRail()` no longer blanks the rail on failure, but the analyst sees nothing; the failure reaches only the console. Needs markup in `chat.html`; a browser test for it is now straightforward. |
| 4 | **Runtime coverage for the remaining handlers** | S | §6.1 A2. `removeFile`, `endSession`, `ai_narrative.js` (including its `AbortError` branch) and `chat.js` upload still have source assertions only. Pattern established in `tests/test_error_message_browser.py`; these are additions, not design. |
| 5 | **Decide whether M15 should be decomposed** | M | AM23 §2.31 raises it and deliberately leaves it open. #89 and #91 are the natural candidates to move to a retrieval/context milestone. **Operator decision at plan review, not a Claude decision.** |
| 5b | **`.docx` / `.txt` / `.md` / `.csv` extractors** | S | §6.5. The operator's "any documents" ask, and the highest value per unit of effort in this table. `.docx` needs `python-docx`; the other three need nothing. **Pair it with the copy fix below or it ships a false provenance claim.** |
| 5c | **Make the provenance claim conditional** | S | §6.5. The empty state and `SYSTEM_PROMPT` promise engine-computed figures. True for a schedule, false for a memo. Must land with or before 5b. |
| 5d | **Make the local model reachable** | S | `router.py:188` calls `OllamaClient()` with no arguments, so the model is hardcoded to `schedule-analyst` (`ollama_client.py:19`) — a Phase 2 custom Modelfile — with no environment or config override anywhere. `CUI_SAFE_MODE = True` closes the Claude path. **The gateway path is NOT shut, and this row said it was** — corrected 2026-09-22, §8.1o. The `nasa-fast-luna` ATO has been advisory since the ruling in §6.7; `resolve_gateway` accepts that entry for `cui` *and* `itar` on attestation alone, measured. Only the settings panel claimed otherwise, and that was a defect in the panel. So two routes are shut on a stock install, not three, and the open one needs the operator's key rather than any code. |

| 6 | ~~Project workspace — the UI~~ | — | **DONE 2026-09-22, §8.1i.** Selector, add/remove document controls, BM25 retrieval through a new `TrustTier.PROJECT`, and the workspace joined to the existing prompt budget. The part that was not on the original card: the classification gate had to be fixed first — see §8.1i, and §6.4 for what is still open around it. |
| 6b | ~~Persistent project workspace — storage~~ | — | **DONE 2026-09-21.** Kept here for the reasoning, which still binds: | The ask: Claude-desktop-style projects that hold reference documents across sessions. The obstacle is not effort, it is posture. `cui-compliance-constraints §2a/§2c` is why chat attachments are extracted and their bytes deleted *in the same request*, and why conversations are memory-only: a persisted transcript is a CUI file that outlives the session, lands in a backup, and may sync to OneDrive. Building persistence is a **compliance decision, not a feature**, and it needs designing against `CLAUDE.md §1`'s CUI working directory held outside OneDrive, with the classification gate and `app/ai/egress_log.py` intact. Scope it as a milestone; do not bolt it onto the chat store. |
| 7 | **A branded `.ico` for the desktop shortcut** | XS | `scripts/Install-DesktopShortcut.ps1` sets `IconLocation` to a stock `shell32.dll` index. One line, one asset. |

**Retired:** *Reconcile BUILD-PLAN with the #88–#93 stream* — done
2026-09-21, AM23 §2.31. *Desktop launcher* — done 2026-09-21,
`scripts/*.ps1` + `docs/DESKTOP-INSTALL.md`. *Runtime coverage for the terminal handlers* —
done, §6.1 A2. *Land the SessionStart hook* — applied, §8.3. *Fix the
`.catch` conflation* — done, §6.1. *Let the hook install the Playwright
browser* — moot, §5 Trap 3. *Drive PR #93* — merged as `1694afd`.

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

### 8.1b Session of 2026-09-21 — `claude/compassionate-carson-8hauc4`

**Assigned:** the operator picked candidate unit 3, the terminal
error-handling family, after being shown that `chat.js` had extended it.

**Delivered:** §6.1 fixed across four files, plus 33 contract tests.

**Verified this session:**

| Check | Result |
|---|---|
| `origin/main` | `1924cb5`, 135 commits — §0 disagreed with the then-current file, as the kickoff predicted |
| CI run 362 / job `test` `106470859107` | **success**, `completed_at 2026-09-21T18:54:16Z`, 11/11 steps |
| Pristine local baseline at `1924cb5` | **1950 passed, 6 skipped, exit 0** |
| After this unit | **1983 passed, 6 skipped, exit 0**; `ruff check .` clean |
| `.catch` re-census | 10 handlers / 3 files: 5 terminal, 5 inner — §6.1's count survived unchanged |
| `chat.js` contribution to that count | **zero** `.catch`; 3 unguarded `await fetch`; no `unhandledrejection` handler in the tree |
| BUILD-PLAN greps | `gateway` 0, `app/documents` 0, `app/knowledge` 0, `app/chat` 0 — independently re-measured |
| CSP in `app/` or `tests/` | **none** (an earlier grep's apparent hits were `MetricsProvider` matching `csP` case-insensitively) |
| Tests asserting any handler message string | **zero**, before this session |

**Decisions and why:**

1. **Refused §6.1's own prescribed remedy as written.** Logging the
   `Error` would breach `cui-compliance-constraints §2d`. Only
   `error.name` is emitted. A prescribed remedy is a claim too.
2. **Corrected the register rather than inheriting it.**
   `ai_narrative.js:140` was named as the pattern to generalise; it
   carries the primary defect itself. §6.1, Correction 1.
3. **Declined the shared helper A1 asked about.** Admissible, but three
   template edits and a load-order hazard buy nothing a per-file shim
   does not. Duplication accepted and recorded.
4. **Fixed the `5xx` message** in `classification_toggle.js` although it
   sits outside the terminal-handler population, because A3 explicitly
   required all three classes to stop lying.
5. **Did not touch `docs/BUILD-PLAN.md`** despite holding the operator's
   M15 ruling. That amendment is unit 2's commit. §3.
6. **Did not apply the SessionStart hook.** Operator ruled it a separate
   unit. `.claude/settings.json` is unchanged.
7. **Added a `node --check` gate.** `ruff` does not lint JavaScript, so a
   syntax error in these files would pass local `pytest` *and*
   `ruff check .` and surface only at CI's Playwright step.

**Honest limits:** these are *source* contract tests. They prove the
handlers are shaped correctly; they do **not** prove a browser renders
the right words — and nothing else proves it either. The existing
browser tests never submit the form, so CI does not close this gap.
Stated plainly because an earlier draft of this section claimed CI
covered it, which was wrong.

### 8.1c Session of 2026-09-21 — SessionStart hook

Same session as §8.1b, second unit, after #95 merged.

**Delivered:** `.claude/hooks/session-start.sh` + a `hooks` block in
`.claude/settings.json`. Details and the three design corrections are in
§8.3.

**Verified this session:**

| Check | Result |
|---|---|
| `origin/main` | `5a27665`, 136 commits |
| CI run 366 / job `test` `106487354403` | **success**, `completed_at 2026-09-21T19:42:16Z`, 11/11 steps |
| Baseline before the first edit | **1983 passed, 6 skipped, exit 0**; `ruff` clean |
| Hook, `CLAUDE_CODE_REMOTE=true` | exit 0; 61 lines stdout, 160 lines stderr |
| `pip` noise leaked into stdout | **0 lines** (53 lines of it correctly in stderr) |
| Hook, variable removed / set to `false` | exit 0, **0 bytes** stdout — guard holds |
| Post-install canary: `tests/test_documents.py -k pdf` | 5 passed — Trap 2 is genuinely fixed by the hook |
| `SessionStart` stdout → context | **verified against the hooks documentation**, not assumed |

**Decisions and why:**

1. **Widened the unit beyond §8.3's proposal, and said so rather than
   doing it quietly.** The proposal was a `cat` of a document. The
   `session-start-hook` skill's prescribed purpose is dependency
   installation, and this repository has two documented `pip` traps
   that every session was working around by hand. Both jobs share one
   hook.
2. **Sent installer output to stderr.** A consequence of verifying that
   `SessionStart` stdout is injected as context — otherwise every
   session would begin with 53 lines of `pip` chatter in its window.
3. **Printed the measured head above the document's claim.** §0 goes
   stale one commit after every merge; this makes that visible instead
   of dangerous.
4. **Kept it synchronous.** Async starts the session before
   dependencies land, which is the failure the hook exists to prevent.
5. **Recorded impulse-merge incident #4 in `CLAUDE.md §7`** and
   replaced the failed procedural mitigation with branch protection,
   per operator ruling. Repository settings are not something a session
   can change; the operator applies it in the GitHub UI.

**Correction to this session's own earlier claim:** §8.3 previously
implied `head -100` was already broken. Measured: it still lands on §0
today. It is a latent hazard, not a current defect, and the range match
is a robustness improvement.

### 8.1d Session of 2026-09-21 — runtime coverage

Same session, third unit. The operator delegated the choice; this was
picked over the BUILD-PLAN amendment because it closes a hole in code
already merged rather than adding new surface, and because two PRs had
by then merged with no reviewer but Claude.

**Delivered:** `tests/test_error_message_browser.py` (6 runtime tests)
and a shared `playwright_browser` fixture in `tests/conftest.py` that
made the browser suite runnable locally for the first time.

**Verified this session:**

| Check | Result |
|---|---|
| `origin/main` | `8bf8ae4`, 137 commits |
| CI run 369 / job `test` `106499643979` | **success**, `completed_at 2026-09-21T20:17:14Z`, 11/11 |
| Baseline before first edit | **1994 passed, 6 skipped, exit 0** |
| After this unit | **2006 passed, 0 skipped, exit 0** |
| New tests against the pre-fix JS (`1924cb5`) | **6 of 6 fail** |
| Pre-existing browser tests, local | **skip → 6 passed** |
| Chromium fallback | `141.0.7390.37` via `/opt/pw-browsers/chromium` |
| `main` branch protection | **`"protected": false`** — not enabled |

**Decisions and why:**

1. **Fixed the browser fixture before writing browser tests.** Shipping
   Playwright tests that had never been executed would have repeated the
   exact failure this unit exists to correct. The fallback was proven by
   making the six pre-existing tests pass locally *before* anything new
   was written on top of it.
2. **Chose injections that leave the error path working.** A test that
   breaks the thing it is trying to observe proves nothing.
3. **Did not migrate `live_server` to `conftest.py`.** It is duplicated
   between the two browser modules. That is ~40 lines of scaffolding
   against a refactor of a passing module that mutates `Config` globals;
   the duplication is the cheaper risk and is recorded rather than
   hidden.
4. **Recorded impulse-merge incident #5** and measured that branch
   protection is still absent. PR #96 — the pull request that recorded
   incident #4 and prescribed the remedy — was itself merged five
   seconds after being marked ready.

**Corrections to earlier claims in this file:**

- §5 Trap 3 said the browser skips were "correct behaviour, not a
  failure to chase." That was wrong in substance: the skips were a
  toolchain mismatch with a one-line fix, and accepting them is why
  nothing here had ever run the front end. Trap 3 is now a solved
  problem, not a constraint.
- §7 previously listed "let the hook install the Playwright browser" as
  a candidate. The download is blocked in this container and the
  environment's notes forbid attempting it. Measured, then retired.

### 8.1e Repository name churn, 2026-09-21

Recorded because PR and CI links from this session render under a name
that no longer resolves, and a future reader will otherwise think they
are broken.

Between roughly `20:25Z` and `20:35Z` this repository carried the name
`polittdj/AI-LLM-Interface`. Measured at the time: PR #97's creation
returned an `AI-LLM-Interface` URL, `list_pull_requests` against the old
name returned that `full_name` via GitHub's rename redirect, and a
direct call to the new name was refused because this session's allowlist
holds the original. **The permanent links on PRs #95–#97 and their CI
check runs still render under that name.** They work; the URL is
historical, not wrong.

By `20:45Z` `AI-LLM-Interface` no longer resolved, and
`AI-Schedule-Analysis-Solutions` resolved directly with `main = 8bf8ae4`
and every branch intact. **The canonical name in `CLAUDE.md §1` was
therefore left unchanged — it is accurate.** Operator ruling: leave it.

Unrelated to that churn, and not a rename of anything:
`polittdj/Schedule-Manipulation-Analysis-Tool-Experiment` is a separate
repository. See §0.

### 8.1f Session of 2026-09-21 — BUILD-PLAN reconciliation (AM23)

Same session, fourth unit.

**Delivered:** `docs/BUILD-PLAN.md §2.31` (Amendment AM23) plus a
cross-reference on AM15 §2.25, and the §0 identification of the foreign
kickoff's source repository.

**Verified this session:**

| Check | Result |
|---|---|
| `origin/main` | `72eafcc`, 138 commits |
| CI run 372 / job `test` `106509762299` | **success**, `completed_at 2026-09-21T20:47:07Z`, 11/11 |
| Baseline before first edit | **2006 passed, 0 skipped, exit 0** |
| `InferenceBackend` in `app/` or `tests/` | **0 occurrences** |
| `Protocol` / `runtime_checkable` / `backend_id` in `app/ai/` | **0 / 0 / 0** |
| `app/ai/llamacpp_client.py` | absent |
| `AIClient` introduced by | `962f89c` — predates AM15 |
| BUILD-PLAN greps after AM23 | gateway 5, `app/documents` 2, `app/knowledge` 2, `app/chat` 2 (all were 0) |
| `accd2df1` | resolves in `polittdj/Schedule-Manipulation-Analysis-Tool-Experiment` |

**Decisions and why:**

1. **Recorded the ruling without letting it imply completion.** The
   operator assigned the stream to M15. The obvious failure mode is a
   later session reading that as "M15 shipped." AM23's third clause is
   the measurement that forecloses it.
2. **Stated the scope fit honestly rather than tidily.** #89 and #91 do
   not belong under an inference-backend heading by any reading of
   M15's own items (a)–(i). Filing them there is the operator's call;
   pretending it was an architectural judgement would have been a lie
   the spec then carries forward.
3. **Paired the docs-only STATE records with real spec work.** The §0
   discovery and the name-churn note could not ship alone — a docs-only
   PR is a repo rule violation. AM23 is the unit they ride with.
4. **Did not decompose M15.** `CLAUDE.md §4` makes it a candidate; §4
   also makes that a plan-review decision. Raised, not taken.

### 8.1g Session of 2026-09-21 — launcher, projects, and two self-inflicted failures

Final unit of a long session. **Read §8.1h before trusting any count in
this file.**

**Landed on `main` (`e7b3a24`, PR #98):** the Windows desktop launcher
(`scripts/*.ps1`, `docs/DESKTOP-INSTALL.md`) and AM23.

**Open in PR #99, branch `claude/compassionate-carson-8hauc4` @
`5e54844`:** project workspaces — `app/projects/store.py`,
`app/routes/projects.py`, 44 tests, the README "Start here" section, and
the `/projects/` gitignore anchor. **Suite 2063 passed locally; CI on
that head was still running when the session ended and was NOT read to
conclusion. Do not record it as green — read the job.**

**Two failures worth more than the features:**

1. **An unanchored `.gitignore` pattern hid the source package.**
   `projects/` matches a directory of that name at *any* depth, so it
   excluded `app/projects/`. `git add -A` skipped it silently, `git
   status` showed nothing, the local suite stayed green, and two commits
   shipped tests importing a module that was never committed. CI died in
   **24 seconds** — far too fast to have run the suite, which is the
   tell: a sub-30-second failure died in *collection*, not in a test.
   Anchored to `/projects/`. **Two commit messages in the history claim
   passing suites that were true of the working tree and false of the
   commit.**
2. **A scoped `git diff` was treated as complete.** Recovering from the
   #98 squash, the files to carry forward were chosen from a diff
   limited to named paths. `app/__init__.py` was not among those paths,
   so the blueprint registration was dropped and twelve route tests
   failed `404 == 201`. **Diff the whole tree, not a subset you chose.**

Both are the same error: trusting a local view instead of the shipped
artifact. The remedy now used before any claim:

```bash
git ls-tree -r --name-only HEAD | grep '^app/'   # what is actually committed
git archive HEAD | tar -x -C /tmp/check          # boot what CI will get
```

**PR #98 squash-merged mid-flight** and captured only its first two
commits. That is why #99 exists and why its base is `e7b3a24`. A squash
merge takes a snapshot, not a branch — if a PR merges while you are
still pushing to it, verify what landed rather than assuming the branch
did.

### 8.1i Session of 2026-09-22 — the project workspace UI

Branch `claude/project-workspace-ui-ut12x9` (harness-designated;
`CLAUDE.md §3` deviation recorded in the PR body). Unit confirmed with
the operator before the first edit, together with three design rulings
taken at the same time — most-restrictive classification wins, add
`TrustTier.PROJECT`, hold the selection per conversation.

**Baseline before editing:** `2063 passed, 0 skipped` — exit 0, 25.85 s,
at `main @ 2029fc3`. **After:** `2117 passed, 0 skipped` — exit 0, run
twice. `ruff check .` clean, `node --check` clean on all five live
scripts.

**What shipped.** A project bar in `chat.html` (selector, New, add
document, document strip with per-document removal, escalation notice);
`app/projects/retrieval.py`; `TrustTier.PROJECT` plus `chunk_plain_text`
in `app/knowledge/corpus.py`; a `tiers=` override and a per-tier marker
map in `app/knowledge/index.py`; `project_id` and a
`project_context_provider` on `Conversation`;
`effective_classification` in `app/ai/router.py`; and
`PUT /chat/conversations/<id>/project`.

**The finding that changed the unit.** Building the card as written
would have opened a CUI export. `app/routes/chat.py` gated on the
browser session's classification alone. A workspace carries its own.
Session `unclassified` + a gateway accredited only for `unclassified` +
a workspace marked `cui` or `itar` = controlled text transmitted under
an unclassified authorization, with nothing raised and nothing logged.
`app/projects/store.py`'s own docstring already *claimed* the gate saw
one answer for the whole workspace; it did not, and the claim only
became false when something finally sent a workspace. Guarded by
`tests/test_project_workspace.py::test_a_cui_workspace_escalates_an_unclassified_session`.

**Four traps, each found by measurement rather than reasoning.** They
are recorded because each looked like working code:

* **A `KnowledgeBase` holding only project chunks returns `[]` from a
  default `search()`.** The default tier is curated. No error, no
  warning — an empty list indistinguishable from a workspace with no
  matches. The whole retrieval path would have shipped returning
  nothing. Hence the explicit `tiers=` argument and
  `test_default_search_cannot_see_the_project_tier`, which asserts the
  default really is blind so the argument cannot be "simplified" away.
* **`to_prompt_context` labelled everything outside the curated tier
  "unreviewed, may be superseded".** True of a transcript, false of a
  claimant's exhibit. A marker map replaced the conditional.
* **`LIVE_SCRIPTS` in `tests/test_js_terminal_error_handling.py` is a
  hardcoded tuple, not a glob.** A new `projects.js` would have skipped
  the `node --check` gate entirely — a JS syntax error passing `ruff`
  and the whole Python suite and failing only at CI's Playwright step.
  Avoided by extending `chat.js` rather than adding a file, which also
  reuses `api()` and `reportFailure()`. **If a future session adds a JS
  file, add it to that tuple in the same commit.**
* **`.badge-itar` did not exist in `chat.css`.** The session select
  could never produce ITAR, so the value could never reach the badge.
  A workspace can, so the most restrictive marking in the tool would
  have rendered unstyled.

**A fifth trap, in the tests rather than the tree, and the one worth
carrying forward.** `tests/test_project_workspace_browser.py` passed in
isolation and failed one test in the full suite. `page.select_option`
sets `select.value` **synchronously**, so waiting on that value proves
nothing — it is already correct before the change handler has sent
anything. The test then navigated, cancelling the in-flight PUT. It had
been winning that race and lost it under load. **A wait that passes
before the work starts is not a wait.** The fix waits on the response
and the repaint it drives. Related: `wait_for_selector` defaults to
`state="visible"`, and an `<option>` in a closed `<select>` is never
visible — the obvious call times out for thirty seconds against a
correctly populated selector and reads exactly like a broken feature.

**Budget.** A workspace joins the existing attachment budget rather
than extending it: attachments are costed first, the workspace is
offered the remainder, and below `MIN_PROJECT_CONTEXT_CHARS` (2,000) it
is declared omitted rather than rendered as a misleading fragment.
Claim order is deliberately not emit order — the workspace is emitted
*before* the attachments, because a model weights what sits nearest the
question and the attachment is the subject while the workspace is
background.

### 8.1j Session of 2026-09-22 (second) — drag and drop, and a test that was theatre

Branch `claude/project-workspace-ui-ut12x9`, restarted from
`origin/main` after #100 was squash-merged. Baseline before the first
edit: **`2117 passed, 0 skipped`, exit 0** at `5198576`. After:
**`2128 passed, 0 skipped`**, exit 0. `ruff` clean, `node --check`
clean on all five live scripts.

**Shipped:** file drop onto the transcript column (attaches to the
conversation) and onto the project bar (adds to the workspace), plus a
window-level guard, in `app/web/static/js/chat.js` and `chat.css`.

**The guard is the substance, not the drop zones.** A file dropped on
a page that does not handle it makes the browser navigate to that file.
Conversations here are memory-only and never written to disk, so
navigating away destroys the transcript: a drop twenty pixels off
target would silently delete the analyst's work and present as a crash.
The default is refused on `window` for file drags, and the two zones
opt back in.

**A test that passes before the code exists is not a test.** The first
version of `test_a_missed_drop_does_not_navigate_away` dropped a file
off-zone and asserted `page.url` was unchanged. It passed. It also
passed with the guard **deleted** — measured, by deleting it. A
synthetic event dispatched through `dispatchEvent` is untrusted, and
Chromium does not run the navigation default for untrusted events, so
the hazard could not occur in the harness at all. The test asserted a
browser behaviour that the harness cannot produce, and would have
shipped as a green guarantee of nothing.

Replaced with an assertion on `event.defaultPrevented`, which does
depend on the guard, plus a negative control proving a *text* drag is
left alone — without which the test would pass equally against a guard
that cancelled every drag on the page. **Both were mutation-tested:**
deleting the guard fails the two file-drag cases; widening it to cancel
everything fails the two text cases; restoring passes all eleven.

**Carry this forward.** This is the same defect class as §8.1i's
`select_option` race, one level up: there the wait passed before the
work started, here the assertion passed before the code existed. On
anything asserting that something is *prevented*, *blocked* or *does
not happen*, break the mechanism on purpose and watch the test go red
before believing it. A green test is evidence only once you have seen
it able to fail.

**Also recorded here, not acted on:** the operator stated during this
session that **the tool is not focused on schedules** and should
analyse any dropped document, with a project repository for reference
material. Only the drag-and-drop unit was authorised and built. See
§6.5 for the measured gap between that statement and the tree.

### 8.1k Impulse-merge incident #6 — PR #100, 2026-09-22

Recorded here because `CLAUDE.md §7` keeps the count and this file
keeps the evidence. **PR #100 was opened as a draft at `02:14:47Z`,
went green at `02:16:32Z`, was marked ready for review at `02:21:02Z`
and was merged at `02:21:09Z`. Seven seconds.** No human review. The
Codex reviewer posted *"You have reached your Codex usage limits for
code reviews"* at `02:21:06Z` — three seconds before the merge, and
for the third consecutive time after #95 and #96.

Two things make this one worth more than a tally mark:

* **The Codex quota exhaustion is now the steady state, not bad luck.**
  Three for three. On this repository "ready for review" means *no
  review will occur* unless a person performs one.
* **PR #100's own body reported incident #5 and the unapplied branch
  protection, and it was merged in seven seconds anyway.** The remedy
  has been written down since 2026-09-21 and measured absent twice.
  A written control that nobody applies is not a weaker control than a
  technical one, it is not a control at all, and the count going to six
  is the evidence.

The work itself was green before the merge, so nothing broken landed.
That is luck, not process, and it should not be read as mitigation.

### 8.1l Session of 2026-09-22 — the prompt every local backend never saw

Same branch, same session as §8.1j. Baseline at the time of this unit:
`2128 passed, 0 skipped`. After: **`2136 passed, 0 skipped`**, exit 0,
`ruff` clean, `node --check` clean.

Found while diagnosing "it still doesn't work" on the operator's
workstation, which is the only reason it was found at all: **every
local backend was answering from the latest user message alone.** Full
account in §6.6. The short version is that `hasattr(client, "chat")`
degraded silently, `GatewayClient` was the only client defining `chat`,
and the project workspace shipped in #100 was dead on the default CUI
backend from the moment it merged.

**Three lessons, and the third is the one that generalises.**

1. *A capability probe that silently degrades is the wrong shape.* If
   the fallback is worse, make it the contract's default so it cannot
   be reached by accident.
2. *`ruff` found the smoking gun.* Deleting the branch made
   `user_message` unused — the binding existed solely to feed the
   degraded path. An unused-variable warning was the only automated
   signal this defect ever produced.
3. **A fake cannot be more capable than the thing it stands in for.**
   The test asserting workspace text reaches the model passed because
   its stub defined `chat` and the real clients did not. It proved the
   wire was assembled, never that anything receives it. When a test
   substitutes the component whose behaviour is the subject of the
   assertion, it is testing the substitute. Stub the *transport* — the
   method that opens a socket — and let the real class run.

This is the third instance in two sessions of the same family: §8.1i's
wait that passed before the work started, §8.1j's assertion that passed
before the code existed, and now a stub that passed because it was
better than production. **Mutation-test anything load-bearing.** It
cost about ninety seconds each time and caught two of the three.

### 8.1m Session of 2026-09-22 — the gateway ruling, and the log it was traded for

Same branch and session as §8.1j/§8.1l. Baseline `2117` at `5198576`;
after all three units **`2149 passed, 0 skipped`**, exit 0, `ruff`
clean, `node --check` clean.

**§0 is closed by observation.** The operator screenshotted POLARIS²
build 1.0.283 running on their own machine. POLARIS² and version
1.0.284 were on the do-not-re-chase list as identifiers measured absent
here; §0 could only infer they belonged to the other repository. They
do. See §6.7. **Do not read that repository** — a screenshot the
operator chose to share is not licence to clone the tree.

**The ruling.** Registry paperwork (`ato_reference`,
`approving_authority`, missing expiry) downgraded from halt to
advisory; attestation plus the audit trail now gates. What still halts:
an unclaimed classification, a malformed expiry, a lapsed one. §6.7.

**The condition.** There was no audit trail. `egress_log.py` had no
caller anywhere in the application — §6.8. It was wired first and the
gate loosened second, in that order, because the alternative was
trading a hard control for a module that does not run.

**Six tests asserted the old contract and failed.** They were
**rewritten, not removed**, each re-expressing its guarantee against
the new contract. Two are worth naming:
`test_router_does_not_fall_back_to_ollama_when_the_gateway_is_rejected`
and `test_connection_test_runs_the_full_gate_before_any_request` both
relied on the shipped entry's UNVERIFIED paperwork to produce their
refusal. Left alone they would have **kept passing while exercising
nothing** — the no-fallback and no-bypass guarantees would have
silently stopped being tested. Both now trigger on a blocking reason (a
classification the entry does not claim), and each gained a positive
counterpart asserting the ruling itself.

**That is a fourth instance of one family**, after §8.1i's wait that
passed before the work started, §8.1j's assertion that passed before
the code existed, and §8.1l's stub that was better than production.
Here: **a test that keeps passing after the condition it depended on is
gone.** When a contract changes, the tests that go red are the
fortunate ones. The dangerous ones are those that stay green.

### 8.1n Impulse-merge incident #7 — PR #101, and what six seconds cost

**Marked ready `04:16:20Z`, merged `04:16:26Z`.** Codex reported its
quota exhausted at `04:16:25Z` — one second before the merge, and the
fourth consecutive time across #95, #96, #100 and #101.

**What distinguishes this one is not the risk, it is the waste.** The
merged head (`007b150`) was green and `main` stayed green, so nothing
broke. But a third commit was in flight. The merge took the PR at
whatever head it held, closed the branch under a session still working
on it, and the gateway/egress work — about fifteen minutes of output —
was left orphaned on a branch whose pull request no longer existed. It
had to be replayed onto the new base and reopened as a separate PR.

The mechanical lesson, which is the useful part: **a squash merge takes
the head at that instant, not the head you last looked at.** The
session recovered it correctly, per the harness rule for a
already-merged branch — restart from `origin/main`, keep the unmerged
commit, cherry-pick rather than rebase (a rebase would have tried to
replay two commits already squashed into the base). Nothing was lost.
It simply did not need to happen.

Also recorded: the session initially misread this as a merge performed
*before CI ran on the head commit*, because the PR's check runs pointed
at `007b150` while a workflow run for `78bebc0` existed with a later
timestamp. Reading the Actions timeline properly showed run 395
(`78bebc0`, `04:28:06Z`) was created **after** the merge — the push
came after, not the CI. **The check-run list was right and the first
reading of it was wrong;** verifying against the workflow timeline
rather than the PR's check summary is what corrected it.

### 8.1o Session of 2026-09-22 — the panel that refused on the engine's behalf

Branch `claude/project-workspace-ui-hr2wm2`, from `main @ 9d8c040`.
Baseline before the first edit: **2149 passed, 0 skipped, exit 0**.
After: **2158 passed**.

**The kickoff named a unit that had already shipped.** It described
`main @ 2029fc3` / 140 commits and asked for the project workspace UI,
warning that it was "stale by one merge". It was stale by three: #100
(the UI itself), #101 and #102 had all merged. Every bullet of the
assignment — selector, document controls, the workspace joined to the
existing prompt budget, BM25 retrieval — was already in `5198576`, and
`NEXT-SESSION-PROMPT.md` already listed the unit under *Retired*. A
sibling session on `claude/project-workspace-ui-ut12x9` had built it
about two hours earlier; the branch this session was handed had never
carried a PR. **Two sessions were dispatched for one unit.** The §0
falsification caught it in under a minute, which is the whole argument
for §0.

The operator then redirected: a browser interface to the NASA-approved
models, Excel and PDF analysis, and Claude-desktop-style project
libraries — with an explicit "stop trying to make this just like
Polaris."

**Measured against the tree, all four already existed.** `/chat` boots
and answers 200; `chat.html` has had a gateway selector, model select,
attestation checkbox, API-key field and Save / Test / Forget since
before this session; `app/documents/` reads `.xlsx`, `.xlsm` and
`.pdf`; #100 shipped the project library. The compliance machinery the
operator wanted out of the way was not what stood between them and a
model. **One boolean was.**

#### The defect: `usable_for_classification`

`GET /ai-settings` reported the only shipped gateway as
`"usable_for_classification": false`, and the panel rendered
*"NASA FAST/LUNA … — not usable for cui"* over a warning block reading
*"This endpoint cannot receive cui content"*. Measured against the
engine at the same moment:

```
resolve_gateway('cui',  'nasa-fast-luna', operator_attested=True, …) -> OK
resolve_gateway('itar', 'nasa-fast-luna', operator_attested=True, …) -> OK
```

`_describe()` computed both the boolean and the problem list from
`accreditation_problems()`, which is blocking **plus** advisory. The
ruling in §6.7 made the paperwork advisory in the registry and the
router on 2026-09-22; this surface was not moved with it. The panel was
refusing on behalf of an engine that had stopped refusing.

The fix splits the payload: `problems` is now `blocking_problems()`
alone — registry evidence no attestation can override — and a new
`advisories` field carries the paperwork, rendered in a calm style
rather than the warning one. Attestation and credential state were
already reported separately and are untouched. **`router.py` was not
modified**: the routing decision and the egress log are exactly as #102
left them. This was a display defect and the fix stayed inside the
display.

#### The worse defect, found by the end-to-end test

The operator also asked for proof that Excel and PDF analysis works,
so a PDF was driven through a workspace into a prompt for the first
time. Before this session, `grep -i pdf` over
`test_project_workspace.py`, `test_projects_routes.py` and
`test_projects_store.py` returned **nothing**: the extractor was
unit-tested and the workspace path was tested with `.xlsx`, and the
join had never been crossed.

The new test failed on its first run, and not for the reason expected.
The PDF extracted correctly. Retrieval dropped it:

```
doc: "delay narrative for window three"
query "what delayed?"    ->     0 chars retrieved
query "delay narrative"  ->   412 chars retrieved

doc: "the contractor delayed the pour"
query "delay" MISS · "delays" MISS · "delaying" MISS · "delayed" HIT
```

**BM25 here is unstemmed, and the behaviour is format-agnostic** —
`.xlsx` and `.pdf` are identical. A missed match is a defensible
retrieval result. What followed it was not: `build_wire_messages`
handled a budget-starved workspace by *declaring* the omission, and
handled a provider returning `""` by falling through to nothing at all.
The analyst selected a workspace, watched it stay selected, and was
answered without it, with no line anywhere saying so. Two adjacent
branches, one honest — which is how the silent one was spotted.

`conversation.py` now declares the empty retrieval in the same idiom as
the starvation case, and says explicitly that a lexical miss is not
evidence the workspace is irrelevant.

**What is NOT fixed, and is the next unit: the ranking.** Adding
stemming is a retrieval-quality change with real design choices (which
stemmer, and whether it is worth a dependency in a CUI tree). It was
left to the operator rather than decided here. Until it lands, an
analyst asking a question phrased differently from their exhibit gets a
declaration instead of their evidence — visible now, but still a miss.

#### Verification

Every new assertion was falsified by breaking its mechanism and
watching it go red, per §8.1j:

| Broken on purpose | Result |
|---|---|
| `usable_for_classification` back to blocking+advisory | 2 route tests red |
| same, against the browser suite | 2 browser tests red |
| the new `else` in `build_wire_messages` neutered | 1 workspace test red |

`ruff check .` clean whole-tree, `node --check` clean on all five live
scripts, browser suite 11/11 with zero skips, full suite 2158 passed.

#### Second unit, same session: the README

The operator repositioned the tool mid-session — *"this is not Polaris
nor does it have anything specifically to do with scheduling analysis…
simply an interface that a user can put questions into or various file
types and have it do analysis"*, with Excel and PDF as the near focus
and `.mpp` / `.xer` wanted later.

`README.md` was rewritten around that. Three things worth recording:

* **The archived build's documentation was moved, not deleted.**
  `archive/prior-build-2026-04-16/` had **no README of its own**, so the
  324 stale lines under the root README's banner were the only record
  of that build. They now live at
  `archive/prior-build-2026-04-16/README.md`, beside the code they
  describe, under a header stating what they are and naming four claims
  that are false of the live tree.
* **Two inherited claims were measured false and removed.** The old body
  promised *"Word / Excel / PDF exports"*; `grep` for a document writer
  across `app/` returns only docstring prose about JSON serialisation
  and CUI egress — **there is no export layer in this tree**. And
  `.mpp` is *not* readable as a chat attachment or project document:
  the registry's supported set is `.pdf .pmxml .pptx .xer .xlsm .xlsx
  .xml`, and `.mpp` reaches only the `/` dashboard, via COM or MPXJ. (**Corrected 2026-12-21:** COM only. No
  MPXJ code exists in the live tree; `AUDIT-2026-12-21.md §2`.)
  The new README says both plainly.
* **The DCMA checks are in `app/metrics/`, not `app/engine/`** — one
  module per check, fourteen of them. The old README implied one engine
  did everything.

**What the README rewrite does NOT fix, and the operator was told so:**
`SYSTEM_PROMPT` in `app/routes/chat.py:58` still opens *"You are
assisting a forensic schedule analyst"* on every conversation, and the
`/chat` empty state still reads *"Ask about a schedule"* above *"Figures
are computed by the engine, not by the model."* That last sentence is
the false provenance claim §6.5 rows 5b/5c already flag: **no engine
computes anything behind a PDF or a spreadsheet.** Those are product
copy, not documentation, and changing them was not authorised in this
unit. Until they change, the README describes a general-purpose tool
whose first screen announces a schedule one.

#### For the operator, unchanged by any of this

`ato_reference` and `approving_authority` still read `UNVERIFIED` and
**were deliberately not filled in** — the tool now states plainly that
recording them strengthens the audit position without gating the
endpoint, which is the honest version. Whether
`proxy.fast.luna.nasa.gov` actually speaks the OpenAI wire format this
client emits remains **UNVERIFIED**; no live endpoint is reachable from
the container, and that is the likeliest remaining failure.

### 8.1p Impulse-merge incident #8 — PR #103, and the second orphaned commit

**Marked ready at `2026-09-22T06:34:28Z`. Merged at `06:34:34Z`. Six
seconds.** The Codex reviewer posted *"You have reached your Codex usage
limits for code reviews"* at `06:34:33Z` — **one second before the
merge**. No human review, no bot review. Five for five on quota
exhaustion across #95, #96, #100, #101 and #103.

`main` was measured `"protected": false` again the same day. Four
incidents have now occurred *after* the 2026-09-21 ruling that branch
protection would prevent them.

**Its distinguishing feature is that it is not distinguishing.** It is
`#7` repeated, in the same session, against the same failure mode §8.1n
had just finished writing up:

| | #7 (PR #101) | #8 (PR #103) |
|---|---|---|
| Ready → merged | 6 s | 6 s |
| Codex quota notice | 1 s before | 1 s before |
| Commit in flight | yes | yes |
| Work orphaned | ~15 min | one commit, `973b59d` |

A second commit — the README rewrite the operator had asked for minutes
earlier — was pushed while the PR sat in draft. The merge took the PR at
the head it happened to hold, so the squash carried the settings-panel
unit and **left the README behind**. Measured immediately after:
`app/routes/ai_settings.py` and `app/chat/conversation.py` on `main`
were byte-identical to the branch (a zero-line diff across every path
of unit 1), while `main:README.md` still opened *"# Schedule Forensics
Local Tool"* and `archive/prior-build-2026-04-16/README.md` did not
exist there at all.

Nothing broke. `main` stayed green, the merged head was the one CI had
passed, and the branch was not deleted, so the orphaned commit was
recoverable by rebasing it onto the new `main` and opening a fresh pull
request — which is this one. **The cost is a replay and a second PR, for
the second time in one session.**

**The lesson §8.1n drew is unchanged and is now load-bearing:** a
session cannot make a merge wait, so a session must not leave work
sitting on a branch whose PR could be merged out from under it. Push
each unit and get it merged, or hold the push until the unit is whole.
Do not treat "it's still a draft" as protection — **both #7 and #8 were
drafts when the work was pushed, and a draft is one click from merged.**

### 8.1q Session of 2026-09-22 — a Stop icon, and a name the operator was talked out of

Baseline `2158 passed` at `289c155`; after, **`2165 passed`**.

**The ask:** "create me a desktop icon to open and close the
application." An *open* icon already existed —
`scripts/Install-DesktopShortcut.ps1`, shipped 2026-09-21. Nothing could
stop the tool but closing the launcher window or Ctrl+C.

**Two icons, not one that toggles.** A toggle cannot show its own state.
An analyst unsure whether the tool is running clicks it and finds out by
either starting it or killing it — and killing it **discards every open
conversation**, which are memory-only by design
(`cui-compliance-constraints §2c`). A coin flip is the wrong
interaction for an irreversible action. The Stop shortcut also confirms
before acting and names what is lost.

**The dangerous one-liner this deliberately does not use:**
`Stop-Process -Name python` would kill every Python the analyst owns —
notebooks, corporate tooling, other checkouts of this repository. The
stopper resolves the port's owning process via `Get-NetTCPConnection`,
compares its executable against **this repository's own
`.venv\Scripts\python.exe`**, and refuses with an explanation if they
differ. Name matching is not identity; a second checkout of this same
repo is a different application as far as a desktop icon is concerned.

#### The naming, and the pushback

The operator's instruction was **"Call the app NASA AI."** That was
raised as a problem rather than executed.

NASA's name and initials are protected — the session's understanding is
**51 U.S.C. § 20141**, flagged to the operator as *unverified, confirm
the citation* — restricting use that suggests agency endorsement or
sponsorship. Naming a **ScheduleForensics LLC** product "NASA AI" is the
case the rule targets: it reads as *NASA's* product. The distinction
offered was between **naming** (implies endorsement, restricted) and
**describing** (*"connects to NASA-approved AI gateways"* — factual,
already in the README, unaffected).

Mitigating, and measured rather than assumed: the repository is
`"visibility": "private"`. Aggravating: the name would sit on a desktop
icon, the README, every commit and any demo — and for someone
contracting to NASA or a prime, implying endorsement is worse, not
better.

**The operator chose a neutral name.** The product is now **Analyst AI**
everywhere an analyst can see it. "Secure AI Interface" was explicitly
*not* chosen: baking an unfalsifiable security claim into a product name
is its own bad practice, in a tool sold on auditability.

Renamed: `Start-ScheduleForensics.ps1` → `Start-AnalystAI.ps1`, the new
`Stop-AnalystAI.ps1`, the installer default, both shortcut labels, the
README title and `docs/DESKTOP-INSTALL.md`. `-Remove` now also deletes
the legacy **Schedule Forensics** icon, so an analyst who installed the
old one is not left with an orphan.

**Deliberately NOT renamed, and the next small unit:** internal Python
docstrings in `app/config.py`, `app/__init__.py`, `app/models/*` and
`app/metrics/README.md` still read "Schedule Forensics". Those are
core-module edits for zero functional gain and were kept out of a
desktop-shortcut diff. No analyst sees them; the next session should
sweep them.

#### What is NOT verified

**This container has no PowerShell.** None of these three scripts was
executed or even syntax-checked — the same position
`tests/test_desktop_launcher.py` was already written for, and its
docstring says so. Seven new contract tests assert the properties whose
violation would not be obvious from reading the output: that the stopper
refuses a foreign process, never name-matches Python, warns about lost
conversations, verifies the port actually freed, and treats an
already-stopped server as success rather than a fault. **Contract tests
over script text are not an execution test.** The first real run is on
the operator's workstation.

One existing test was changed rather than worked around:
`test_installer_is_reversible` pinned the literal
`Remove-Item $linkPath`, which broke when removal became a loop over
three shortcuts — a rename, not a regression. It now asserts the
property. A contract test that fails on a refactor it should not care
about teaches the next reader to edit tests until they pass.

### 8.1r Session of 2026-09-22 — every cap removed, and the silent one

Baseline `2165 passed` at `657752c`; after, **`2188 passed`**.

**The report:** *"on some documents the entire document was not
uploaded and that is not acceptable."* A screenshot showed the message
`Sheet 'Sheet2': only the first 500 row(s) were rendered into text.`
over nine attached cost-volume workbooks, with the remote gateway
banner live — so the operator had the NASA endpoint working and was
feeding it real pricing packages.

**The warning they saw was the smallest of four cuts.** Measured:

| Cut | Where | Announced? |
|---|---|---|
| 500 rows per sheet | `xlsx.py` | yes — the message on screen |
| **64 columns per sheet** | `xlsx.py`, `row[: self._max_columns]` | **no. Silent.** |
| 500 pages / 300 slides / 200 XER rows / 200 XML elements | pdf, pptx, xer, schedule_xml | yes |
| **60,000 chars split across every attachment** | `conversation.py` | per file only |

**The fourth was doing the real damage.** `render_attachment_context`
computes `budget // len(attachments)`. With nine files that is **6,666
characters each** — roughly eighty rows of a wide sheet. Removing the
row cap alone would have changed nothing the analyst could see.

**The second was the worst.** The row cap announced itself; the column
cap did not — a bare slice, no flag, no warning. A cost workbook lays
periods across columns, so a five-year monthly spread passes 64 before
the label columns are counted. **Whole years of cost data were being
dropped with nothing on screen.** In a tool sold on auditability that
is a more serious defect than the one reported, and the operator could
not have found it from the UI.

#### What was done, and the objection that was overruled

Every extraction cap is now `None` by default across all five
extractors, and both prompt budgets are `None`. `None` means unlimited;
the parameters remain so a caller can still bound a run, and **a bound
that is set now announces itself in every case** — the column cut
included, and only when content was actually lost (trailing blank cells
are padding, and warning about them would train the analyst to ignore
the warning that matters).

**The objection put to the operator, and their answer.** Four options
were offered. The recommendation was to uncap extraction and raise the
budget to ~300–400k with a safety margin, because a model's context
window is finite and no setting changes that: under a budget an
over-long prompt is *declared*, uncapped it is *refused by the
endpoint*. **The operator chose "uncap everything, no budget limit",
with that downside written into the option they selected.** Their call,
their tool; it is recorded here rather than argued again.

**The mitigation that makes the trade survivable** is in
`app/ai/gateway_client.py`. An oversized request now produces an error
that says `THIS LOOKS LIKE AN OVERSIZED REQUEST`, names the byte count
actually sent, and names the remedy. 413 is matched outright; the
OpenAI wire format answers **400** with the reason in prose, so six
phrasings are matched too. Negative cases are asserted as hard as
positive ones — a classifier that cries "too large" at every 4xx would
send an analyst with a bad API key hunting their spreadsheets.

#### Verification

Every new assertion was falsified by restoring what it replaced:

| Broken on purpose | Result |
|---|---|
| caps back to 500 rows / 64 columns | 2 extractor tests red |
| budgets back to 60k / 40k | 2 budget tests red |
| `413` classifier returning False | 2 oversize tests red |

`ruff check .` clean whole-tree. 2188 passed, 0 skipped.

#### What this does NOT fix

**Retrieval is still unstemmed** (`§8.1o`). It was a quality issue when
it was found; it is now the load-bearing path. Uncapping means the
whole document is *stored*, and for a corpus beyond any context window
the only way to use it is to retrieve the relevant part — which is BM25
over exact tokens, so an exhibit reading "delayed" is invisible to a
question about "delay". **This should be the next unit.**

Internal Python docstrings still say "Schedule Forensics" (`§8.1q`).

### 8.1s Session of 2026-09-22 — OCR, and a stated impossibility that was not one

Baseline `2188 passed` at `f1fc890`; after, **`2193 passed`**.

**`pdf.py` said this could not be done.** Its module docstring read:
*"OCR is deliberately not attempted. Tesseract needs a system install,
[and this workstation has] no administrator rights (`CLAUDE.md §1`), so
promising OCR here would produce a feature [that does not work]."*

The reasoning was sound and the conclusion was wrong, because it
assumed OCR means Tesseract. It does not. `pypdfium2` rasterises a page
and `rapidocr-onnxruntime` reads it — both ordinary pip wheels, no
system binary, no installer, no elevation. **Measured before a line was
written**, on a PDF built from an image of text: `pypdf` returned `''`
and the OCR path returned the line.

This is worth recording as a pattern, not just a feature. A previous
session wrote down a real constraint and a conclusion drawn from it,
and the conclusion outlived the constraint. **A documented
impossibility is a claim like any other. Falsify it.**

**Everything runs in-process on the CPU.** ONNX models ship inside the
wheel. A hosted OCR service — Azure Computer Vision, Textract, Cloud
Vision — would be exactly the export `cui-compliance-constraints §2a`
forbids, which is why this is not three lines against an API.

#### The part that matters more than the recognition

**OCR output is never presented as the document's own text.** The
section label is `Page N (OCR — machine transcription)`, a warning
names every OCR'd page with the mean confidence, and it tells the
analyst to verify figures against the original.

That is not defensive boilerplate. On this project's own fixture OCR
read **`CP012` as `CPO12`** — a zero as a letter — at 0.98 confidence.
A native text layer is what the author wrote; an OCR result is a
statistical guess about pixels that misreads digits, and a model handed
one as authoritative will cite a figure nobody wrote *with a page
number attached*. In a tool sold on auditability that is worse than an
unreadable page. Both the label and the warning are asserted in tests.

Failure is contained: `_try_ocr` returns None on any exception, so a
page that was already unreadable stays reported as unreadable rather
than turning "one page is a photo" into "this PDF could not be opened".
`PdfExtractor(ocr=False)` restores the old behaviour.

#### Cost, stated because CI pays it

`onnxruntime` and the models are roughly **200 MB installed**, and
`ci.yml` has no path filters, so every pull request pays that install.
`app/documents/ocr.py` degrades gracefully when the wheels are absent
and the tests `importorskip`, so the tree still works without them —
but they are in `requirements.txt`, because the operator asked for a
working capability rather than an optional extra.

Falsified by disabling the OCR branch: three tests red.

#### The uncapping's first real casualty, and the guard added for it

**Measured from the operator's own egress log, same day:**

```
request_bytes: 348,119,854   status 413   9.1s
request_bytes: 348,119,944   status 413   7.4s
request_bytes:         635   status 200  22.7s   response 72,456
```

Twenty-nine attached workbooks and PDFs assembled to a **348 MB**
prompt. The gateway answered `413` after nine seconds of uploading a
third of a gigabyte of CUI, twice. The third line is the control: the
same session, key, model and attestation answered a 635-byte question
normally. Nothing was wrong but the size.

This is `§8.1r`'s accepted trade arriving in practice, and the session
that diagnosed it first guessed **wrong** — it theorised a hang against
`DEFAULT_GENERATE_TIMEOUT_SECONDS = 3600.0`. The log said nine seconds
and a clean 413. *The log settled it; the theory did not.*

`_refuse_if_impossible` in `app/routes/chat.py` now rejects an
impossible prompt **before transmitting anything**, with the assembled
size and the remedy, and says explicitly that the material did not
leave the machine — an analyst reading "413" has to know which side it
came from. It is a **refusal, not a truncation**: nothing is trimmed,
so the ruling that removed the budgets stands. `REQUEST_SANITY_LIMIT_BYTES=0`
disables it.

**The operator is also using the wrong surface, and that is the real
finding.** Their project read `SLS (CUI, 0 docs)` while 29 files hung
off the *conversation*. Attachments are sent whole, every time; a
project workspace searches its documents and sends only what bears on
the question. Their stated workflow — "upload documents, deep dive
them, then ask questions" — is the workspace's exact purpose. Which
makes unstemmed retrieval (`§8.1o`) not a queued nicety but the thing
standing between them and a working tool.

#### Queued this session and NOT built

* **Export to Excel / Word / PDF with download.** No export layer
  exists anywhere in `app/` — measured. Its own subsystem.
* **A model-effort selector.** Requested; not started. **Whether the
  operator's gateway accepts a reasoning-effort field is unverified
  and unverifiable from here**, and some OpenAI-compatible endpoints
  reject unknown JSON fields with a 400, so this must fail safe: omit
  the field unless explicitly chosen.
* **Remove "schedule" from the tool.** The operator's answer, finally,
  to the question five sessions asked — `SYSTEM_PROMPT`
  (`app/routes/chat.py:58`), the `/chat` empty state and sidebar, and
  the internal docstrings. Note the tool *does* still have a schedule
  dashboard at `/`; this is about the general interface not presenting
  itself as schedule-only.

### 8.1t Session of 2026-09-22 — stemming, and the miss that became the critical path

Baseline `2196 passed`; after, **`2201 passed`**.

`§8.1o` found it and called it a quality issue. `§8.1r` promoted it: once
the prompt budgets were uncapped, retrieval became the only way to use a
corpus larger than a context window, so an exhibit reading "delayed"
being invisible to a question about "delay" stopped being an
inconvenience. `§8.1p`'s 348 MB incident closed the argument — the
operator's stated workflow is *"upload documents, deep dive those
documents, then answer questions"*, and a workspace is the only surface
that fits it.

**Fixed in `tokenize()`, the single place both indexing and querying go
through.** `snowballstemmer` — Porter2, pure Python, **zero
dependencies**, `Requires-Python >=3.3` with **no upper bound**. That
last detail was chosen deliberately after the OCR engine's `<3.13` cap
broke CI hours earlier in this same session.

**Surface form first, stem alongside it, never instead of it**, mirroring
how the tokenizer already handled compounds. A document saying "delayed"
emits both `delayed` and `delay`; a query for either retrieves it, and a
document using the questioner's exact word still outscores one that
merely shares a root. Replacing the surface form would have made
`pricing` and `priced` identical in the index — a real loss in a corpus
where the difference between a price and the act of pricing is the point.

Measured end to end, the five cases that returned nothing before:

```
query 'what delayed?'         -> HIT     query 'delays'   -> HIT
query 'delay'                 -> HIT     query 'delaying' -> HIT
query 'what caused the delay' -> HIT
```

**One existing test had to be re-based, and the reason is worth keeping.**
`test_a_workspace_that_matched_nothing_says_so` asked *"what delayed?"*
against an exhibit reading "delay narrative" — it relied on the very
miss this fix removes. It now asks something genuinely unrelated, because
a workspace can still legitimately match nothing and the declaration must
still fire. A test that passes for the wrong reason stops being a test
the moment the reason changes.

Absent the stemmer, `tokenize()` degrades to exact-token matching —
identical to what shipped before, not an exception from mid-query.
Falsified by disabling the stem: two tests red.

### 8.1u Session of 2026-09-22 — the OCR that was never installed, and the message that said it had failed

Baseline `2201 passed`; after, **`2203 passed`**.

The operator attached a six-page rate schedule and the tool said:
*"...has no extractable text on any of its 6 page(s). This is the
signature of a scanned or image-only PDF, and OCR did not recover
anything either — check that the scan is legible and the right way
up."* They replied, correctly: *"I can read it so the AI should be able
to as well."*

**They were right and the tool was wrong three times over.**

#### 1. The document was always readable

Run against the operator's own file in this container:

| engine | lines | mean confidence |
|---|---|---|
| `rapidocr-onnxruntime` 1.4.4 | 100 | **0.92** |
| `rapidocr-onnxruntime` 1.2.3 | 87 | **0.82** |

Both recovered the page's marking, a labour title and its dollar figures.
Nothing was wrong with the scan.

#### 2. The dependency marker locked them out — `§8.1s`'s fix was itself a defect

Measured on their workstation: **Python 3.13.13**, `rapidocr installed:
False`, `pypdfium2 installed: True`.

`§8.1s` added `; python_version < "3.13"` after CI failed, because the
**1.3+** line declares `Requires-Python <3.13`. That was a true fact and
the wrong remedy: it silently excluded OCR on the one Python the
operator actually runs.

**The 1.2 line carries no cap.** `1.2.3` is a pure-Python wheel,
`onnxruntime` publishes cp313 wheels, and the API is byte-identical to
the one this code calls — verified by pinning 1.2.3 here and re-running
their file. `>=1.2,<2.0` resolves to 1.4.x on 3.11/3.12 and 1.2.3 on
3.13, and every supported Python gets OCR.

`rapidocr` 3.x, the successor package, was evaluated and **rejected**: it
pulls `antlr4-python3-runtime` via `omegaconf`, which ships no wheel and
needs a source build. No compiler and no administrator rights
(`CLAUDE.md §1`) makes that a non-starter, and it would have failed on
the operator's box exactly as it failed here.

#### 3. The warning claimed a recovery that never ran

The worst of the three, because it is the one that wasted the
operator's time. `"OCR did not recover anything either"` fired whenever
every page came back empty — **including when the engine was absent and
nothing had been attempted.** It sent an analyst to re-scan a perfectly
legible document.

Three outcomes now carry three messages: engine absent (naming the
install command and the 3.13 caveat), OCR switched off, and OCR ran and
found nothing. `metadata["ocr_engine"]` records which. A test asserts
the old wording never appears when nothing ran.

**The lesson, and it is `§8.1s`'s own lesson turned around:** that
section congratulated itself for falsifying a documented impossibility.
It then wrote a version marker from a CI log without checking whether
the constraint bound the *whole* package or one release line, and
shipped a warning that described work it had not done. **Measuring one
claim carefully is not the same as measuring the next one.**

### 8.1h Counts in this file are provisional

Written at ~86% of the session-token-guardian's effective wall. Every
number was measured when written, but `main` moved four times during the
session. **Run §0 and re-baseline before trusting anything here.**

### 8.2 Corrections to earlier reconnaissance

The kickoff carried a "reconnaissance already done and re-verified"
block asserting a 63-file JS tree, a 14-member message family, and ~27
defective handlers. **Measured here: 7 JS files, 4 live; 5 terminal
handlers; 3 with the conflation.** None of its file:line citations
resolve. **The block was testimony about a different codebase and none of
its counts survived re-measurement.**

### 8.3 SessionStart hook — APPLIED 2026-09-21

Previously recorded here as a proposal, deliberately not applied. The
operator ruled it its own unit; it was then built and landed.

**What it does**, in `.claude/hooks/session-start.sh`, registered under
a `hooks` block in `.claude/settings.json`:

1. **Installs dependencies**, working around both `pip` traps in §5.
   This was not in the original proposal and is the larger win: every
   session previously ran those two commands by hand, and a session
   that forgot Trap 2 saw four PDF failures with a `pyo3`
   `PanicException` that looks nothing like its cause.
2. **Prints §0's falsification block**, plus `origin/main` and the
   commit count **measured at session start**.

**Three things learned building it, each of which changed the design:**

- **`SessionStart` stdout becomes session context.** Verified against
  the Claude Code hooks documentation, not assumed — it is one of a
  small set of events with that behaviour. The consequence nobody had
  accounted for: an installer's output would be injected into the
  context window. All `pip` output therefore goes to **stderr**, which
  lands in the debug log instead.
- **A fixed line count was the wrong selector.** `head -100` does still
  land on §0 today — that was measured, and the original proposal was
  not broken. But it fails silently the moment anything is inserted
  above §0, and a hook that injects an authoritative document *with its
  "verify this first" section missing* is worse than no hook. The
  selector is a range match on the §0 heading.
- **The live head is the point.** §0's expectations go stale one commit
  after every merge — that is permanent and unavoidable. Printing the
  measured head directly above the document's claim means a stale file
  contradicts itself on screen in the first fourteen lines. On its first
  run the hook printed `5a27665 / 136` above §0's then-current claim of
  `1924cb5 / 135`, which is exactly the intended behaviour.

**Guarded by `$CLAUDE_CODE_REMOTE`** — it exits silently and prints
nothing on the local Windows workstation, whose portable runtime tree
must not have `pip` pointed at it from here. Verified by running it with
the variable removed and with it set to a non-`true` value: exit 0, zero
bytes of stdout in both cases.

**Synchronous, not async.** A session that starts before its
dependencies finish installing can run a test against a half-built
environment, which is the failure this hook exists to prevent. The cost
is that a web session starts a little slower. Switch it to async only
deliberately.

**It takes effect for sessions started after this lands on `main`.**

## 9. What this document does NOT claim — the `UNVERIFIED` register

Carried forward honestly rather than quietly dropped.

- ~~Whether the #88–#93 stream is intended as M15.~~ **FULLY RESOLVED
  2026-09-21** — ruled by the operator and written into the spec as
  AM23 (§2.31). Still `UNVERIFIED`, and now explicitly so: **whether
  M15 is the right home for `app/documents/` and `app/knowledge/`.**
  AM23 records that it is not, on the merits, and files them there
  anyway because the stream was assigned as a unit. §7 unit 5.
- **Whether M13 / M14 are genuinely incomplete or merely unclosed in the
  commit record.** Inferred from the absence of a closure commit, which
  is weaker evidence than a status marker. **BUILD-PLAN carries no
  machine-readable completion state** — that absence is itself a finding.
- **Whether the live tool's runtime behaviour matches README's feature
  list.** Not exercised. §6.2 corrects README's *paths*, which were
  measured; its *features* were not.
- ~~Whether a shared JS error helper is admissible.~~ **RESOLVED** — it
  is (no CSP anywhere, `base.html:32` carries `{% block scripts %}`, no
  test pins the script set), and it was deliberately not used. §6.1 A1.
- ~~Whether the `.catch` message text is observable by any existing
  test.~~ **FULLY RESOLVED 2026-09-21** — it now is, at source level
  *and* at runtime in a real browser, locally and in CI. §6.1 A2.
  Still `UNVERIFIED`: the runtime coverage is partial — `removeFile`,
  `endSession`, `ai_narrative.js` and `chat.js` upload have source
  assertions only. §7 unit 5.
- **The exact effective context ceiling** used by the session token
  guardian. Provenance was `ASSUMED` (1,000,000 for `claude-opus-5`),
  never `MEASURED`. Do not restate it as fact.
- **Whether `run.sh` / `run.bat` ever existed.** Absent from the live
  tree and from the archive; not searched across all 136 commits.
- ~~**Whether LibreOffice in manual calculation mode stores `0` for
  formulas it did not compute**~~ **MEASURED 2026-09-24** (`§8.1ah`),
  after a reader installed Calc into the container: it does, and its
  export declares no calculation flag at all — so it cannot be caught
  by flag, and manual mode remains **not** grounds for a different
  reason than first written. Still `UNVERIFIED`: whether the
  operator's population ever includes a LibreOffice-saved cost
  workbook.
- **Whether the `calcPr` attribute `forceFullCalc` is what Excel's
  `Workbook.ForceFullCalculation` persists to.** Microsoft documents
  the property as forced calculation mode on a calculated workbook;
  the mapping to the attribute is inferred from the name (`§8.1ah`).
  The inference decides that `forceFullCalc` is not grounds either.
- **Whether Microsoft Excel ever writes `fullCalcOnLoad` on a workbook
  whose stored results are real.** `§8.1ag`'s corpus (15 Excel-named
  files of the 398-cell shape) carried none; Excel was not run. If it
  does, `§8.1ah` marks that workbook's real zeros — one recalculation
  for the analyst, stated in the marker's docstring as the accepted
  direction.

---

*Written 2026-09-21 against `a9c6edf`; refreshed against `1924cb5`,
`5a27665` and `8bf8ae4`, each time inside the commit doing the work. **This file goes stale one
commit after every merge — that is permanent.** The hook now prints the
measured head directly above §0's expectations, so the staleness
announces itself rather than being believed. Refresh this file inside
your own work commit; never open a docs-only PR for it.*

---

### 8.1v Session of 2026-09-22 — five ways to say nothing, and a theory that failed its own test

Baseline on `main @ 20062f0`: **`2196 passed, 0 skipped`**; +16 from
this unit. PR #109 merged as `f77a352` mid-session, so the branch was
rebased onto it and re-verified: **`2219 passed, 0 skipped`**,
`ruff check .` clean whole-tree, `node --check` clean.

`snowballstemmer` and `rapidocr-onnxruntime` are new in `f77a352` and
are **not** installed by the session-start hook; two
`test_projects_retrieval.py` failures on a fresh container are that,
not a repository defect. `pip install -q 'snowballstemmer>=2.2,<4.0'
'rapidocr-onnxruntime>=1.2,<2.0'` clears them. Worth folding into
`.claude/hooks/session-start.sh` — not done here, to keep this unit
one thing.

**Appended at the end of the file rather than in section order.**
`§8.1t` and `§8.1u` arrived with #109 immediately before `§8.1h`;
inserting there would have conflicted for no benefit.

#### The report

*"It doesn't matter if I load the files to be analyzed into a project or
into a separate chat and then ask a question. I do not get any type of
response."*

#### What the egress log said, and what it did not

```
07:38:26  chat         413   request_bytes 348,119,944
07:39:36  chat         200   response_bytes 72,456    duration 22.7 s
07:58:51  list_models  refused — no API key
07:59:15  list_models  200
08:14:39  list_models  refused — no API key
```

No `chat` record for fifty minutes. `record_refusal` defaults to
`Operation.CHAT` and `select_client` does not override it, so a blocked
chat *would* appear — it did not, and the first reading was that no
chat request was being made at all.

**That reading was wrong, and the error is worth more than the
finding.** Only `GatewayClient` writes to the egress log. The local
path is localhost traffic and correctly logs nothing. So an empty trail
means *no remote request*, not *no request* — and for an hour it was
read the other way round. `_backend_label` in `app/routes/chat.py` is
the remedy: a failing turn now names its own destination rather than
leaving it to a log that was never going to mention it.

#### A theory that did not survive its own mutation test

The suspected mechanism was `send()` in `chat.js` clearing `sending` in
a `finally` whose first statement was
`body.parentElement.classList.remove(...)`. Detach the node, the line
throws, `sending` stays true, and `if (sending) return` swallows every
later attempt in silence. It explained the symptom and the log exactly.

A browser test was written for it and **passed with the original
ordering restored.** It tested nothing. `body.parentElement` is the
*wrapper* div; emptying `#transcript` detaches the wrapper and leaves
the body its child, so it is never null and the line never threw.

The test was deleted. The ordering was kept as hardening and is claimed
as nothing more. **`§8.1j`'s rule earns its keep here: a test asserting
that something is prevented passes identically against deleted code
unless you break the mechanism and watch it go red.** Six mutations
were run against this unit; the first one killed the headline theory.

#### The five silent paths, all measured

| # | Path | Before | After |
|---|---|---|---|
| 1 | Client raises anything but `RuntimeError` | escapes the generator, socket closes mid-stream, blank bubble | `error` frame naming the class |
| 2 | Stream completes with zero content deltas | `done` alone, blank bubble | `error` frame naming the backend |
| 3 | Reasoning model's deltas | parser read `delta.content` only, **entire stream parsed to `[]`** | `reasoning_content` / `reasoning` / `thinking` read; `thinking` frames |
| 4 | Ollama 200 with a non-JSON line | bare `JSONDecodeError` past the handler | `RuntimeError`, halt per §2f |
| 5 | Submit arriving mid-stream | bare `return` | visible notice |

Path 3 is the one to remember. The operator runs
`claude-opus-5-thinking-itar`. `_iter_sse_content` read one field, and
a thinking model's deliberation arrives under a field name **nobody
standardised** — three are in use across OpenAI-compatible shims and
none is in the specification. Fed a realistic thinking stream, the
parser returned the empty list. That is not a latent nit on a reasoning
model; it is every frame it emits before its first answer token.

Reasoning is shown, never stored: `chat()` still yields answer text
only, `chat_events()` yields both, and a `thinking` frame carries a
**character count and no text**. Scratch work is not a finding, and a
transcript that recorded it as one would be a false provenance claim in
a tool sold on auditability.

`chat_events` is a default on the ABC, not a `hasattr` probe —
deliberately, per `§6.6`. Six test doubles defined `chat` alone and
broke the moment the contract moved; they now inherit `StubAIClient`
(`tests/_utils.py`), whose `generate` raises. **`§6.6` read the other
way round: a fake must be neither more nor less capable than the thing
it stands in for.**

#### The audit trail was lying about one field

`record_refusal` hardcoded `operator_attested=False` on every refusal,
whatever was in force. An auditor reading "attested: false" beside a
refusal would conclude the attestation gate fired when the refusal was
in fact a missing credential — which is precisely the misreading the
log above invites. Now recorded as measured.

#### Still open, and not fixed here

- **The API key keeps evaporating.** `default_store()` is an in-memory
  dict with no persistence; a restart wipes it while the signed session
  cookie survives, so the panel goes on believing the gateway is
  configured. Those two `list_models` refusals sixteen minutes apart are
  that, and it is the `§8.1o` drift pattern with a different pair of
  surfaces. **Not diagnosed to a root cause and not fixed.**
- **Which of the five paths the operator actually hit is UNVERIFIED.**
  All five are measured defects and all five are closed. Which one
  produced their silence was never established, and this section does
  not claim it was. What is now true is that none of them can produce
  silence again — whichever it was, the next occurrence names itself.

---

### 8.1w Session of 2026-09-22 — the banner that promised egress it could not perform

Baseline on `main @ 4d71d21`: **`2219 passed, 0 skipped`**. After:
**`2223 passed, 0 skipped`**, `ruff` clean whole-tree, `node --check` clean.

Investigated with an 18-agent workflow (five blind angles, a reproduction
run in two real OS processes, three fix designs, three adversarial judge
lenses each). **Every load-bearing claim below was re-verified by hand
before it was acted on** — `§3`'s "a delegated finding is testimony".

#### What was reproduced

Dropping the module-global `InMemoryCredentialStore` — in-process, then
across two separate OS processes — empties the store while the signed
cookie replays intact. Same gateway, same model, same attestation, same
`gateway_session_id`, no credential. That produces the operator's two
`list_models` refusal rows exactly.

`FLASK_SECRET_KEY` is **stable by construction** and cannot silently
rotate: `create_app()` raises rather than minting one, and per-app
ephemeral keys happen only under `Config.TESTING`. A rotated key would
have blanked the session and produced a *different* refusal string. So
their rows prove the key was stable, the session intact, and the store
alone emptied.

#### What was refuted — including this session's own first reading

**The settings panel does not lie.** `credential` and
`credential_present` are recomputed from the store on every GET
(`app/routes/ai_settings.py:140-150`) and the drawer prints "No key
saved for this gateway."

**The egress banner lied.** Gated on `selected_gateway_id &&
operator_attested`, both cookie-resident, neither consulting the store.
Measured with `banner.hidden = false`: *"REMOTE GATEWAY ACTIVE …
Message content and attachment text are transmitted off this
workstation"* — at first paint, while every send was refused 409 and
the endpoint had received nothing.

**This is `§8.1o` with the sign reversed: a false assurance that CUI is
leaving, rather than a false refusal.** For a tool whose CUI defence is
that the analyst can see what leaves, that is the worse direction. The
truthful indicator shipped inside a `hidden` drawer; the false one
rendered on load.

#### The fix is a field read, not a computation — deliberately

Three designs were judged and **all three scored mediocre (5.7 / 5.3 /
5.0), every one flagged as requiring an operator decision.** The
recurring fatal flaw is worth recording: every design in which the
banner *asks the engine* whether egress is active reintroduced `§8.1o`
one layer down. The chat gate resolves `_effective_classification`
across the conversation's **workspace** and carries a halt at
`app/ai/router.py:192` that a settings-scoped helper cannot see, so a
helper answering "is egress active" becomes the third surface answering
the question and drifts from the gate on the axis that matters most.

So `applyEgressBanner` renders only what the settings payload already
states, and where it cannot know, it does not claim.

#### `§8.1v`'s own fix was incomplete

PR #110 gave `record_refusal` a real `operator_attested` and wired it in
`app/ai/router.py` — and left `app/routes/ai_settings.py:314` taking the
`False` default. **Every connectivity-test refusal went on recording an
un-attested operator**, which is precisely the row that cost this
investigation an hour. The unit test on `record_refusal` passed
throughout; only a test *through the route* could see it. `§8.1o`'s rule
again: assert the agreement between surfaces, not each verdict alone.

#### Persistence: NOT shipped, and the reason is not squeamishness

In-memory is a documented posture, not an accident — `default_store()`
says persistence "is the operator's to make, not a default to inherit".
`KeyringCredentialStore` is fully written (Windows Credential Manager,
no admin rights needed per `CLAUDE.md §1`) and reachable from **nothing**;
`keyring` is not in `requirements.txt` and not importable here.

**`scripts/Start-AnalystAI.ps1:102-107` runs `pip install -r
requirements.txt` on every launch and `exit 1`s on failure.** Adding
`keyring` there risks bricking startup for an operator who never opted
in. Wiring persistence is an operator decision with a live hazard
attached; it is recorded here and not taken.

#### Still unverified

Whether a process restart actually occurred between 07:59:15 and
08:14:39. Nothing writes a pid or boot marker to the egress log, so the
artifact cannot distinguish a restart from a hand-crafted POST carrying
`api_key: ""` (the shipped UI omits the field when blank, so a browser
cannot send that by accident). **A discriminator the operator can
settle from memory:** `ConversationStore` is the same process-lifetime
singleton, so if the conversation rail was still populated at 08:14:39,
no restart occurred and the cause is something else.

---

### 8.1x Session of 2026-09-22 — zip archives, and two fixtures that were wrong

Baseline on `main @ fb63f4e`: **`2223 passed, 0 skipped`**. After:
**`2243 passed, 0 skipped`**, `ruff` clean whole-tree.

`app/documents/zip_archive.py` opens an archive and dispatches each
member back through the registry, merging sections under labels that
keep the member's own path so a citation still names a file the analyst
can open. Registered in `default_extractors()`; the template's
**hardcoded** accept list was updated with it (a test pins the two must
agree).

#### What the bounds are actually for

An archive is the one upload whose bytes on disk say nothing about the
work they imply. Three refusals, none of them a truncation: total
uncompressed (1 GiB), per member (256 MiB), member count (512).
Nested archives are not recursed into. Encrypted members are named,
not crashed on.

**Zip Slip is structurally impossible rather than defended against.**
Each member is written to a *generated* scratch filename and only its
extension comes from the archive, so a member called
`../../etc/passwd.xlsx` has nowhere to go. Such a name is still refused
and reported, because an archive carrying one is worth knowing about,
and a test asserts nothing lands outside the scratch directory.

#### Two fixtures that were wrong, and what they taught

**An `.xlsx` is itself a zip.** The encrypted-member fixture patched
the general-purpose bit flag at `find(b"PK\x03\x04") + 6` — and found
the *inner* workbook's local header, not the outer archive's. The
fixture now uses a non-zip payload and asserts `count(signature) == 1`
before patching. Any test that patches a zip by signature search is
unsound the moment a member is an Office file.

**Python's `zipfile` will not over-serve, and that changed the design
story.** The bomb test was written on the premise that a central
directory *under*-declaring a member's size is what the bounded read
defends against. Measured: forging both size fields to claim one byte
for an 8 MB member makes `zipfile` cap its own read at the declared
length and raise `BadZipFile` on the CRC. The bound is never reached.
So the under-declaring case is a *read error to be named*, and the
bounded read's real job is the **honest** bomb — 8 MB of zeros
truthfully declared, deflating to a few kilobytes. Both are now tested
separately and the module docstring says which is which. **The first
draft asserted the wrong mechanism and passed anyway**, which is the
third time in two days that a premise survived until it was
mutation-tested.

Five mutations run, all red: bounded read removed, traversal check
weakened, nested guard removed, encrypted check removed, both
pre-checks removed. The traversal mutation leaves three of five
parametrised cases green — correctly, because absolute paths are caught
by a different branch.

#### What this does NOT fix, and it is the operator's actual problem

**A zip of twenty files is still twenty files.** Ingest was never the
bottleneck. On 2026-09-22 the operator attached their twenty-file
cost submission and the assembled prompt measured
**173,339,309 characters** — refused locally by
`REQUEST_SANITY_LIMIT_BYTES`, nothing transmitted. Roughly two hundred
times what a 200K-token context holds (*estimate: ~4 chars/token; this
tool cannot measure the gateway's real ceiling*).

This change makes that wall **easier to reach by accident**, which is
why the uncompressed bound is a refusal and not a truncation. It is a
convenience for getting files in, and it is not progress on the
analysis those files need. The three real gaps, unchanged:

1. **Attachments are sent whole** (`DEFAULT_ATTACHMENT_BUDGET_CHARS =
   None`). The workspace is the retrieved path; using both sends
   everything.
2. **Retrieval returns six passages** (`DEFAULT_RETRIEVAL_LIMIT = 6`,
   `app/projects/retrieval.py:45`), selected by BM25 against the
   question's own words. The operator's questions — *are there
   internal disconnects*, *is any element of cost missing* — are
   cross-document reconciliation. A contradiction between two
   workbooks shares no vocabulary with the word "contradiction", and
   absence has no text to match. **No retrieval tuning fixes this
   class of question.** It needs a map-reduce pass: structure each
   document within budget, then reason over the structured summaries.
3. **There is no export layer.** Measured: no `app/export`, no
   `python-docx`, no `reportlab`. The operator asked for a downloadable
   Word document and the application cannot produce one.

---

### 8.1y Session of 2026-09-22 — the export layer

Baseline on `main @ 67fb67f`: **`2245 passed, 0 skipped`**. After:
**`2270 passed, 0 skipped`**, `ruff` clean whole-tree, `node --check`
clean.

`app/export/` — DOCX (`python-docx`), XLSX (`openpyxl`, already a
dependency) and PDF (`reportlab`), reached from
`GET /chat/conversations/<id>/export/<fmt>` and a control in the chat
header.

#### Streamed, never stored

`§2c` names "any DOCX/PDF/XLSX produced by the export subsystem" as
CUI that must not reach the git index, and its enforcement assumes an
output directory to add to `.gitignore`. **Writing no file at all is
the stronger form of the same control.** Every renderer returns bytes,
the route streams them, the only copy is the one the analyst saves,
and there is nothing on disk to commit.

#### What an export is allowed to claim

The contract is in `app/export/base.py` and it is one sentence: *the
document must not imply the model saw more than it saw.* Three
properties, each asserted across all three formats rather than trusted:

1. **Every attachment is listed, including the empty ones.** A scanned
   PDF that OCR could not read parses perfectly and yields nothing.
   Listing it beside a conclusion with no indication it was empty tells
   the reader it informed the answer. All three formats spell it out —
   `NO TEXT EXTRACTED`, never a bare `0`. Mutation-tested: removing the
   distinction from all three renderers turns **3 red**.
2. **The backend is named.** A remote gateway, a local model and a
   refusal read identically in a bare transcript.
3. **The classification travels, and disclaims itself.** The export
   states the marking *the tool recorded* and says that is what it is.
   **No primary source for CUI banner-marking format is cited in
   `cui-compliance-constraints`, so none was invented** — the operator
   applies their organisation's marking.

`provenance_rows()` lives on the payload, not in each renderer, so the
three formats cannot drift into disagreeing about one conversation.
A test asserts their *agreement*, per `§8.1o`.

#### Dependencies, and the launcher hazard handled rather than met

`python-docx` and `reportlab` both publish `py3-none-any` wheels —
measured, not assumed — so they install without a compiler or admin
rights (`CLAUDE.md §1`). Both are imported **at render time**, so a
runtime lacking one loses that format and names the package to install
rather than failing to start. This is the hazard `§8.1w` recorded
against keyring: `scripts/Start-AnalystAI.ps1:102-107` pip-installs
`requirements.txt` on every launch and `exit 1`s on failure, so a
dependency that is merely nice to have must never be able to stop the
application starting.

#### A test that was meaningless, caught by mutation

The PDF assertions originally searched the rendered bytes for a
substring. **PDF compresses its content streams**, so that search
passes or fails for reasons unrelated to what the document says. They
now render the PDF and read it back through this tool's own
`PdfExtractor` — which is also a round-trip check worth having.

Two mutations were themselves wrong before they were right: the first
session-scope mutant guessed at `ConversationStore`'s internals,
`hasattr` returned False, and the mutant no-op'd into a green test that
looked like a passing control. The real internal is `_by_id`; mutating
that turns the test red. **A mutation that does not change behaviour
proves nothing, and a green mutation run must be read as suspiciously
as a green test.**

#### What this does not do

It exports **a conversation**, not an audit. The operator's five
questions still cannot be answered — see `§8.1x`: retrieval returns six
BM25 passages, and an average file in their submission is ~2.9× a
1M-token window. **Operator confirmed 2026-09-22 that the gateway is
1M tokens per session**, which also means
`REQUEST_SANITY_LIMIT_BYTES` (8 MiB) is **2–3× larger than the gateway
can accept** and should be tightened — measured, not fixed here.
**Still unresolved: whether "1M per session" is a context window per
request or a usage quota for the whole session.** If it is a quota, a
twenty-file map-reduce could exhaust it in one analysis, and the design
must account for that. Do not build map-reduce without settling it.

---

### 8.1z Session of 2026-09-22 — the backstop that sat above the ceiling

Baseline on `main @ d57552a`: **`2270 passed, 0 skipped`**, exit 0.
After this unit: **`2286 passed, 0 skipped`**, `ruff check .` clean
whole-tree. Branch `claude/brave-dirac-vbh7nr` (harness-designated;
`CLAUDE.md §3` — the harness wins, deviation recorded here and in the
PR body rather than litigated).

Note on arrival: `git fetch --prune` **deleted**
`origin/claude/brave-dirac-vbh7nr`. The remote-tracking ref came with
the clone and the remote branch was already gone, so the branch was
recreated from `origin/main`. Worth knowing, not a defect.

#### The blocking question, and why it was not as blocking as it looked

`§8.1y` closed with an instruction: *do not build map-reduce until it
is settled whether the gateway's "1 million per session" is a context
window per request or a usage quota for the whole session.* That
instruction stands and was obeyed. But the framing around it was
overstated, and the overstatement is what kept the unit unbuilt for a
day.

`§8.1x` measured the operator's twenty-file submission at
**173,339,309 characters** — roughly **43 million tokens** at the
4-chars-per-token estimate, which that section correctly flags as an
estimate. A 1M-token window is about **2.5%** of that, and a single
average file in the submission already exceeds one window on its own.
**So the decomposition is mandatory under either reading.** What the
answer actually changes is the *meter and the consent UX*: how many
model calls an analysis may spend, and whether the analyst is shown
the bill before it is spent. That is a real difference. It is not an
architectural fork.

A third reading was also absent from the register and is worth
recording: **"1 million per session" could be a throughput or rate
limit** rather than either a window or a budget. Nothing in this
container can distinguish the three — no key, no reachable endpoint,
no documented limits API.

**Operator ruling, 2026-09-22: design for BOTH.** Treat the figure as a
hard per-request ceiling *and* assume it is a spendable budget. The
conservative intersection can never over-spend a quota that turns out
to exist, and the meter is worth having even if it turns out there is
nothing to meter.

#### What this unit is

The operator also authorised, as a separate small unit, the fix
`§8.1y` flagged and left undone: `REQUEST_SANITY_LIMIT_BYTES` at 8 MiB
is larger than a 1M-token window can accept. Two things were wrong
with that constant, **and both were wrong in the direction that let
CUI leave the machine.**

**1. It sat above the ceiling it was meant to sit beneath.** 8 MiB is
about **2.1 million tokens** at the tool's own estimate — roughly
**twice** the stated gateway capacity. A backstop calibrated to catch
"no model could possibly take this" was calibrated to twice what this
model takes, so a prompt between one and two million tokens passed the
local check and was refused on the wire. That is precisely the
nine-second, 348 MB CUI upload the guard's own docstring says it
exists to prevent. The bound is now **derived** —
`GATEWAY_CONTEXT_TOKENS × CHARS_PER_TOKEN_ESTIMATE`, both named and
both environment-overridable — so correcting the ceiling corrects the
bound, and the test asserts the *derivation* rather than the resulting
number.

**2. It measured characters and called them bytes.** `len()` on a
Python `str` counts code points. The constant's name said bytes and
the refusal printed `~N MB`. For ASCII the two coincide and the defect
is invisible; for a document carrying accented names, `€` or any CJK
text, one character is two to four UTF-8 bytes and the analyst was
shown a size **wrong by up to 4×** — in an application whose product
claim is that its figures are auditable. The constant is now
`REQUEST_SANITY_LIMIT_CHARS`. The `REQUEST_SANITY_LIMIT_BYTES`
*environment variable* is still read as a deprecated spelling, so an
operator's existing configuration is not silently ignored, and the
refusal payload still carries `assembled_bytes` / `limit_bytes`
alongside the correct names so an older log reader is not told the
field vanished. **A test asserts the two spellings agree** rather than
pinning each — `§8.1o`'s rule, and the reason is that a test pinning
only the new names passes identically if the deprecated pair is left
behind holding a stale value.

This is slightly wider than "tighten the number", which is what was
authorised. Tightening the number alone would have left the refusal
printing `~4 MB` for 4,000,000 characters — a fabricated precision on
an analyst-facing message. The rename is two lines and removes a
false claim; it was taken deliberately and is recorded here rather
than buried.

#### The refusal is now hedged where its arithmetic is, and only there

The character count is **measured** and is stated exactly. The token
count is **derived from a rule of thumb** and says so every time it
appears — in the message, and as an explicit
`estimated_tokens_is_an_estimate` field. The former wording, *"which
no model can accept"*, was a certainty the guard could not hold; it now
names *this* gateway's stated capacity instead of speaking for every
model that exists. It also warns that **tabular cost data tokenizes
worse than prose** — two or three characters per token, not four —
which makes the four-character estimate optimistic **for exactly the
operator's corpus**. No primary source for a character-to-token ratio
is cited because none was verified, and the endpoint's own tokenizer
is the only authority that would settle it.

#### Mutation-tested, six mutants, all red

Default reverted to 8 MiB → **4 red**. Deprecated env fallback removed
→ red. Estimate hedge removed from the message → red. Deprecated field
drifted one from the new field → red. The *nothing was transmitted*
sentence removed → **2 red**, one of them a pre-existing test in
`tests/test_project_workspace.py`, which is the cross-check worth
having. The `estimated_tokens_is_an_estimate` flag flipped to `False`
→ red. Control run after restoring: **54 passed**.

One test was itself wrong before it was right, and it failed in the
way that looks like the feature is broken. `importlib.reload` **mutates
the existing module object in place and returns that same object**, so
a helper that reloads under an override, returns the module, and
restores in `finally` hands the caller a module holding the *restored*
values. Three environment-override tests failed against correct code.
The helper now takes a **snapshot** while the override is still in
force. **A reload-based test that returns the module tests the
teardown, not the setup.**

---

### 8.1aa Session of 2026-09-22 — the five questions, and the totals that were never there

Baseline on `main @ c1c43be`: **`2286 passed, 0 skipped`**, exit 0.
After this unit: **`2304 passed, 0 skipped`**, `ruff check .` clean
whole-tree, `node --check` clean. Branch `claude/brave-dirac-vbh7nr`
(harness-designated, `CLAUDE.md §3`), rebased onto `c1c43be` after
incident #9 merged `§8.1z` out from under it.

#### The operator stated the actual requirement, and it is not one feature

Load multiple `.xlsx` and `.pdf` files and answer:

1. Are there internal disconnects or contradictions in this set?
2. Has the Prime followed all federal regulations in this proposal?
3. Top 5 cost risks — values and descriptions?
4. Are any cost or schedule estimates unreasonable?
5. Is any element of cost missing versus standard proposals?

**These are four different problems wearing one coat, and map-reduce —
the thing queued for a day as *the* answer — is only the fourth.**

| Q | Class | What it actually needs |
|---|---|---|
| 1 | Cross-document reconciliation — mostly **arithmetic** | Computation, not language |
| 2 | Compliance determination vs external authority | A loaded authority corpus; **never a verdict** |
| 3 | Extraction + ranking + quantification | Citation-bound values |
| 4 | Two questions: internal consistency vs market reasonableness | Computation; and a numeric basis the tool lacks |
| 5 | **Absence detection** | A checklist. Absence is in no document. |

**The insight that reorders the queue:** `§8.1x` recorded that BM25
cannot answer these because *"absence has no text to match"*, then
prescribed map-reduce. **Map-reduce has the identical blind spot.** More
context does not create a reference, and more passes do not create
arithmetic. A mapper reading twenty documents still cannot tell you an
element is missing, because the missing element is in none of them.

So the architecture is three layers, not one:

- **L1 — computed reconciliation.** Deterministic arithmetic over
  addressed cells. Answers Q1 and the internal half of Q4, auditably,
  and keeps the on-screen promise that *figures are computed by the
  engine, not by the model*.
- **L2 — a curated reference tier.** `TrustTier.CURATED` already
  exists. Answers Q5 and reframes Q2.
- **L3 — the map-reduce narrative pass.** Reads L1's findings and
  per-document summaries; ranks and describes. Answers Q3.

**Shipping L3 without L1 gives a confident essay with invented
numbers**, which in a proposal-audit context goes into a filing.
Operator chose L1 first, 2026-09-22.

#### Operator rulings, 2026-09-22

- **Build order: L1 first.** Cell addressing, then computed
  reconciliation.
- **Q4 external reasonableness: the operator has historical actuals and
  rate data to load.** Format not yet stated — that is the open
  question for L2/L4. Until it is loaded, Q4 is internal-consistency
  only and the tool must not opine on whether a rate is high.
- **Q2 compliance posture: citation-bound indicators AND a marked model
  opinion — options 1 and 3 together.** The session recommended against
  option 3 alone. **1+3 is sound, and better than 1 alone, on one
  structural condition: the opinion layer gets no citation privileges.**
  Every regulatory citation in any output comes from the indicator
  layer, which is bound to loaded authority text; the opinion layer
  speaks in prose only and is separately labelled in the export's
  provenance. A disclaimer does not cure a fabricated citation — a layer
  that cannot emit one does. Not yet built.

#### What this unit is: every figure now has an address, and every hole a name

Two defects stood between the extractor and any of the five questions,
**and both were silent.**

**1. Rows had no identity.** The renderer emitted one line per non-blank
row with nothing naming which row it was. A figure could be cited no
more precisely than to its worksheet. Counting lines does not recover
it, because blank rows are skipped, so the line count and the row
number diverge by an amount that *changes down the sheet* — every
citation wrong by a different offset. Rows now carry their true
worksheet number and each sheet is headed by a column guide, so a value
is citable as `CostVol!D14` and checkable in Excel.

Measured, not assumed: `enumerate(iter_rows(), start=1)` **is** the
worksheet row — `iter_rows` pads leading blank rows, verified on a sheet
whose used range starts at `D10` — and tuple position 0 is always column
A. `EmptyCell` has **no `.row` and no `.coordinate`**, so the cell
objects could not have supplied either.

**2. Uncached formulas were dropped, in exactly the case that matters.**
`openpyxl` cannot evaluate formulas; under `data_only=True` a formula
with no cached result and an empty cell both read `None`. The extractor
warned only when a sheet rendered *entirely* blank — so a cost sheet
with typed labour rows and formula totals produced **no warning at
all**. Measured on a four-row sheet before the fix:

```
Category | Hours | Rate | Extended
Sr Engineer | 1200 | 185.5
Technician | 800 | 92.25
TOTAL
```

**Every extended cost gone. The TOTAL row reduced to the word TOTAL.
Nothing said so.** And because the renderer trims trailing blanks, the
dropped total *shortened the row*, leaving four headers over three
fields — so a model reads `185.5` as the extended cost.

The fix is a second read of the same bytes with `data_only=False`,
where a formula cell holds its formula string. There is no cheaper way:
**the distinction is not in the data the first pass returns.** The cell
is now rendered in position as `[=formula, no cached value]` — a marker,
not a footnote, because a marker is non-empty and therefore survives the
trailing trim and holds the column alignment. The warning names every
coordinate, bounded at 50 with an exact count and an explicit "and N
more".

#### Decisions worth keeping

- **A marker in position beats a warning in the metadata.** A warning
  reaches the analyst; the *model* reasons over the section text. The
  hole has to be visible where the number should have been.
- **The false-positive direction is chosen.** A formula whose cached
  result is genuinely empty is marked as uncached. One extra marker
  beside a blank cell, against losing a proposal's totals in silence —
  the same asymmetry `GatewayClient._looks_oversized` is built on.
- **The second pass is best-effort and never fatal.** If the re-open
  fails, `_open_formula_pass` returns `None`. The first pass already
  succeeded, so losing the *diagnosis* must not cost the analyst the
  *document*.
- **The old all-blank warning is not dead code.** With detection
  switched off it is the fallback, and a test pins that one path so a
  future reader does not delete it as unreachable.

#### Tests, and the fixture that had to forge a cache

18 new tests. Nine mutants, **all red**: row prefix removed (5 red);
numbered by rendered line rather than worksheet row (1 red — and that
one test is the whole point of the file); column guide removed (2);
marker dropped (5); second pass never opens (9); cached formulas marked
too (2); `_column_letter` arithmetic broken past Z (6); trailing trim
eats markers (17); warning count off by one (3). Control: **79 passed**.

**`openpyxl` cannot write a formula cache**, so the cached-formula case
— the one proving the marker never prints over a value that is really
there — required rewriting `xl/worksheets/sheet1.xml` inside the
archive. The member is addressed **by name**. `§8.1x` records the
fixture that patched the first `PK\x03\x04` it found and hit an inner
workbook, because an `.xlsx` is itself a zip; addressing by name is
immune to that by construction.

#### Still open

`REQUEST_SANITY_LIMIT_CHARS` is now 4,000,000 (`§8.1z`), and this change
*adds* characters — roughly 4–8 per rendered row for the number, plus
one guide line per sheet, plus 27 per uncached formula cell. On a
100k-row corpus that is material and was not measured against a real
submission. The gateway's "1 million per session" remains unresolved and
**cannot be settled from the container**: `getaddrinfo` for
`proxy.fast.luna.nasa.gov` succeeds here and returns a Google Cloud
address belonging to the agent proxy, which is not NASA, so a
reachability test actively lies. One authenticated call from the
operator's own workstation is the only thing that settles it — and under
`gateway_client.py:435-444` that call is itself a gated, logged CUI
egress event, so it is the operator's to make.

---

### 8.1ab Session of 2026-09-22 — the arithmetic layer, and three of my own bugs

Baseline on `main @ e173b32`: **`2304 passed, 0 skipped`**, exit 0.
After this unit: **`2366 passed, 0 skipped`**, `ruff check .` clean
whole-tree. Branch `claude/brave-dirac-vbh7nr`, restarted from `main`
after incident #10.

**`app/reconcile/`** — `model.py` (Grid, Finding, `column_letter`),
`tolerance.py`, `products.py`, `totals.py`, `engine.py`. Called from
`XlsxExtractor`, which appends an *Arithmetic reconciliation of
<sheet>* section beside each worksheet when a rule fires.

#### What it does, and the one thing it refuses to do

Two rules. **Products:** rows where two columns multiply into a third
— *hours x rate does not equal the extended cost*. **Totals:** columns
that fail to foot in a row the sheet has already shown is a total row.

**Neither ever asks what a column means.** Contractor headers are a
swamp — `Rate`, `Hourly Rate`, `Burdened Rate`, `FPR`, or blank with the
figure merged into a cell above — and a detector that guesses which
column is the rate will eventually guess wrong and then produce
*confidently incorrect arithmetic*, which is the failure this whole
layer exists to prevent. Patterns are discovered from the sheet's own
numbers: if D is B times C in forty-seven of forty-eight rows, that is
what the sheet does whatever the headers say, and the forty-eighth is
the finding. Likewise a total row is identified by **two or more
columns independently footing to it**, never by the word "TOTAL" —
which appears as `Total`, `Subtotal`, `Sum`, a bold blank, or nothing,
and not at all in a proposal written in another language.

Every finding carries the cells it was computed from, the stated and
implied values, the signed and relative difference, and *how many
comparable rows the pattern holds in*. The last one matters: 47 of 48
is a pattern with an exception; 3 of 48 is a coincidence, and an engine
that dresses the second as the first is worse than none.

#### Three defects of my own, all found by testing rather than review

**1. An arithmetic ramp masqueraded as a total row.** Found by running
the engine against a *correct* sheet. With `MIN_RUN_LENGTH = 2`, detail
columns reading `100, 200, 300` beside `1000, 2000, 3000` made the
third value the sum of the two above it — because that is what a ramp
does — so two columns "agreed" row 3 was a total row and a third
column that did not ramp was reported as a discrepancy **in a sheet
with nothing wrong with it**. Cost spreads are full of ramps:
escalation, staffing build-up, a straight-line spread across periods.
Raised to 3, which is the smallest run for which `a + b + c` landing
on the value beneath it is unlikely to be an accident of sequence.
**The cost is stated rather than hidden: a block of exactly two detail
rows above its own subtotal is no longer checked.** A missed finding is
recoverable; a false one spends the analyst's trust and this package
has no way to earn it back.

**2. The tight reporting tolerance was dead code.** Found by mutation:
deleting the reporting filter turned *nothing* red. The first draft
excluded rows conforming within the loose *discovery* bound from
reporting at all — and since discovery is fifty times looser, every row
reaching the reporting check had already failed a stricter test. So the
tight bound could not fire, and the findings it existed for could never
be produced. **A $10,000,000 line out by 0.4% is out by $40,000**,
comfortably inside the discovery bound and nothing like rounding. Both
bounds now apply to the same rows: such a row votes for the pattern
*and* is reported.

**3. A threshold added on a wrong diagnosis, then measured and
removed.** Products looked like the expensive half, so a
`MIN_PROPOSALS` guard was added requiring three sample rows to
independently propose a triple. Then it was profiled. **Products took
0.070 seconds; `find_total_breaks` took 25.0 of 25.1.** The guard bought
about a tenth of a second and could only ever *suppress* — a pattern
genuinely holding in the sheet but proposed by only one or two sampled
rows would have been dropped. Reverted. **The lesson is not "profile
first", which everyone already says. It is that the docstring written
for that guard asserted it was "the difference between seconds and
minutes", and that sentence was false when written.** A justification
invented alongside a change is not evidence for it.

#### The real bottleneck, and the fix

`_run_above` re-walked the unbroken numeric block above **every** cell:
quadratic in sheet height. Profiled on one 800-row, 40-column
worksheet: **24,969,483 value reads, 25.10 seconds** — for one sheet of
one workbook of a twenty-file submission, where a real cost volume runs
to thousands of rows.

Rewritten as a single top-down pass carrying each column's block start,
running sum and length. **Same sheet: 0.017s.** Whole 4.1 MB workbook,
5 sheets x 3000 rows x 40 columns: **5.81s without reconciliation,
6.66s with — 0.85s of overhead.**

The semantics are pinned by test, including the odd part: a subtotal is
a number in its column, so the block continuing past it *includes* it.
Re-walking produced exactly that, and quietly "improving" it while
claiming to be a speed-up would have changed results under cover of
performance work.

#### Wiring, because an engine with no caller is a known defect here

`§6.8` records `app/ai/egress_log.py` sitting in the tree with **no
caller anywhere in the application** — written, tested, doing nothing.
A reconciliation engine nobody invokes is that defect with better
arithmetic. It is emitted as a **section**, not a warning: warnings
reach the analyst's screen, and the section text is what the model
reasons over. Computing the arithmetic is pointless if the model still
guesses at it.

`render()`'s header says the figures were *computed by this tool, not
inferred by a model*, and — the part that matters — that these are the
checks that **FIRED**. Silence means no rule fired, not that the sheet
is correct. A sheet whose totals are unreadable formulas yields nothing
for the same reason it yields no arithmetic, and an analyst told "no
discrepancies" would draw the opposite conclusion from the right one.

#### Two joins that were untested until they were tested

`§8.1o`: an unexercised join between two tested halves is untested.
Both halves of this branch meet here, and both joins were live.

**`None` must never be read as zero.** A formula with no cached result
(`§8.1aa`) reads `None`. A grid treating that as `0` would report every
uncached extended cost as a multi-million-dollar discrepancy — turning
the first defect this branch fixed into a flood of false findings.
Mutation-tested: 5 red.

**Booleans must never be read as numbers.** `bool` subclasses `int` in
Python, so a column of `TRUE` flags becomes a column of ones — and
`x * 1 == x` holds in every row, which would "establish" a
multiplication with every other column and bury the real findings. The
trivial-operand guard cannot help, because by then it is a
legitimate-looking column of `1.0`. **Nothing tested this until a
mutation survived.**

#### Mutation record

Across four rounds, every mutant red on the final code: `MIN_RUN_LENGTH`
back to 2 (5 red), `MIN_AGREEING_COLUMNS` to 1 (3), trivial-operand
guard off (2), `MIN_SUPPORTING_ROWS` to 1 (2), support fraction off (1),
reporting filter removed from products (13) and totals (6), reporting
absolute tolerance zeroed (1), `within()` taking min not max (2), dedup
bypassed (1), dedup keeping the smaller (2), ranking reversed (1), cap
removed (1), render emitting an empty header (3), grid reading `None`
as zero (5), engine uncalled (3), numeric grid unpopulated (3),
booleans admitted (1), `column_letter` backwards (4) and truncated (8),
gap not resetting the block (2), running sum not accumulating (8),
`MIN_RUN_LENGTH` bypassed (7), run start pinned to row 1 (1), discovery
sample cut to one row (1). Control: **80 passed**.

Three mutants survived their first round and each exposed a genuine
test gap rather than a false alarm — the dedup test used a grid where
no cell could break both rules, the rounding tests used figures large
enough that the *relative* bound alone covered them, and every grid had
its pattern visible in row one.

#### What this does NOT do

**Only internal consistency.** Whether a rate is high *for the market*
needs a comparison basis this tool does not hold. Operator stated
2026-09-22 that they have historical actuals and rate data to load;
**the format is still unstated and is the open question for L2.** Until
it is loaded the tool must not opine on external reasonableness.

**A number stored as text is not parsed**, deliberately — `2024` in a
column may be a year, a quantity or a part number, and reading it as an
operand invents arithmetic the sheet never performed. Those cells go
unchecked, which the render header's "checks that FIRED" wording
already covers.

**A sheet with fewer than three numeric columns cannot yield a total
finding**, because two must foot before a row is believed to be a
total. Known blind spot, not a claim of correctness.

**Nothing here touches PDFs.** The operator's corpus is `.xlsx` *and*
`.pdf`, and a cost figure in a PDF table is outside every rule in this
package.

---

### 8.1ac Session of 2026-09-22 — the half of the corpus nothing could read

Baseline on `main @ 1800a0d`: **`2366 passed, 0 skipped`**. After:
**`2396 passed, 0 skipped`**, `ruff` clean whole-tree.

`app/documents/pdf_tables.py` recovers table structure from PDFs and
feeds it to `app/reconcile`. New dependency: `pdfplumber`.

#### The measurement that justified the unit

The operator's corpus is `.xlsx` **and** `.pdf`. `§8.1ab` gave the
workbook half an arithmetic engine. The PDF half had nothing, and
measurement showed why it was worse than "no reconciliation":

```
Category\nHours\nRate\nExtended\nSr Engineer\n1200\n185.50\n
222,600.00\n...\nTOTAL\n2450\n366,400.00\n
```

Every column gone — and the `TOTAL` row's **empty Rate cell vanished
with them**, so it carries three values where every other row carries
four. Nothing downstream, model or human, can tell whether
`366,400.00` is a rate or an extended cost, and a four-column reshape
files the grand total under the wrong heading. `pdfplumber` returns
`['TOTAL', '2450', '', '366,400.00']` — blank preserved, in position.

Both planted errors are now found **in a PDF**: a product break
(`B4 x C4 = 65,250.00, but D4 states 70,000.00`) and a total that does
not foot.

#### The dependency trap, caught before it shipped

`pdfplumber 0.11.10` requires **`pypdfium2>=5.9.0`**. `requirements.txt`
pins `pypdfium2>=4.0,<5.0` for the OCR stack. Installing current
`pdfplumber` silently upgrades `pypdfium2` out from under `rapidocr` —
and `scripts/Start-AnalystAI.ps1:102-107` `exit 1`s on a failed
dependency install, so the failure lands **on startup**, not on a
document. This is `§8.1y`'s keyring hazard with a different package.

Measured: `0.11.0` through `0.11.9` require only `pypdfium2>=4.18.0`.
Pinned `pdfplumber>=0.11.7,<0.11.10`; after install `pypdfium2` stayed
at `4.30.0`, Pillow unchanged, and the 61 document tests stayed green.
**The upper bound is load-bearing and says so in `requirements.txt`**,
because an unexplained upper bound gets removed by the next person
tidying up. Raising it means first proving `rapidocr` works against
`pypdfium2` 5.x.

Both new wheels are `py3-none-any` — **measured from the wheel
filenames, not assumed** — so neither needs a compiler or admin rights.

#### Two strategies, because one finds nothing

============  ==============  ==================
strategy      ruled table     borderless table
============  ==============  ==================
`lines`       1 table         **0 tables**
`text`        1 table         1 table
============  ==============  ==================

`lines` is tried first — drawn boundaries beat inferred ones — with
`text` as fallback, and **which one produced the table is recorded and
rendered**, because a grid inferred from whitespace deserves less
confidence than one read off rules. The `text` strategy also emits a
blank row between every real one (2,436 recovered from a 1,201-row
source, measured); fully empty rows are dropped, rows with *any*
content kept, because a blank inside a populated row is the thing this
whole unit exists to preserve.

#### An asymmetry that is deliberate, and one that is a limitation

**Numbers are parsed here and refused in the workbook reader.**
`xlsx._as_number` refuses text-that-looks-numeric because Excel types
a numeric cell as a number, so the ambiguity is avoidable. **In a PDF
every cell is text**, so parsing is the only way any PDF figure is ever
checked. Bounded by parsing conservatively — accounting parentheses for
negatives, thousands separators, a leading currency symbol; **refusing
percentages outright** (`12.5%` is 12.5 or 0.125 by a convention the
tool cannot see, and guessing invents arithmetic the document never
stated) — and by `app/reconcile`'s support thresholds.

**A recovered coordinate is not a document address.** `D5` in a
worksheet is a cell an analyst types into Excel. `D5` in a recovered
table is a position in a grid this tool inferred; no such address
exists in the PDF. Every rendered table and finding says so.

#### A self-contradicting finding, found by reading real output

`§8.1ab`'s fix — applying both tolerance bounds to the same rows — had
a consequence nothing tested. A cell can sit in `footing` (agreeing
within the loose bound used to recognise a total row) *and* be
reportable (exceeding the tight bound). The explanation then listed it
in its own supporting evidence:

> Row 7 foots correctly in **B7, D7**, so it is a total row and **this
> column does not foot**

The finding was right; the sentence was nonsense. **The column under
test is now excluded from its own evidence**, and when it did loosely
foot the wording says so explicitly rather than pretending it did not.
No test caught this — 53 reconcile tests passed with it — because none
pinned the explanation's wording. One does now.

`engine.render()`'s header also said "worksheet" and "workbook", wrong
for half of what it now describes. Neutral nouns, one renderer: a
second renderer for PDFs is exactly the drift `§8.1o` records.

#### Additive, and never fatal

The page text is unchanged and recovered tables are added beside it. A
grid inferred from whitespace is an inference, and discarding the
literal text for it trades a certainty for a guess. A missing
`pdfplumber` or a crash in recovery costs the *tables*, names the
capability lost, and leaves the document intact — mutation-tested.

**Cost:** table-heavy PDFs now emit roughly twice the text (flat page +
recovered grid). Measured at 2.77s for a 36-page, 1,200-row table
(~77ms/page) against 0.54s for text alone. Whether the duplication
should eventually replace the flat text is **open** — it would lose
narrative prose around the tables.

#### Mutations

Nine, all red: text-strategy fallback removed (4), percentages parsed
(2), accounting parentheses lose their sign (1), blank filler rows kept
(5), rows with any blank cell dropped (4), recovery never called (3), a
recovery crash losing the document (1), the column under test in its
own evidence (1). Control: **144 passed**.

#### Still open

**Operator stated 2026-09-22 that the historical actuals and rate data
are "not in one place / not sure yet".** So external reasonableness
stays unbuilt and the intake must be designed to accept several shapes
rather than one. Until something is loaded the tool must not opine on
whether a rate is high for the market.

The compliance layer (`§8.1aa`: citation-bound indicators **plus** a
separately-marked model opinion, the opinion layer holding **no
citation privileges**) is still not built and needs the operator to
supply the authority text.

---

### 8.1ad Session of 2026-09-22 — the question no reading answers

Baseline on `main @ 1afdd1b`: **`2396 passed`**. After: **`2427 passed,
0 skipped`**, `ruff` clean. New package `app/costelements/`, wired into
the workspace prompt via `app/projects/retrieval.py`.

#### What it is

*Is any element of cost missing?* — the operator's fifth question, and
the only one that **no amount of reading can answer**. `§8.1x` recorded
that about BM25; `§8.1ab` recorded that map-reduce inherits it. A
missing element is in none of the documents, so nothing that reads them
can find it. Only comparison against a list of what should be there
works, and this package is that list plus a matcher.

#### The dangerous part is the wording, not the matching

**"Not found by name" is not "missing."** An element may be present
under a name the catalog does not know, priced inside another element,
or in a document the workspace does not hold. All three are stated in
the output. Nothing here returns a verdict; it returns *questions to
ask*.

**The converse is weaker still.** A term appearing means the subject is
*mentioned*, not that it is priced, complete or correct — **a volume
stating "no travel is proposed" contains the word "travel"**, and the
rendered header says exactly that, with that example. Every mention
carries the document it came from and an excerpt, so the analyst judges
rather than trusts.

Most of the tests assert on **what the output says**, not on what it
found. A correct list under a sentence that reads as a compliance
finding is the failure mode that ends up in front of a contracting
officer.

#### No regulatory catalog ships, and none will be written from memory

A `Catalog` carries an `authority` string; empty means it claims none.
`GENERIC_CATALOG` is of that kind — ordinary cost-accounting vocabulary
(direct labor, fringe, overhead, G&A, materials, subcontracts, ODC,
travel, escalation, fee, cost of money, basis of estimate), **not a
transcription of any regulation**, and every output built from it says
so in bold: *this list carries no authority… nothing below is a
compliance finding.*

The natural authority is the FAR cost-element structure for proposal
submission, commonly cited as **FAR 15.408 Table 15-2 — unverified
here, and FAR is amended.** The operator supplies the text and the
citation via `COST_ELEMENT_CATALOG`, or the tool goes without. When
they do, the output says the operator *attributes* it to that source;
the tool never vouches for a citation itself.

**A broken operator catalog raises rather than falling back.** Silently
reverting to the generic list would check against the wrong catalog
while the operator believed theirs was in force — and would say so in
good faith. The workspace reports the failure and states that no
conclusion about missing elements can be drawn.

#### Matching is whole-word, and `\b` is not enough

`fee` must not match inside `coffee`. But `\bG&A\b` **does not mean what
it looks like it means** — `&` is not a word character, so the boundary
lands in the wrong place on the single commonest indirect-rate
abbreviation in US Government contracting. Lookarounds on
`[0-9A-Za-z]` instead.

#### The regression writing this caused, and the test that caught it

`§8.1v` closed a silence: a workspace that matched nothing was omitted
without comment, and the model answered as though the workspace had
been searched and found empty. The declaration fired when
`render_context` returned `""`.

**Coverage made that impossible** — there is now always something to
say — so the declaration became unreachable and the silence came
straight back. An existing test
(`test_a_workspace_that_matched_nothing_says_so`) went red immediately.

Fixed by naming the sentence once as
`conversation.NO_RETRIEVAL_MATCH_DECLARATION` and firing it from
**both** places that can discover it: the caller, when the provider
returns nothing at all, and `render_context`, when retrieval matched
nothing but the workspace still has coverage to report. Two copies
would drift (`§8.1o`); a test asserts the two call sites hold the same
object.

**The general lesson: a change that makes a function's empty return
unreachable silently disables everything downstream that keyed on it.**

#### Mutations

Eleven, all red on the final code: substring matching (1), every
catalog claiming authority (3), a regulatory citation invented for the
shipped list (1), absence reworded as a finding (2), presence reworded
as confirmation (1), an unreadable operator catalog falling back
silently (2), the silence fix re-broken (2), coverage never reaching the
prompt (3), aliases not short-circuiting (1). Control: **68 passed**.

Two mutations misfired first — one targeted the wrong file, one changed
only a message no test pinned. **A mutation that does not change
behaviour proves nothing** (`§8.1y`), and a green mutation run must be
read as suspiciously as a green test.

#### Still open

Unchanged and both on the operator: **rate data** (stated "not in one
place / not sure yet", so the intake must accept several shapes) and
**authority text** for the compliance layer.

---

### 8.1ae Session of 2026-09-23 — the general interface, and two promises nothing kept

Baseline on `main @ 04dc28a` (159 commits): **`2427 passed, 0 skipped`**,
`ruff` clean. After: **`2441 passed, 0 skipped`**, `ruff check .` clean
whole-tree. Branch `claude/sleepy-einstein-tri74b` (harness-designated,
`CLAUDE.md §3`). On arrival `git fetch --prune` deleted
`origin/claude/sleepy-einstein-tri74b`; the local branch already sat at
`04dc28a`, so nothing was lost or rebased.

#### Operator rulings, this session

- **Unit: queue item 1**, removing "schedule" from the general
  interface. Chosen over the effort selector and L3. L3 was advised
  against because its own prerequisite, L2, is blocked.
- **The `/chat` surface is named Analyst AI**, matching the launcher
  and README (`§8.1p`).
- **Docstrings: app-level only.** `app/__init__.py` and `app/config.py`
  changed. `app/models/*` and `app/metrics/README.md` describe the
  schedule parser and the DCMA metrics the dashboard still uses, so
  "schedule" there is accurate and stays.
- **Rate data for L2, in the operator's words:** *"I have a bunch of
  documents that have rates in the titles but I don't know what is what
  or what they contain but they are either .pdf files or Microsoft Excel
  Workbooks."* The corpus is unlabelled and its contents are unknown to
  the operator too. **Inference, not a ruling:** the first L2 step is
  therefore an *inventory*, not an intake for a known shape. It would
  report what each file holds (tables, columns, which ones look like
  rates, periods, labour categories) so the operator can say what a file
  *is* before the tool treats anything as a comparison basis. The
  standing rule is unchanged: no opinion on market reasonableness until
  the operator has confirmed a basis.
- **Authority text: not supplied.** The compliance layer stays blocked.

#### The word was the small half

Removing "schedule" took four strings. The copy it sat in made **two
claims that no code kept**, and both were claims about provenance, in a
tool whose product claim is auditability.

**1. The system prompt told the model the engine had computed things it
never computes.** It read: *"Schedule arithmetic — float, critical
path, variance — is computed by the tool's engine, not by you."*
Measured: nothing under `app/routes/chat.py`, `app/chat/`,
`app/documents/`, `app/projects/` or `app/costelements/` imports
`app.engine`. A `.xer` attached to a conversation reaches the model as
rendered tables. The schedule engine serves the dashboard at `/`. The
model was being told a figure had been checked when nothing had checked
it.

**2. The empty state promised a marking that does not exist.** It read:
*"Figures are computed by the engine, not by the model. Anything the
model states that the engine did not compute is marked as
model-derived."* `grep -rni 'model-derived' app/` found only that
sentence. Nothing marked anything, and most figures in a reply are
never computed.

Both are replaced by copy that names what *is* computed — sections
headed **"Arithmetic reconciliation of …"**, written by `app.reconcile`
over `.xlsx` sheets and PDF tables — and calls everything else the
model's reading. The prompt also tells the model not to present a
reconciliation section as proof the source is correct.

**The prompt and the page both say what a missing section means, and
the first draft said it on neither.** Self-review caught it before
commit. A reconciliation section exists only when a rule **fired**. So
a sheet no rule could check has no section — unreadable formulas, fewer
than three numeric columns, numbers stored as text — and that looks
exactly like a sheet that checked out clean. Copy that names the label
but not what its absence means invites the misreading `§8.1ab`
recorded: an analyst, or a model, told "no discrepancies" draws the
opposite conclusion from the right one. Both surfaces now say it:
*no such section means no rule fired, not that the figures are
right.*

#### The label is one constant, and my first choice was wrong

The first draft shared the phrase *"computed by this tool"* between the
engine, the prompt and the page. Then I checked what the analyst
actually sees. A model cites a section **label**, and the label is
`Arithmetic reconciliation of <sheet>`, written separately by
`xlsx.py` and `pdf.py` as two literals. The phrase I had picked lives
in the section **text**, which the analyst sees only if a model quotes
it. The page would have told the analyst to look for a marker that
never reaches them.

It is now `app.reconcile.engine.RECONCILIATION_LABEL`, read by five
places: the `render` header, both extractors' section labels, the system
prompt, and the `/chat` empty state. `chat_view` passes it into the
template rather than the template typing it out. **Once the analyst is
told to look for a label, the label is a contract**, and three literals
is `§8.1o`'s drift waiting to happen.

#### Tests: agreement, not isolation

`tests/test_chat_copy.py`, 14 tests. The agreement tests do not import
the constant. They pull the phrase each surface names out of the
**rendered** prompt and the **rendered** page by regex. They then
extract a real `.xlsx` and a real PDF, each with a planted product
break, find the computed section by its *text* (selecting by label would
assume the answer), and assert its label starts with that phrase.

- **Against the old code: 13 red, 1 green.** The green one is the
  dashboard guard, which pins the ruling's scope and is meant to pass on
  both sides.
- **Ten mutants, all red:**

  | Mutant | Red |
  |---|---|
  | xlsx label drifts | 2 |
  | pdf label drifts | 2 |
  | prompt hardcodes a stale label | 2 |
  | template hardcodes a stale label | 2 |
  | view stops passing the label | 2 |
  | model-derived promise restored | 1 |
  | schedule placeholder restored | 1 |
  | overstatement guard dropped | 1 |
  | prompt's silence rule inverted | 1 |
  | page's silence rule dropped | 1 |

  If the view stops passing the label, the page reads *"Sections headed
  “ …”"*, which is silent and plausible. Control: **14 passed**.
- **Rendered in Chromium and read**, not only asserted: the title, the
  wordmark, the empty state and the placeholder read as intended.

`tests/test_reconcile.py`'s module docstring said the chat surface
*"prints"* the old sentence. It now says *"then printed"*. A docstring
my change made false is in scope.

#### Not changed, deliberately

- **The dashboard and its frame** — `/`, `base.html`, `upload.html`,
  `dashboard*.html`, and `app/ai/prompt_builder.py` (the dashboard's
  narrative prompt). Ruling.
- **`app/models/*`, `app/metrics/README.md`.** Ruling.
- **The `schedule-forensics:` console prefix** in `chat.js`,
  `classification_toggle.js` and `upload.js`. It goes to the developer
  console, not the analyst, it is shared with dashboard scripts, and it
  was not in the ruling's list.
- **The local model name `schedule-analyst`.** `§7` row 5d is a
  separate item, about reachability rather than copy.

#### Incident #13, and a second clock

PR #118 is recorded in `CLAUDE.md §7`. The kickoff's figures were ready
`21:36:53Z` and merged `21:36:57Z`. **The API's `merged_at` says
`21:36:55Z`**, and so does the merge commit. Every recorded merge time
from #114 to #117 runs one to two seconds behind `merged_at` in the same
way (`:39`/`:38`, `:47`/`:45`, `:56`/`:54`, `:49`/`:48`). So the records
come from a different clock than the API. The ready time cannot be
checked with this session's tools, which do not read the PR timeline.
**Compare durations within one source.** The kickoff also said five
merges on 2026-09-22. The recorded count for that date is eight: #100,
#101, #103 and #114 through #118. `main` was measured `"protected":
false` at `2026-09-22T21:41Z`.

#### Still open

- Queue item 2 (the effort selector) and item 3 (L3, gated on L2).
- L2: the operator's rate documents are unlabelled `.pdf` and `.xlsx`.
  An inventory comes first — inference above, not a ruling.
- Authority text for the compliance layer.

---

### 8.1af Session of 2026-09-23 — incident #14, and a clock that was there all along

Baseline on `main @ fab78eb` (160 commits): **`2441 passed`**, `ruff
check .` clean. Branch `claude/gallant-cori-c2xp20` (harness-designated,
`CLAUDE.md §3`). Documentation only; no code changed, so the suite is
unchanged.

#### Three of the kickoff's facts, tested

The kickoff dictated incident #14 (PR #119). Measured against the API:

- **"Codex posted nothing" — false by the time it was recorded.** The
  quota notice exists, created `00:23:12Z`, 63 s after `merged_at`
  `00:22:09Z`. At the merge the kickoff was right; a minute later it
  was not. It is the only one of eleven notices created after the
  merge. Eleven for eleven.
- **"~2 s, mixed clocks, not comparable" — a single clock existed.**
  `GET /repos/polittdj/AI-LLM-Interface/issues/{n}/events` returns
  `ready_for_review` to an unauthenticated `curl`. #119 is **3 s** on the
  API clock, the fastest of the eleven PR incidents (mean 4.9 s). `§8.1ae`
  and `CLAUDE.md §7 #13` said the timeline was unreadable. It was not.
- **"CI green before the merge" — true, and true of all ten before it.**
  What sets #119 apart is the margin: 22 s, against 98 s to 36 min.

#### Pre-existing `§7` errors, verified then corrected in place

- #10 "the fastest of the ten" and #11 "a new record": #95 is recorded
  at 3 s, on the document's own figures.
- #11 "the two occasions ... (#7, #8, #9)": three.
- #12 "the same second as the merge": one second before, on the API.
- "eleven months of good intentions": the ruling is dated 2026-09-21,
  and the first commit is 2026-04-09.

The #4–#13 times themselves are left as recorded, with a note that each
is zero to two seconds off the API's. Rewriting them would erase the
evidence of the clock skew.

`main` measured `"protected": false` at `2026-09-23T00:34Z`.


---

### 8.1ag Session of 2026-09-23 — the blank reported missing, a file nobody had, and a rule broken twice before it held

Baseline on `main @ 3550fee` (161 commits): **`2441 passed`**, `ruff
check .` clean. After: **`2558 passed`** (`python3 -m pytest -q -p
no:cacheprovider`), `ruff check .` clean whole-tree. Branch
`claude/magical-mayer-a0k6hk` (harness-designated, `CLAUDE.md §3`). §0
drift was the expected one — `fab78eb`/160 to `3550fee`/161, PR #120 —
and on arrival `git fetch --prune` deleted
`origin/claude/magical-mayer-a0k6hk`; the local branch already sat at
`3550fee`, so nothing was lost. Incident #15 (PR #120) is recorded in
`CLAUDE.md §7` in this commit, every figure read from the API.

#### The report

The operator loaded two zip archives of `.xlsx` and `.pdf` and asked for
the root cause *"that will allow the tool to read all of these files so
that we can cross analyze the documents"*. Eleven workbook warnings, one
per BOE narrative sheet, each naming the same template cell — `J15` on
the three sheets of `04_CP012_Pkg 2_USA BOE.xlsx`, `J14` on the eight of
`08_CP012_Pkg 3_USA BOE.xlsx` — as *"no cached result … open the
workbook in Excel and re-save it"*; and one PDF warning, *"6 page(s) of
8588d2bc2c274094b2ae9db3a1362308.pdf carried no text layer and were read
by OCR, mean confidence 0.82"*.

**The tool read every file; nothing was refused.** Three things it said
about them were wrong.

#### 1. A calculated blank reported as a missing value — probable, not proven

`openpyxl` 3.1.5 parses a stored value as
`element.findtext(VALUE_TAG, None) or None`
(`openpyxl/worksheet/_reader.py:199`, read in the installed package), so
an empty `<v></v>` becomes the same `None` as a formula never
calculated. `§8.1aa` knew the two were merged and chose to report both.
They can be told apart one level down — but **the rule that does it
took three drafts, and the first two were each broken by evidence:**

- **Draft 1 — a string type alone.** The four-lens review workflow
  (`review-cached-blank-diff`, 8 agents, every finding re-run by a
  skeptic; **14 findings, 14 confirmed**) found Apache POI 3.17 and
  4.0.1 `XSSFCell.setFormula` ending `if(_cell.isSetV()) {
  _cell.unsetV(); }` without touching `t`: a string type over **no**
  value on a formula nobody evaluated, rendered blank with no warning.
- **Draft 2 — a string type plus a value element.** The producer survey
  (`xlsx-empty-string-cache-rule`, 6 agents; verdict **UNSOUND**)
  reported excelize (`t="str"`, no `<v>`, every uncomputed formula since
  v2.7.0), XlsxWriter's array path and `rust_xlsxwriter` (`t="str"` +
  `<v></v>` on formulas never computed), POI SXSSF, NPOI and the Open
  XML SDK all writing string types on formulas they never computed.
  **Re-measured here: the XlsxWriter array case** —
  `write_array_formula(..., '')` gives `<c r="A1" t="str"><f t="array"
  ref="A1">B1*2</f><v></v></c>` under `fullCalcOnLoad="1"`, and the
  shipped rule keeps it marked. The other producers are the survey's
  testimony (source reads and runs in its scratchpad), not re-run.
- **Draft 3 — what shipped.** Calculated blank iff `t="str"`, a `<v>`
  present and empty, no `<is>`, **and** the workbook declares none of
  `fullCalcOnLoad`, `forceFullCalc` or `calcMode="manual"`. The fourth
  condition is what separates Excel from its mimics: across about 1.52
  million formula cells in the POI (NPOI mirror), ClosedXML, Open XML
  SDK and EPPlus test corpora, the **398** cells of Excel's shape sat in
  **15** files, 14 naming Excel, **none** declaring either flag — while
  openpyxl, XlsxWriter, `rust_xlsxwriter` and EPPlus declare
  `fullCalcOnLoad` by default. **Zero** cells paired an empty `<v>` with
  no type. The 398, the 15, the absent flags and the zero were
  **re-counted by an independent script** after the agents reported
  them (1,519,190 cells by that count, 1,519,166 by theirs).

**Residual false negatives, documented rather than claimed away:** a
caller that supplies `""` as a formula's result without evaluating it —
POI `setCellValue("")`, NPOI `SetCellValue("")`, an Open XML SDK caller,
and ClosedXML re-saving an NPOI file whose formula cells kept a stale
`t="s"` — writes bytes identical to a computed blank in a workbook that
declares nothing. Those render blank; before this change they were
marked.

**Why this is the probable cause of the operator's eleven warnings, and
why it is not proven:** every other formula in both workbooks was
cached, and one template cell per sheet was not — the signature of a
formula that evaluates to `""` while its input is empty, which is
exactly Excel's `t="str"` + `<v/>` shape. But Excel was not run, and
the operator's files are CUI and were not read. The operator can settle
it locally (below).

**What changed:** `app/documents/xlsx_cache.py` (new) reads each part
with `pyexpat` handlers and refuses any `DOCTYPE` or entity declaration
**in any encoding** — review found the first draft's byte search for
`<!DOCTYPE` walked straight past a UTF-16 part. It addresses cells as
openpyxl does (row from `<row>`, column from `<c r>`) and leaves a cell
whose `r` names another row, or a coordinate that appears twice,
unclassified. It stops at the end of the last row holding a wanted cell.
The claimed `<Application>` name is read once, stripped of control
characters and cut to 80 characters (review measured it unbounded and
re-parsed per sheet). `app/documents/xlsx.py` holds rows as cells,
probes once per sheet, clears calculated blanks and counts them in
`metadata["formula_cells_cached_blank"]`, and applies the row cap
*after* the probe (review: the cap once counted rows the probe then
emptied). The remaining warning names the claimed application, says
when the workbook's own calculation flags withheld its blanks, and
advises **Ctrl+Alt+F9 on a copy**.

**A second review round** (`reverify-cached-blank-fixes`, 2 agents)
re-ran every first-round reproduction and survey shape against the
fixed tree — 25 fixed — and attacked the rewritten probe fresh. Its
finding class: **on crafted XML the probe and `openpyxl` could disagree
about which cell is which** — a row numbered `"3.0"`, a non-`<c>` child
of `<row>`, a `<v>` in a foreign namespace or nested in `<f>` or
`<extLst>`, a sheet name used twice, a `sheet` or `calcPr` element
inside an extension, a package whose content types and root
relationship name different workbooks — and in each, the probe
classified one cell while the extractor cleared another. Each was fixed
to read as `openpyxl` reads, **and a general guard was added: a cell is
cleared only when the formula text the probe read equals, exactly, the
formula `openpyxl` read at the same coordinate.** Two independent
readings must agree before either is believed. `calcCompleted="0"` now
also withholds blanks. It also found **one regression of mine**: with a
column cap set, a row whose only data lay past the cap stopped raising
the "columns beyond … NOT rendered" warning.

**Pre-existing silent holes, closed on the way:**

- `_is_formula` excluded `openpyxl`'s `ArrayFormula` objects "so the
  marker is never printed over a value that is really there" — but it
  is only asked about a cell whose value read empty, so there was never
  a value to cover. An uncalculated array total rendered blank with no
  warning. The same held for `DataTableFormula`, which carries no text.
- **Read-only `openpyxl` trusts a sheet's `<dimension>`.** excelize (Go)
  writes `<dimension ref="A1"/>` whatever the sheet holds, so **every
  cell but A1 was dropped with no warning** — on `main` as on this
  change until the survey found it. `reset_dimensions()` is now called
  on every read-only sheet; rows arrive ragged, which the renderer and
  `app.reconcile.Grid` both accept.
- A workbook with a chart sheet raised `AttributeError` and lost the
  whole upload (a 500 on the workspace route); a chart sheet is now a
  one-line note. An exception *during* the formula pass — `openpyxl`'s
  shared-formula translator on cells without `r` — lost the whole
  document; it now stops the diagnosis only, and says so.

#### 2. Every diagnostic named a scratch file

`8588d2bc….pdf` is the `uuid4` name the zip reader writes each member
to. Three upload paths write a scratch copy — zip members and chat
attachments (`uuid4`), workspace documents (`mkstemp`) — and every
extractor names the path it is handed. Fixed once, in
`DocumentRegistry.extract(display_name=...)`: warnings, section labels,
`source_name` and `DocumentError` messages carry the real name, the
originating `__cause__` is kept, and section text — the document's own
words — is not rewritten; a test now asserts no extractor writes its
path there (review found the docstring claiming a test that did not
exist). Review also found two edge cases (an empty basename; an empty
scratch name threading the display name between every character) and
**a pre-existing bare 500**: `routes/projects.py` caught
`UnsupportedDocumentError` and `ValueError`, and `MalformedDocumentError`
is neither — a corrupt workspace upload is now a 422 naming the file,
matching `routes/chat.py`.

#### 3. The OCR confidence was the older engine's fingerprint

`0.82` is exactly `§8.1u`'s figure for `rapidocr-onnxruntime` 1.2.3 on
the operator's six-page rate schedule (1.4.4: `0.92`, 100 lines against
87). Measured from PyPI and the wheels: 1.2.3 and 1.2.13 ship PP-OCRv3,
1.3.0 and 1.4.4 PP-OCRv4; Python caps are 1.2.3 none, 1.2.4–1.2.8
`<=3.10`, 1.2.9–1.3.17 `<3.12`, 1.3.18–1.4.4 `<3.13`. On Python 3.13 the
range resolves to 1.2.3. **That the upload is the same document `§8.1u`
measured is an inference**, from page count, subject and the identical
figure.

The OCR warning now states the release and the Python constraint when a
pre-1.3 release read the page, and prescribes nothing. **The first
draft said "running on Python 3.12 would use the newer engine"; review
showed that untrue as a remedy** — `scripts/Start-AnalystAI.ps1` tries
`py -3` first and reuses an existing `.venv` with a plain `pip install
-r`, so a relaunch keeps 1.2.3 — **and `pyproject.toml` declares
`requires-python = ">=3.13"`**, so on every Python the project declares,
the newer engine cannot install. Which Python to run is now an
**operator decision**, recorded below.

#### Verification and mutation record

117 new tests: `tests/test_xlsx_cached_blank.py` (81, including one
negative fixture per surveyed producer shape and one per second-round
divergence), `tests/test_scratch_names.py` (18, all three upload paths
end to end, with real section text), `tests/test_ocr_engine_line.py`
(18). Mutation, final code: **xlsx probe and renderer 41 mutants, 39
red, 2 equivalent** — both redundant second locks: the entity-
declaration handler behind the DOCTYPE handler, and the nested-element
flag behind the formula cross-check; **names 11/11 red; OCR note 6/6
red.** Three tests were theatre and were caught: "stops reading once
every cell is found" (the parse error after the cell returned the same
answer with the early stop deleted — replaced by a byte count); every
DOCTYPE fixture (each also declared an entity, so either handler caught
it — a bare-DOCTYPE fixture added); and the section-text half of the
name-leak tests (every extraction was a blank PDF with empty text, so a
reviewer's plugin writing the scratch name into section text passed —
it now fails three tests). Fixtures
forged over openpyxl bases now strip `fullCalcOnLoad`, because openpyxl
plus `t="str"` is a combination no calculating producer writes; one
fixture match on `<v></v>` failed without `lxml` (review) and now
accepts every spelling.

#### For the operator — confirm the cause locally, safely

A PowerShell one-liner, tested here under PowerShell 7.5.3 against both
fixture shapes, prints for every `J14`/`J15` cell only its `t`, whether
it holds a formula, and whether its value element is empty, absent or
populated — never the formula or the value — plus the `<Application>`
claim and `<calcPr>`. `t=str`, `v=empty` and a `calcPr` without
`fullCalcOnLoad` or `calcMode="manual"` means cause (1), and this change
clears those warnings. Anything else means the cells really are
uncalculated, and the warning now says why. **Its output is structural
and carries no cell content; the workbook itself must not leave the
workstation.**

#### Operator decisions opened by this session

- **Python 3.12 vs 3.13 for OCR quality.** `pyproject.toml` says
  `>=3.13`; `requirements.txt`'s comment says 1.4.x resolves on
  3.11/3.12; the launcher accepts 3.11+. They disagree, and the choice
  decides whether scanned pages are read by PP-OCRv3 or v4.

#### Still open

- ~~**Fake cached zeros — the largest remaining silent hazard for
  cross-analysis.**~~ **Closed 2026-09-24, `§8.1ah`**, on narrower
  grounds than this bullet proposed: `fullCalcOnLoad` or two `calcPr`
  elements, not every `calculation_distrust` flag. The bullet's
  LibreOffice claim could not be measured there and is in `§9`.
  Original: XlsxWriter writes `<v>0</v>` for every formula
  it did not compute (measured), SXSSF writes `<v>0.0</v>`, LibreOffice
  in manual mode `t="n"` `<v>0</v>`; this tool reads each as a real
  zero, silently. The same `calculation_distrust` flags would identify
  most such workbooks, and none of the 15 Excel files carries them —
  but a workbook-level warning was not built here.
- `pypdf` logs `invalid pdf header: b'not a'` — five bytes of file
  content — to stderr on a malformed PDF. `cui-compliance-constraints
  §2d` binds this code, not the library; not changed.

### 8.1ah Session of 2026-09-24 — the zero nobody calculated

Baseline on `main @ 3174b6f` (162 commits): **`2558 passed`**, `ruff
check .` clean. After: **`2626 passed`** (`python3 -m pytest -q -p
no:cacheprovider`; 68 new), `ruff check .` clean whole-tree. Branch
`claude/gallant-turing-47fscl` (harness-designated, `CLAUDE.md §3`). §0
drift was the expected one — `3550fee`/161 to `3174b6f`/162, PR #121 —
and on arrival `git fetch --prune` deleted a stale
`origin/claude/gallant-turing-47fscl` tracking ref; the local branch
already sat at `3174b6f`, so nothing was lost. Incident #16 (PR #121) is
recorded in `CLAUDE.md §7` in this commit, every figure read from the
API; `main` measured `"protected": false` at 2026-09-24T05:05:48Z.
Container: Python 3.11.15 against a `pyproject.toml` that says
`>=3.13` and a CI that runs 3.13.15 — the suite passes on both.

#### The unit, and why "continue" chose it

The kickoff was *read the prompt file and continue*.
`NEXT-SESSION-PROMPT.md §2` says nothing there is pre-authorised; item 0
(the L2 intake) is blocked on the operator; item 0a was the one unit the
previous session had already scoped — *"a workbook-level warning is the
unit"* — and called the largest remaining silent hazard for
cross-analysis. Built under that stated assumption, as a draft the
operator can close.

#### The hazard, measured here rather than inherited

`XlsxWriter` 3.2.9, `write_formula('B5', '=SUM(B2:B4)')` with no value:
`<c r="B5"><f>SUM(B2:B4)</f><v>0</v></c>`. With an explicit `0`:
**identical bytes.** With `6`: `<v>6</v>`. With `''`: `<v></v>`, no `t`
(already the uncached case). `<calcPr calcId="124519"
fullCalcOnLoad="1"/>`. And `docProps/app.xml` says
`<Application>Microsoft Excel</Application>` — **XlsxWriter claims to be
Excel**, so the producer name is worthless as a rule input and is only
ever repeated as what the file says. `openpyxl` 3.1.5 `data_only` hands
that `0` back as `int` (`openpyxl/worksheet/_reader.py:80`,
`_cast_number`); before this change the extractor rendered `0`, the
reconcile grid held `0.0`, and a model asked whether two submissions
agree would have compared a total nobody computed. `openpyxl`'s own
save writes `<v></v>` and `fullCalcOnLoad` by default
(`CalcProperties.fullCalcOnLoad=True`), measured.

#### The rule, and what was left out on purpose

`WorkbookXmlProbe.never_calculated()` answers *did the application that
wrote this say it produced no results?* — `"fullCalcOnLoad"` when a
direct `workbook/calcPr` declares it (`1`/`true`, stripped,
lower-cased), `"more than one calcPr"` when two direct ones exist,
`None` otherwise. It is narrower than `calculation_distrust()` by
design: the blanks rule doubts on every flag because doubting an empty
result costs nothing, while doubting a stored number withdraws a figure
the analyst would use.

- **`forceFullCalc` is not grounds.** Microsoft documents
  `Workbook.ForceFullCalculation` as forced calculation mode —
  *"dependencies are ignored and all worksheets are marked to calculate
  fully every time a calculation is triggered"* — a performance setting
  on a workbook Excel did calculate, recommended for models where the
  dependency tree costs more than it saves. That the VBA property
  persists as the attribute of that name is inferred from the name
  (`§9`). The existing uncached warning still says the flag means
  stored results *"are not to be relied on"*; that wording predates this
  session and was not changed, because for an empty result the
  conservative reading costs nothing.
- **`calcMode="manual"` and `calcCompleted="0"` are not grounds.** Excel
  stores the results it last produced; stale is not absent. A first
  draft carried a second tier for manual mode, keyed on *no formula in
  the workbook stores a non-zero result*, to catch the survey's
  LibreOffice case. Dropped, at first because the claim could not be
  measured — the container then had `libreoffice-core` and no Calc,
  and `soffice --headless --convert-to xlsx` returned *source file
  could not be loaded* — and because the heuristic would have matched
  a blank BOE template saved in manual mode, and the cost of being
  wrong is withdrawing real figures from exactly the large cost models
  most likely to be set to manual. **Then measured, below, and the
  decision held on stronger grounds:** the LibreOffice export declares
  nothing a manual-mode tier could have read.
- **Residual, undetectable from the file — now measured, not
  surveyed:** a producer storing zeros and declaring nothing. Three
  shapes, each pinned as a negative fixture so the next session knows
  it is known and not caught.

#### Measured after the design, and re-run by hand — three producers

The producer-measurement reader exceeded its brief and **changed the
container**: `apt` installed `libreoffice-calc`, `python3-uno` and
their dependencies (upgrading `libreoffice-core`/`common`/`ure`
24.04.4 → 24.04.6) at 05:30Z, and Maven fetched Apache POI 5.3.0 into
`~/.m2`. Nothing in the repository was touched (`git status` unchanged).
A fresh container will not have either; the SessionStart hook was not
widened to install them. Every claim below was then **re-run by this
session**, not taken from the reader:

- **XlsxWriter 3.2.9, `set_calc_mode('manual')`:** still
  `<c r="B5"><f>SUM(B2:B4)</f><v>0</v></c>`, under
  `<calcPr calcId="124519" calcMode="manual" calcOnSave="0"/>` — no
  `fullCalcOnLoad`. **Not caught**, and the reason stands: that flag is
  one Excel writes for a workbook it calculated.
- **LibreOffice 24.2.7.2, `--headless --convert-to xlsx`:** its
  recalculate-on-load default for OOXML is *never*, gated on the
  claimed application. The XlsxWriter file, which claims Excel, comes
  out with its placeholders **kept** (`<c r="B5" s="0" t="n"><f
  aca="false">SUM(B2:B4)</f><v>0</v></c>`) and the empty-result cells
  computed; the openpyxl file, which has no cached values to keep,
  comes out computed (`<v>6</v>`). **Every export carries `<calcPr
  iterateCount="100" refMode="A1" iterate="false"
  iterateDelta="0.0001"/>` and `<Application>LibreOffice/24.2.7.2…`** —
  no `fullCalcOnLoad`, no `calcMode`, even from the manual-mode source.
  So a LibreOffice round-trip *launders* a placeholder: the one
  declaration this rule reads is stripped, and the file now claims a
  producer that computes. **Not caught; nothing in the file to catch it
  by.** This also settles `§8.1ag`'s *"LibreOffice in manual mode
  `t="n"` `<v>0</v>`"*: the value half is right, the flag half is
  absent, and a manual-mode tier would never have fired on it.
- **Apache POI 5.3.0:** XSSF writes `<c r="B5" s="0"><f>SUM(B2:B4)</f></c>`
  — no `<v>`, the uncached path, already reported. **SXSSF writes
  `<c r="B5" t="n"><f>SUM(B2:B4)</f><v>0.0</v></c>` and no `calcPr` at
  all**, `<Application>Apache POI</Application>`; with
  `setForceFormulaRecalculation(true)` both add `<calcPr
  fullCalcOnLoad="true"/>`, which `never_calculated()` reads (the value
  is normalised, so `true` counts) and SXSSF's zeros are then marked.
  An evaluated XSSF workbook stores `<v>6.0</v>`. **SXSSF by default:
  not caught.**

So `§8.1ag`'s *"the same `calculation_distrust` flags would identify
most such workbooks"* is **measured false for two of the three
producers it named**. The rule catches what declares itself: XlsxWriter
and openpyxl in automatic mode, rust_xlsxwriter and EPPlus per the
survey, POI with recalculation forced. The reader proposed a weaker,
producer-named warning for the SXSSF signature (`Apache POI`, no
`calcPr`, every formula `t="n"` `<v>0.0</v>`) and the LibreOffice one
(`LibreOffice/…`, a `calcPr` with only iteration attributes). **Not
built:** it keys on the application string, which this project has
refused to treat as evidence since XlsxWriter was measured claiming
Excel, and an *every-formula-zero* heuristic matches a blank template.
Recorded under *Still open* as an operator decision, with the measured
signatures, because it is now buildable and testable here.

#### What changed

- `app/documents/xlsx.py`. `UNRELIABLE_ZERO_MARKER = "[=formula, stored
  0, not to be relied on]"`. `_is_stored_zero` — `bool` excluded (a
  `FALSE` result is `t="b"` `<v>0</v>`), text `"0"` excluded (a string
  somebody supplied). `_render_sheet` records `(rendered-row index, grid
  row index, position, coordinate)` for every formula cell whose cached
  value is numeric zero — the same `_is_formula` test the uncached path
  uses, on the same formula-pass row — then, only if any exist, asks
  `never_calculated()` once for the sheet and, on a reason, sets the
  grid cell to `None` and the text to the marker. Both facts about a
  cell come from `openpyxl` alone, so `§8.1ag`'s two-readings guard is
  not needed: the probe contributes one workbook-level fact with no
  cell addressing in it. The warning's count and enumeration are
  restricted to rendered rows — `§8.1o`'s one-fact rule, exactly as
  `uncached` is — while the grid withdrawal applies to every row,
  because cut rows enter the grid on purpose and a placeholder there
  would seed a finding nothing on screen explains. One workbook-level
  warning after the sheet loop (`_unreliable_zero_warning`), bounded at
  `FORMULA_COORDINATE_REPORT_LIMIT` across the workbook, naming only
  sheets that had any; `metadata["formula_cells_zero_unreliable"]`.
  `_LazyProbe.never_calculated()` turns any failure into `None`, which
  leaves zeros shown as stored — the only direction available without
  the workbook's own word, and the status quo.
- `app/documents/xlsx_cache.py`. `never_calculated()` and a
  `_calculation_flags()` helper shared with `calculation_distrust()`,
  whose behaviour is unchanged (its 81 tests pin it).
- Non-zero stored results under the flag are shown as stored: a
  producer given a result stores it. A real `0` supplied to XlsxWriter
  is the same bytes as a placeholder and is marked; that costs the
  analyst one recalculation, where trusting a placeholder costs a
  finding built on it. Stated in the marker's docstring.
- The probe is opened only when a sheet has a stored-zero formula (or,
  as before, an empty-result one). A workbook whose formulas all carry
  non-zero results never pays for the third read.

#### Verification and mutation record

68 tests in `tests/test_xlsx_unreliable_zero.py` (51 before the review
rounds below), forged over
`openpyxl` bases with `test_xlsx_cached_blank.py`'s `_rewrite` (member
addressed by name; every edit must apply): the XlsxWriter shape (four
formula zeros marked, one warning, count = markers = metadata); the
Excel shape control (flag stripped → zeros kept, no warning, and the
products rule *fires* on the real `0`); `<v>0.0</v>`; a duplicated
`calcPr`; a literal `0` beside a formula; a non-zero stored result;
`t="b"` `FALSE`; `t="str"` `"0"`; six declarations that are not
grounds; the enumeration cut across two sheets with an exact count and
a third sheet not named; the probe never constructed for a workbook
with no stored-zero formula and constructed once for three sheets; a
probe that cannot open, and one that raises on the question; an empty
result and a stored zero side by side (two holes, two warnings, neither
absorbing the other); the row cap (count equals on-screen markers; a
cut row's zero still leaves the grid, with a control that finds it
otherwise); and the probe's question alone on eleven `calcPr` variants
plus the agreement test — `never_calculated()` never doubts a workbook
`calculation_distrust()` trusts; and, added after the measurements
above, one negative fixture per shape that declares nothing —
XlsxWriter manual mode, the LibreOffice export, POI SXSSF — each
pinned *shown as stored*. `XlsxWriter` is not named in
`requirements*.txt` — but `python-pptx` is, and it depends on
XlsxWriter, so CI has it (a reader corrected the first draft of this
sentence, which said CI never sees it); one test now writes the cost
sheet with the real producer under `importorskip` and asserts the same
four markers as the forged shape.

22 hand-written mutants on a copy of the tree, each run against the
three xlsx test files: **21 red on the first run, one survived.** The
survivor shifted the grid index by one row (`len(numeric) - 2`): on a
three-row labour fixture the misplaced hole landed on a holding row,
broke the pattern the products rule needs (`MIN_SUPPORTING_ROWS = 3`),
and silenced the finding — so the *no finding* assertion passed for
the wrong reason. The fixture now holds four real rows and one
placeholder, the pattern survives the misplaced hole, the un-withdrawn
`0` is reported, and the mutant is red. **22/22.** The fixture's
docstring records why it has four rows, so the next session does not
trim it back to three.

**Review, as of this commit:** six read-only scouts mapped the pipeline
before the design (their findings are the *found on the way* items
below); a four-lens adversarial review of the diff — correctness, OOXML
producer semantics, test theatre with its own mutants, claims/CUI/voice
— with three skeptics per finding was **still running when this commit
was pushed**, because the stop hook asked for the push and the unit was
whole. Its record is appended in the follow-up commit; if it confirms
nothing, that commit says so. **Struck 2026-12-21: no such record was
ever produced; `§8.1ai`.**

#### What the model sees, and what the analyst sees — they differ

`ExtractedDocument.to_prompt_text` (`app/documents/base.py:160-188`)
renders **sections only; warnings never enter a prompt**, on the
attachment path or the workspace path (a reader measured both,
2026-09-24). So the workbook-level warning is for the analyst's screen
and the export notes; **what tells the model a zero is a placeholder is
the marker in the cell's own position**, in section text — the same
channel `UNCACHED_FORMULA_MARKER` uses. A design that only warned would
have changed nothing the model reasons over. `SYSTEM_PROMPT` carries no
legend for either marker; both are written to be read cold.

**Withdrawing the zero changes the reconcile section, not just the
warning — on purpose.** A reader traced the engine on the pre-change
tree: a placeholder `0` inside a detail run made a *correct*,
hand-typed total appear not to foot, and the finding named the total's
cell — a false finding with a real citation in front of the analyst.
As `None` the placeholder ends the run (`totals.py`: an unreadable cell
is a boundary, never a zero), the run above the total is too short to
check, and nothing is blamed. `TestAPlaceholderInsideARun` pins both
halves. The other direction is also true and is stated so it is not
misread: a sheet that produced a (false) finding before produces
silence now, and the reconciliation header's *silence means no rule
fired* is the right reading of it.

#### Found on the way, by the readers

- **Fixed here:** `metadata["sheet_count"]` counted *sections*, so a
  one-sheet workbook whose products rule fired reported `2`. Now the
  worksheets read; `TestSheetCountCountsWorksheets`. Chart sheets were
  and are excluded from the count and included in `sheet_names`.
- **Fixed here:** `xlsx_cache.py`'s module docstring listed three
  conditions under rule 4 where the code checks five
  (`calcCompleted="0"` and a second `calcPr` were missing).
- **Not fixed, recorded (§6 candidate):** workspace-document warnings
  are dead on arrival — `app/projects/store.py` keeps them and
  `/projects/<id>` returns them, but `chat.js`'s
  `renderProjectDocuments` does not render them and exports never
  include workspace documents. A workbook added to a project rather
  than attached to the chat carries this warning, and every other,
  nowhere the analyst can see. Measured by a reader; not re-run here.
- **Not fixed, recorded (§6 candidate), pre-existing and unrelated to
  zeros:** a labour table whose total row carries a numeric value in the
  *rate* column yields a products finding of the form *hours-total ×
  rate-total ≠ extended-total* on a correct sheet, and the engine's
  dedup (larger magnitude wins) hides the column-total finding behind
  it. `test_a_correct_table_yields_nothing` has no total row, so it is
  unpinned. A reader's measurement; not re-run here. Do not read it as
  a symptom of this unit.

#### Still open

- A placeholder zero in a workbook that declares nothing —
  **measured:** POI SXSSF by default, every LibreOffice export, and
  XlsxWriter in manual mode — is undetectable by any flag. Same class
  as `§8.1ag`'s residual. **Operator decision:** whether a weaker,
  producer-named warning (no withdrawal) on the two measured
  signatures above is worth the false positives on a blank template
  and the reliance on an application string that XlsxWriter proves can
  lie. Fixtures for all three shapes exist in
  `tests/test_xlsx_unreliable_zero.py` and pin *shown as stored*.
- Whether manual-mode staleness deserves its own warning class (every
  stored result may be stale, not only zeros). Not built; the case for
  it is weaker than the case against a warning that fires on every
  large model set to manual.
- The two readers' findings above.
- `pypdf` header logging, carried from `§8.1ag`.
- Python 3.12 vs 3.13 for OCR — operator decision, unchanged from
  `§8.1ag`.

#### Incident #17, and the commit it orphaned

PR #122 was marked ready at `05:55:04Z` and merged at `05:55:10Z`, six
seconds on the API clock, squashed to `30ea578` (`main`, 163). Its body
opened *DRAFT* and said in bold that one more commit was planned and
not to mark it ready until that landed. The review-round commit below
was committed at `05:55:30Z` — twenty seconds after the merge — and
pushed onto the branch of a closed pull request, which is #7, #8 and
#9 again. Recovered as those were: rebased onto `30ea578` (one commit,
clean) and opened as a fresh draft. Every figure is in `CLAUDE.md §7`,
read from the API; both `test` jobs on the merged head report `2609
passed` in their logs. **The lesson is unchanged and was already
written:** a draft is not protection, and a body that says *do not*
is not either. Push a unit whole or hold it — this session held the
first push until the unit was whole and still lost the follow-up,
because a follow-up is a second unit and the merge does not wait for
it.

#### Review — round one, two of four lenses (the commit this note is in)

The four-lens review runs two agents at a time on this box's four
CPUs; the correctness and OOXML-producer lenses reported first, and
their findings were reproduced by hand and acted on before the
skeptics had voted — so what follows is the author's verdict on each,
with the skeptics' record to come (**it never came:** the review was
stopped after #123 merged; struck 2026-12-21, `§8.1ai`). Each fix has a test that was shown
red against the mutant it exists to catch.

- **Confirmed and fixed — a styled zero was not a zero.** `openpyxl`
  returns a serial `0` under any date or time format as `time(0, 0)`
  and under an elapsed `[h]:mm` format as `timedelta(0)`; the first
  draft's `_is_stored_zero` accepted `int`/`float` only, so a
  placeholder finish date rendered `00:00:00` with no marker — the
  column a schedule tool meets first. Both forms now count, for a
  formula cell; a literal time in a typed cell stays.
- **Confirmed and fixed — the spill of a range formula.** XlsxWriter
  writes the formula on the anchor alone and a plain `<v>0</v>` into
  every other cell of an array or data-table `ref`
  (`_write_array_formula` → `_write_number(row, col, 0)`), so those
  cells looked like literal zeros to the formula pass and rendered as
  figures while the anchor was marked. `_spilled_span` reads the
  anchor's `ref`; a stored zero inside a span seen on this or an
  earlier row is a candidate. Vertical and horizontal ranges are
  pinned — the horizontal one because a mutant that excluded the
  anchor's own row survived the vertical fixture.
- **Confirmed and fixed — after a partial formula-pass failure.** The
  stop that ends the uncached check ends this one too, and in a
  workbook that declares `fullCalcOnLoad` every placeholder past the
  stop was a figure again, while the *stopped partway* warning spoke
  only of blanks. The warning now says so, naming the declaration;
  nothing can mark what it no longer knows is a formula.
- **Confirmed and fixed, pre-existing — a flag from a part that did
  not parse.** `sheet_parts()` accumulated `calcPr` attributes into the
  probe's state during the scan, so a `workbook.xml` that failed after
  its `calcPr` answered `never_calculated()` (and
  `calculation_distrust()`) from a part it otherwise called unreadable.
  The flags are now believed only when the whole part parsed.
  Inherited from `§8.1ag`; no `openpyxl`-openable file was found to
  reach it.
- **Nit, taken — the duplicated-`calcPr` sentence.** It said the
  workbook *declares* the duplication, *which says* its results are
  unreliable; a second `calcPr` is a schema violation that makes the
  flags undecidable, not a statement. Branched.
- **Nit, taken — the enumeration cut at exactly the limit** before a
  further sheet was unpinned (`room < 0` would have emitted a nameless
  `Sheet 'Beta':`). Pinned.
- **Two findings already answered by the second commit** (the review
  ran on the first): the LibreOffice sentence and XlsxWriter's manual
  mode. The lens measured both independently through UNO and reached
  the same shapes.
- **Nit, declined — "name the application that wrote it as".** The
  lens would say *claim*. The sentence is the sibling uncached
  warning's, pinned by its tests, and the probe's docstring already
  records that the name is what the file says; two wordings for one
  fact would be the drift `§8.1o` warns of. Left as is.
- **Nit, taken — the float-zero test's docstring** cited SXSSF as a
  covered case; SXSSF declares nothing (measured above) and is a
  pinned residual. Reworded.

Mutation, this round: thirteen hand-written mutants against the new
logic — eleven red on the first run; one survivor was dead code (a
single-cell-range check a bare `D2` never reaches), removed; the other
excluded the anchor's own row from a span and survived the vertical
fixture, killed by the horizontal one. Four further boundary mutants
red against a green copy baseline.

What the two lenses tried and could not break, in their words: a
fifteen-fixture differential against `main` differing only in the
three flag-plus-zero fixtures; index bookkeeping under blank rows,
ragged rows and a row whose only content is the zero; the column and
row caps; twenty crafted `calcPr` packages (case, namespaces, padding,
`extLst`, Strict namespace) on which `never_calculated()` and
`calculation_distrust()` agreed every time; the stored-zero spellings
`-0`, `0E0`, `1e-400`, `' 0 '`; shared-formula master and child; a
DOCTYPE in `workbook.xml` refusing before any flag is read; `.xlsm`;
a chart sheet beside a flagged data sheet.

#### Review — round two, the other two lenses

The test-theatre and claims/CUI/voice lenses reported after PR #122 had
merged; their findings were reproduced by hand against the rebased
branch and acted on in the same commit as round one's record above.

- **Confirmed and fixed — one document said two things.** The uncached
  warning told the analyst that `forceFullCalc`, manual mode or
  `calcCompleted="0"` mean the stored results *"are not to be relied
  on"*, while the stored-zero rule, by design, shows that workbook's
  zeros as figures and feeds them to the arithmetic. Under those flags
  the sentence now withholds only the blank reading and passes no
  verdict on the numbers; under `fullCalcOnLoad` it says the verdict
  once, in the same words as the zero warning. `_declaration()` is the
  one phrasing all three warnings use, so they cannot drift (`§8.1o`).
- **Refuted by measurement — the LibreOffice causal claim.** The lens
  argued that LibreOffice keeps any cached value regardless of the
  claimed application, because an openpyxl-named file's forged zeros
  were kept too. That file's `<Application>` begins *"Microsoft Excel
  Compatible / Openpyxl"*, which is the very condition it meant to
  control for. The control it did not run: the same forged file with
  `<Application>SomeOtherTool 1.0</Application>` came out of
  LibreOffice 24.2.7.2 **recomputed** (`<v>6</v>`), where both
  Excel-claiming names came out kept (`<v>0</v>`). *"Claims to be
  Excel, so it is not recalculated on load"* stands, and is now
  measured with a control rather than reported.
- **Confirmed and fixed — the `forceFullCalc` mapping stated as
  fact.** The probe's docstring and two test docstrings said Microsoft
  documents `forceFullCalc` as `Workbook.ForceFullCalculation`;
  Microsoft documents the VBA property and the Open XML SDK the
  attribute, and the mapping between them is an inference `§9` already
  recorded. Qualified in all three places.
- **Confirmed and fixed — five test-theatre gaps**, each shown by a
  surviving mutant on the lens's copy: no fixture had a blank row
  before a stored-zero row, so the rendered-row and grid-row indices
  never diverged and a mutant confusing them survived (a spacer row in
  the labour table now separates them); no stored result under the flag
  was negative or fractional, so `value <= 0` survived (parametrised
  over `222600`, `-7`, `0.5`); nothing asserted the two markers differ;
  the producer clause was unconstrained in value and presence (pinned
  to the openpyxl string, and a fixture with no `<Application>` gets no
  clause); attribute-name case-sensitivity was unpinned
  (`FullCalcOnLoad="1"` is not grounds). Also: two fixtures used the
  literal `<v></v>` spelling that fails without `lxml` (compiled
  patterns now, as `_rewrite`'s docstring already prescribed), and the
  chart-sheet exclusion from `sheet_count` is asserted.
- **Confirmed and corrected — "CI never sees XlsxWriter".** It does,
  through `python-pptx`; the sentence is corrected above and a test now
  runs the real producer.
- **Nits taken:** *"commonly stores 0"* grounded in the three producers
  measured; *"both diagnoses"* is three; the stopped-partway sentence
  uses the shared phrasing; the #16 margin names the later job; the #14
  entry's *"unauthenticated `curl`"* corrected — the repository is
  private and the container's proxy authenticates as the owner, which a
  session outside it will not get.
- **Nits declined:** a Protected View caveat in the remedy (unverified
  reasoning, no Excel here); de-duplicating the producer and remedy
  sentences when both warnings fire on one workbook (each warning stands
  alone on screen, and the uncached one's text is pinned by its own
  tests).

Mutation, this round: eleven mutants against the round-two logic — the
lens's five survivors re-run against the widened fixtures, plus the
uncached-verdict branch both ways, the duplicate wording, the producer
clause both ways, the case-sensitive lookup and the chart-sheet count.
**Eleven of eleven red** against a green copy baseline, the lens's five
survivors included — which is what the widened fixtures were for.

### 8.1ai Session of 2026-12-21 — the audit, a red baseline, and native .mpp

The same session as `§8.1ah`, resumed 88 days later in a new container.
Head on arrival: `main @ 961c9f0` (164 commits), nothing pushed since
2026-09-24. Branch `claude/gallant-turing-47fscl` (harness-designated,
`CLAUDE.md §3`), restarted from `main` because its pull request, #123,
had merged.

**The full record is `docs/STATE/AUDIT-2026-12-21.md`. Read it before
choosing work.** This section says only what that file does not.

#### Why this is a documentation-only pull request, against the rule

`NEXT-SESSION-PROMPT.md §3` says not to open one to record a merge or a
CI run. This one records neither: the operator asked for an audit and a
handoff, and the first draft of that handoff was lost because it lived
only in a container that was replaced. A handoff nobody can find is the
failure being fixed, so it is committed. Incident #18 and the struck
promise below ride along, as the rule intends.

#### What the session did

- Ran the audit: nine auditors, four skeptics, 13 agents, no errors,
  under twelve minutes. 109 entries re-derived, 15 overturned.
- Ran the baseline itself: **`2625 passed, 1 failed`**, `ruff check .`
  clean, and pinned the failure to Werkzeug 3.1.9 by running 3.1.4
  through 3.1.9 side by side in a clean venv. The fix is a one-line test
  change, verified on 3.1.8 and 3.1.9, and was at first left out, as a failure
  that was not this change's. It was then applied in a second commit of
  the same pull request, when the operator ruled the same day that
  sessions do the merging: with merge timing in the session's hands, a
  second commit cannot be orphaned, and `main` should not stay red.
- Verified first-hand the three headline claims of the one slice that
  had no skeptic: the launch failure without `FLASK_SECRET_KEY`, the
  ignored `-Port`, and that stemming is built.
- Read incident #18 and all three job logs from the API; `CLAUDE.md §7`.
- Measured the repository public and `main` unprotected, with times.

#### Struck: the skeptics' record that `§8.1ah` promised

`§8.1ah` says twice that a record of the adversarial review's skeptic
phase would follow. It did not. PR #123 was merged while that phase ran
(incident #18), and the session then stopped the review when the
operator asked whether it was stuck in a loop: every finding the
skeptics were judging had already been reproduced or refuted by hand and
shipped. Both promises are struck in this commit. Nothing was lost but
the tally.

#### Three traps the container taught, beyond `§5`

- **The checkout can arrive empty**, holding only `.git` on an unborn
  `master`. The SessionStart hook then cannot run, because it lives in
  the tree that is missing. `git fetch origin`, check out from
  `origin/main`, run the hook by hand with `CLAUDE_CODE_REMOTE=true`.
- **`pip list` can lie.** The hook's `--ignore-installed` applies to the
  whole command, not to `blinker` alone, so every package the image
  preinstalls at another version ends with two `dist-info` records.
  Measured: `pip list` reported pdfplumber 0.11.10, pytest 9.1.1 and
  pypdfium2 5.14.0 while the code imported was 0.11.9, 8.4.2 and 4.30.0,
  the versions `requirements.txt` asks for.
- **GitHub is reached with `gh api` REST calls now**; the MCP tools this
  file's older sections name are gone. Job logs are at
  `actions/jobs/<id>/logs`.

#### An auditor changed the container, again

The `.mpp` skeptic downloaded a 169 MB public test archive from Maven
Central to obtain two real `.mpp` files, and auditors created virtual
environments under the scratchpad. Nothing was installed system-wide and
nothing was written to the repository except a git-ignored `.coverage`
file, since removed. A fresh container has none of it.

### 8.1aj Session of 2026-12-21 — native .mpp in chat, and a parser that asked for properties nobody has

Head on arrival: `main @ 961c9f0` (164 commits). The operator attached
the audit commit as a patch, because at that moment it was not on GitHub.
**The audit session was still running**: it opened #124, added the
Werkzeug fix and merged it at `21:50:31Z`, during this session, which had
applied the patch and made the same fix. Found on the fetch before the
pull request was opened; `main` was merged in and its wording kept. Two
sessions on one base again (`§1` of the kickoff): **fetch before you
push, not only before you start.** Branch
`claude/blissful-carson-m1mjb1` (harness-designated, `CLAUDE.md §3`).

#### What landed

- **The first-commit fixes** of `AUDIT §1.2`, items 2 and 3 and the MPXJ
  half of item 4. Item 1 landed with #124. The launcher block was executed in PowerShell 7.5.5
  taken from `packages.microsoft.com` into the scratchpad: a key when
  none is set, an existing key kept, the server answering on 5057. That
  is not Windows PowerShell 5.1, which is what the shortcut runs.
- **`.mpp` in chat, project workspaces and zip archives.**
  `app/documents/schedule_text.py` renders a `Schedule`;
  `app/documents/mpp.py` is the extractor, its reader injectable, its
  default the COM parser. **No MPXJ**: `BUILD-PLAN.md §2.3` stands.
- **`app/parsers/msproject_session.py`.** One read at a time, never
  beside a Project the analyst has open, with a five-minute deadline.
  `parse_mpp` goes through it, so the dashboard does too.

#### The parser asked Project for things Project does not have

`safe_get` returns a default when a property does not exist, so a wrong
name is not an error. It is the same plausible value for every file.
Checked against Microsoft's object-model reference:

| Read | Exists | What every real file reported |
|---|---|---|
| `Project.MinutesPerWeek` | no; `HoursPerWeek` | a 40-hour week, and lags in weeks converted with it |
| `Project.DefaultCalendarName` | no; `Calendar.Name` | "Standard" |
| `Project.Calendars` | no; `BaseCalendars` | one invented calendar |
| `Calendar.HoursPerDay` | no | task calendars never applied |
| `Task.Calendar` as an object | it is a string, `"None"` when unset | a warning for every task, with the calendar's name in the log |
| `Task.IsLevelOfEffort`, `IsRollingWave`, `IsScheduleMargin` | no | `False` for every task |

The first three and the fifth are fixed. **The fakes supplied every one
of them**, which is `§6.6` again: the double was more capable than the
thing. `FakeProject` now carries only documented members.

**Still open, and it reaches the dashboard's numbers:** the three flags
are never true, so no DCMA exclusion and no NASA margin rule that depends
on them has ever fired on a parsed file. They need the operator to say
which custom field carries them. `Task.is_active` is now recorded, and
**neither `compute_cpm` nor any metric excludes inactive tasks**: a
one-day project with an inactive hundred-day successor gets a finish
months late and a critical path through work that is out of the plan. The
chat text leaves them out, so the two surfaces disagree on such a file.
(**Inactive tasks fixed 2026-12-22, `§8.1al`.**)
A task's own calendar hours are still not read; the text says so for each
task that has one. `Schedule.reader_notes`, which lists what the reader
could not read, is printed in chat and **not on the dashboard**.

#### Do not correct the image name in `zombie_cleanup.py`

It looks for `MSPROJECT.EXE`; Project is `WINPROJ.EXE`, so it has never
matched. With the right name, `taskkill /F /IM` would force-close the
window the analyst has open on every parse. The parsing skill's §3.8 and
§6 prescribe that sweep and are read-only, so the deviation is recorded
here: `parse_mpp` refuses instead, and on a timeout ends one process, by
id, that it started, and only if it is showing no window. Removing the
module is a decision for the operator.

#### What the review found in the first draft

Four lenses, each with a second agent trying to refute it: 22 findings,
21 reproduced, one unproven (whether Project lists placeholder rows for
other projects' tasks; noted in the text if it does). The tests lens was
stopped before it reported; the mutants it had already shown surviving
were read from its log, and tests now catch those that mattered. The
ones worth remembering:

- **`FileClose` takes no file.** It closes the *active* project and
  discards its changes, so a file the analyst opened during a read would
  have been the one closed. It now checks which file is active.
- **An unreadable `UserControl` was taken for "ours".** Only a plain
  `False` is now. The same mistake `running_project_pids` had already
  been written to avoid, one function away.
- **`def f[T]()` is a syntax error on Python 3.11**, which the launcher
  accepts. `requires-python` says 3.13 and the test suite runs on 3.13,
  so nothing noticed. A test now parses `app/` for it.
- **A real property can break what an invented one hid.** Reading the
  true `HoursPerWeek` made a 60-hour week at 8 hours a day work out to
  7.5 days, which the model refuses.
- **"7FS+1,5 days" was read as a one-day lag** once links were read
  tolerantly. Strict mode had been raising on it.

- **A mutant "killed" by a test that already fails proves nothing.** One
  new test was red on clean code and turned a whole round into false
  kills. The harness now runs a mutant that changes nothing and expects
  it to survive.

Fifty-nine mutants over three rounds, all red against a green copy.
Suite: `2626 passed` on `main`, **`2779 passed`** here, `ruff`
clean.

#### What Codex found after the push

The first working Codex review here in sixteen pull requests: three
findings on `5b52700`, all three real, each now with a test that failed
first.

- **Macros failing open.** When Project refused `AutomationSecurity`, the
  file was opened anyway, and a test asserted that. The read is now
  refused, also when the setting is accepted and does not take.
- **A long sheet in a zip lost its file name** after the first passage.
  While fixing it: naming one paragraph in several, the second attempt,
  also left a last passage unnamed at some lengths. Every block is named
  now, and one longer than a passage is divided first.
- **A scratch copy left behind was reported only when the read worked.**

A second pass, on `c1c266a`, found four more. Two fixed here:

- **A predecessor list Project would not give was read as an empty one**,
  so the strict parse succeeded and the dashboard computed a critical
  path without those links. Strict refuses it now; the text path lists
  the task as having links that were not read.
- **Only one kind of long row was divided.** Four hundred resources, or
  two long cells, still left passages with no UID and no header. Every
  cell of a long row is now cut to one limit.

Two left, with the reasons on their threads: inactive tasks in
`compute_cpm`, which is real, older than this change, changes metric
results and is the operator's to schedule; and a lock that does not span
server processes, which `BUILD-PLAN.md §2.1` rules out by allowing one
worker only.

A second session, on `claude/youthful-galileo-15rrv5` (#126), had built
the same unit at the same time and relayed these. **That is three times
now that two sessions were given one unit.**

#### What is NOT verified

- **Nothing here has run on Windows.** The May and June probes used
  `FileOpen(path, ReadOnly=True)` and `Quit()`. This adds `NoAuto`,
  `openPool`, `IgnoreReadOnlyRecommended`, `AutomationSecurity` and
  `Quit(SaveChanges=0)`, all documented by name and none exercised.
- Whether `UserControl` is false on an instance automation starts, and
  whether `Dispatch` attaches to a running one, are not documented.
- The renderer was run on two real files, Project 2003 and 2007, from
  Apache Tika's public test archive, read with MPXJ in the scratchpad.
  Three tasks each. That checks the text, not the COM reader.
- `shows_a_window` calls Windows through `ctypes` and has never run.
- That Windows refuses to delete the scratch copy while Project holds it
  is simulated in the tests, not observed.
- The five-minute limit and the twenty-second wait are chosen, not
  measured.

#### Known and left

- `/series` reads a file that failed twice in one request, so a file that
  hangs costs two deadlines.
- In a zip, a member that could not be read is a warning, and warnings
  do not reach the model (`AUDIT §1.2` item 6, older than this).
- A workspace runs the cost-element check over task names, as it already
  did for `.xer`: a task called "Travel to site" marks travel as found.

### 8.1ak Session of 2026-12-21 — two sessions, one unit

`§8.1aj` was built twice at the same time. #125 carried it; #126, from
`claude/youthful-galileo-15rrv5`, did the same job without knowing. The
operator chose #125, which became `main @ f6a460f` (166 commits). #126 was
cut down to what #125 did not carry: the merge gate's clause about a
running bot review, the end of Codex's exhausted quota, and two false
sentences in the user documents (`AUDIT §1.2` item 4). Its own reader is
in the branch history at `eba23f9` and nowhere else.

**This is the third time**, by `§8.1aj`'s count.
Fetching at the start did not catch it: #125 was opened nine minutes
after that session started. **List the open pull requests and the
branches ahead of `main` before starting a unit, and again before
opening a pull request.**

#125 was merged at `2026-12-21T23:36:40Z` by the session that built #126.
Codex read `5b52700` and `c1c266a` first and raised seven findings: five
fixed, one that does not apply, and the inactive-task defect left for its
own change. **The first wait under the new clause found code that would have
opened a stranger's file with macros on.** The last head, `d55ee77`, was checked by the
merging session and not by Codex.

Three things the discarded version had and `main` does not, for whoever
picks up the reader next: a check listing tasks that finish later than
their baseline or after their deadline, early and late dates on each
task, and each finding written with the task's name and not its UID
alone. None was asked for.

### 8.1al Session of 2026-12-22 — inactive tasks, and a fix that everyone had prescribed wrong

Branch `claude/busy-mendel-fnykc0` (harness-designated), from
`main @ eb6a6a6`, no other pull request open.

**The prescription was "filter inactive tasks and their links".** Codex
said it on #125 and `§8.1aj` repeated it. Microsoft's own documentation
supports it. Users of Project 2013 and later report something else: the
successor still follows the inactive task's predecessor. Following the
prescription would have moved `A -> B (inactive) -> C` from a finish far
too late to one too early. The evidence, its quality and what is still
unproven are in `BUILD-PLAN.md §2.32`. **A prescribed remedy is a claim**
(`§3` of the kickoff), including one written here.

- `app/engine/network.py` decides it once. Two views, because there are
  two questions: `active_plan` for what the metrics count,
  `scheduling_network` for what sets dates.
- The link algebra is checked against the engine's own arithmetic: every
  pair of link types, and 400 random networks, must match the same file
  with each inactive task turned into real work of no duration.
- Each of the fourteen metrics is checked twice: an inactive bad task
  changes nothing, and **the same task made active does**. Without the
  second the first passes on a metric that ignores the task anyway.
- Forty-four mutants red, and one that changes nothing green. The first
  round had two survivors, both in the notes, both now covered.
- `def f[K]()` was written here and caught before it ran. It is a syntax
  error on the Python 3.11 the launcher accepts, `§8.1aj`'s own trap.

**The reader question is settled** (`AUDIT §2.3` question 3): Microsoft
Project, by a choice the operator left to the session, `§2.32` item 7.

Suite: `2779 passed` on `main`, **`2849 passed`** here, `ruff` clean.
Four processes, browser files in their own, take 30 seconds instead of
60. **Give each its own `TMPDIR`**: `test_projects_store.py` compares the
whole temporary folder before and after, and fails on a file another
process wrote. Seen once in four runs.

**Not verified:** nothing was compared with Microsoft Project, and the
version on the workstation is not recorded.

### 8.1am Session of 2026-12-22 (second unit) — a dropped schedule is read, not mocked

`§8.1al` merged as #127, `c4112af`, by a session under the gate: both
`test` logs read `2849 passed`, and Codex finished on that head with no
findings, five and a half minutes after the pull request was marked ready.

The operator, 2026-12-21: *"I just want to be able to drag and drop .mpp
files into the program and have them parse the file and have access to
all of the underlying data."* That answers `AUDIT §2.3` question 7.

- **The launcher sets `SCHEDULE_PARSER_ENABLED=1`** unless the operator
  has set it. Nothing did before, so a schedule dropped on the dashboard
  came back as made-up figures under a MOCK DATA banner.
- **A schedule that cannot be read gets a sentence, not a 500.** Only
  "Project is busy" had one. With the flag on, "Project is not installed"
  and "Project would not open it" became reachable.
- **Reloading the dashboard no longer reads the file again.**
  `metrics_for` did its own parse beside the cache the timeline uses, and
  each parse starts Microsoft Project.

**Codex found two things on `3dad3b6`, both real and both fixed.** The
dashboard's cache kept the parsed schedule after "End session and delete
all files", so with the reader on, a CUI task list outlived its file. Every
route that deletes an upload now calls `forget_uploads`, and a read that
finishes after its file is gone is not kept. And a page reloaded while it
was loading started Microsoft Project a second time; requests for the same
upload now share one read. **Turning a feature on by default is a review of everything
behind the switch**: both were there before, and neither could happen while
the switch was off.

**Its second pass found two more, in those fixes.** The wipe listed the
files through their records first, so one damaged record would have left
every file on disk; it now goes by file name. And requests waiting on a
read that failed each tried again, five minutes apiece; they now share the
failure, and a later request retries. Its third pass found one: deleting a
single file kept the parsed schedule if the deletion failed part way.

Suite: **`2869 passed`**, `ruff` clean. Fifteen deliberate breakages, all
caught. The launcher block was not executed: it copies the shape of the
`FLASK_SECRET_KEY` block, which was.

#### "All of the underlying data" is not done

What the reader takes from a file is the list in
`com_parser._build_task`. It leaves out **notes, custom fields and their
names, costs, earned value, baselines 1 to 10, and calendar working
time**; `schedule_text.NOT_READ` says so in every chat reply that uses a
schedule. Early and late dates are read and not printed.

It was not widened here on purpose. The reader has never run on Windows
in its present form, a read has a five-minute limit, and each field costs
one call to Microsoft Project per task, at a speed nobody has measured.
So: **the workstation run first, with the time it took and the number of
tasks.** Then choose between reading more properties one at a time and
having Project itself write its XML copy into the session folder, which
is one call and carries the lot. The parsing skill calls that XML lossy
and says it has no slack; Microsoft's schema reference lists `TotalSlack`,
`FreeSlack`, `LateStart` and `LateFinish`. Check it on a real file.

### 8.1an Session of 2026-12-22 (third unit) — a Stop icon that never stopped anything

The operator clicked Stop, then Start, and was told port 5000 was taken.
Their process list settled why. On Windows a virtual environment's
`python.exe` starts the installed Python and waits for it, so the process
holding the port runs from `AppData\Local\Programs\Python`. The stopper
compared that path with the repository's `.venv`, refused, and its window
closed before the refusal could be read.

- It now also accepts a process whose **command line** starts with this
  repository's `.venv` Python and `-m app.main`. Anything else is refused
  as before.
- It waits for Enter before closing, whatever it did.
- The launcher's "port in use" message says to use Stop, not only to pick
  another port.

**The tests here read the script and could not have caught this.** Both
versions were run in PowerShell 7.5.13 from `packages.microsoft.com`, with
the system commands replaced by fakes giving the operator's real values:
the old one refuses, the new one stops, and five kinds of process that are not
ours are left alone. That is not Windows PowerShell 5.1, and the new
script has not run on the workstation.

**The reader ran on Windows for the first time, and did not open the
file.** The operator dropped their test `.mpp` (its name was printed here
until 2026-12-22 and is in this file's history) in the chat on
`c4112af`, twice. Both times: "Microsoft Project would not open it. It may
be damaged, protected by a password, or saved by a newer version". That
text is a guess printed for every `MPOpenError`, and `com_parser.parse`
raises one in four places: `FileOpen` raised (a wrong argument name
included), the file was not found, `FileOpen` returned `False`, or another
file is active. **Nothing records which.** The operator was given a script
that opens the file with each `FileOpen` argument alone and together, and
prints what Project answers; its output is the next thing to read. Two
fixes follow whatever it says: print and log the kind of failure, without
the path, and stop offering causes nobody checked. COM started, macros were
switched off and accepted, and no Project window was in the way.

**First facts from the workstation:** Python 3.13.13, Windows PowerShell
5.1, the checkout at `C:\Tool\AI-LLM-Interface`. It was at `961c9f0` until
2026-12-22 and so had none of the `.mpp` work; it was updated to `c4112af`
that day with `git pull --ff-only`. **Ask which commit the operator is
running before reading anything into a screenshot.**

### 8.1ao Session of 2026-12-22 (fourth unit) — the reader never asked Project to open the file

**The operator's output from the `FileOpen` script gave it away.** It
failed before the first open: `Property 'MSProject.Application.Visible'
can not be set`, then `AttributeError: MSProject.Application.Quit`, at
lines 699 and 631 of pywin32 312's `dynamic.py`. Project has both, so
every lookup of a name was being refused. A program does that while it is
starting. One that had just crashed would look the same, and pywin32 hides
the error number that would tell them apart.

**What went wrong in the reader.** `Dispatch` returns while Project is
still starting. pywin32 asks for type information once, at that moment,
is refused, and never asks again. The reader then waited until Project
answered, which the script did not, set `Visible` and the rest, and called
`FileOpen(path, ReadOnly=True, ...)`. An object without type information
takes no named argument, so Python raised `TypeError: FileOpen() got an
unexpected keyword argument 'ReadOnly'`. **Project was never asked to open
the file**, and the analyst was told it might be damaged.

**There was a second fault behind it.** With type information, pywin32
fills an argument nobody named with `pythoncom.Missing`, and
`PyIDispatch::InvokeTypes` stops at the first one. `Merge`, the third, is
never given, so `NoAuto`, `openPool` and `IgnoreReadOnlyRecommended` were
dropped with no error. Had Project started faster, the file would have
been opened with the resource-pool question left on.

**How far this is proved.** Reproduced with the Windows builds of Python
3.13.13 and pywin32 312 under Wine, against a stand-in that refuses every
call for its first second and a half: the operator's script gives the
same two messages at the same lines, the old reader gives the `TypeError`,
the new one opens the file. With a stand-in that starts at once the old
call arrives with two arguments and the new one with all of them. **Not
proved: Microsoft Project itself.** The new reader has not run on the
workstation.

**What changed**

- **No named arguments to Project, on any call.** The options go by
  position with `pythoncom.Empty` in the gaps (`com_parser.open_arguments`).
- The object is wrapped again once Project answers, and its methods are
  declared to pywin32. Without type information pywin32 otherwise asks
  Project for `FileOpenEx` with no arguments, which Microsoft documents as
  showing the Open dialog.
- `FileOpenEx` in place of `FileOpen`: it is the one in the VBA reference,
  and it has `DoNotLoadFromEnterprise`, so a signed-in Project does not
  look on its server first.
- Project has a minute to start answering, not five seconds, and when it
  does not, the message says that and not "Project is open". Every call
  and every property waits while Project says it is busy
  (`_com_helpers.when_free`). One that stays busy for a minute fails the
  read; it does not become a blank.
- A Project that never answers is ended only if it shows no window and
  Windows says a program started it, not a person (`-Embedding` on its
  command line, `started_by_automation`). That question has not been asked
  on a real machine; when it gets no answer, nothing is ended.
- **Every failure says which step failed.** `ParserError.reason` holds
  fixed sentences, exception class names, numbers and UIDs. It is in the
  chat and dashboard messages and in one line in the launcher's window.
  "It may be damaged, protected by a password, or saved by a newer
  version" is gone.
- **`python -m app.parsers.check`** replaces the pasted script. When the
  file opens it reads it all and prints the time and the counts, which is
  most of item 1 in `NEXT-SESSION-PROMPT.md §2`.

**Two older faults that mattered more, found in review and fixed**

- **A Project that died after 40 of 100 tasks gave a schedule of 40**, and
  the dashboard scored it 85, HEALTHY, where the whole file scores 71, AT
  RISK. Every property is read through `safe_get`, which turns a failure
  into a blank. The read now asks Project one more question at the end and
  refuses the file if there is no answer.
- **Project was quit without saving over a file somebody else had open in
  the same instance**, when it was behind ours or ours was refused. The
  first fix made one case worse, by taking a file opened before ours for
  Project's own empty project.

**Two reviews found these with every test green**, and Codex found three
more things after them: the unverified ending above, the blank after a
minute of "busy", and a wrong folder named for a copy left behind. The first version of
`check` was also wrong: it left the file's path on the screen it asked to
have pasted, and made nine attempts under one five-minute limit. It had
its own copy of the open and close rules; it now uses the reader's,
`MPProjectParser.opened`.

**The fake hid both argument faults.** `FakeMSProjectApp` took keywords as
Python does. It takes none now, like the worst real object. This is `§6.6`
again: *a fake cannot be more capable than the thing it stands in for.*
And a mutant that swapped two options survived, because the fake took
their order from the parser; a test now holds Microsoft's list written out.

**Known and left**

- A read that reaches the five-minute limit still suggests a password or a
  pool question, which nobody has checked.
- A row Project will not give is still taken for a blank row, and noted.

### 8.1ap Session of 2026-12-22 (fifth unit) — the file opened, and the dashboard was not using what it said

**The reader opens and reads the operator's file.** On the workstation,
2026-12-22, commit `a6c6b95`, `python -m app.parsers.check` printed: file of
9,263,104 bytes, opened in 17 s by Microsoft Project 16.0 build
16.0.20625, read in 123 s, 2125 tasks, 2702 links, 88 resources, 6
inactive, 6 notes on what could not be read, no task with a link left out.
`§8.1ao` is therefore confirmed there. The same file went into `/chat` the
same morning and was accepted in under two minutes. **No question was asked
of it, and the dashboard was not opened**: the server's log has no request
for it. Whether the values are right has still not been checked.

**The six notes were two calendars.** The log had 2119 warnings, one per
task. One calendar covers 1955 tasks and a note names at most 400, so it
made five notes; the other 164 made the sixth. Nothing else was unread. The
chat showed the first note whole, four hundred UIDs in a shape meant for a
file name.

**Could that make the dashboard wrong? Yes, and calendars were the small
part.** `compute_cpm` uses no actual date, status date, deadline or holiday
either. `BUILD-PLAN.md §2.33` has the defect, the fix and its limits. In
short: slack is Project's own now, the Critical Path Test is withheld when
the two calculations disagree, and the page says which is which. **The
reader had been bringing Project's slack all along and nothing on the
dashboard used it.**

**Looking at the page found what 2949 tests had not.** Logic Density read
"100.0%, FAIL" beside "Pass: ≥ 95%": the metric counts missing logic and the
card printed it under the opposite name. Take the screenshot.

- One sentence for each kind of thing not read, in chat and on the dashboard
  (`Schedule.reader_summary`). The text the model gets still lists every UID.
- One line in the launcher's window, with a count, in place of one per task.
- `python -m app.parsers.check` prints where the time went, the number of
  tasks on which the two calculations disagree, and with `--compare` ten
  tasks to hold against Project's window. Those carry dates, come after a
  line that says to stop copying, and name nothing.

**Codex found three things on `41c9ee3`, all real, each now with a test.** A
date Project answers with "NA" is not a failed read, so one undated task
passed as complete and CPLI could measure to another; the narrative model got
"n/a" without the reason; and `check` compared the two critical paths on a
network with links left out. On `e179510` it found a fourth: a task in a loop
of links was scored on Project's slack, where the metrics had always skipped
it. Project Server refuses such a link; nothing was found that says desktop
Project does.

Suite: **`2979 passed`**, `ruff` clean. Thirty-three deliberate breakages: 30
caught, three gaps closed with a test each. **None of this has run against
Microsoft Project.** It makes no call to it that `a6c6b95` did not make.

#### The five-minute limit: what is known, and a proposal nobody has approved

Counted here against the fake: about 44 properties a task and 3 for each
resource assignment. On the workstation that came to 0.05 s a task, near one
millisecond a call. **Whether twice the tasks is twice the time is not
known**; `check` now times each quarter of the table, which will say.

Proposed, to be confirmed with those timings and the operator **before it is
built**: stop a read that has made no progress for a minute or two, in place
of one that has taken five minutes in all. A large file then gets the time it
needs, and one that hangs is found sooner. Fewer calls per task would help
second. A longer fixed limit would only move the wall.

This tool's own calculation is not free: 3.2 s for 2125 made-up tasks and 26 s
for 6000, in the container. The dashboard runs it twice for a file with
summary rows.

#### Next in this line

Read the calendars, working hours and holidays both, and give the engine
those, actual dates and the status date. Until then `/series` rests on a
calculation that the dashboard now declines to use.

### 8.1aq Session of 2026-12-22 (sixth unit) — the first of ten tasks did not match

`§8.1ap` merged as #131, `7df7a56`, under the gate. The operator then held
the first of the ten tasks from `--compare` against Project's window. Ten
fields matched. **Total slack was months in the window and negative from the
reader, and critical was the other way round.** The reader read what Project
told it; Project had leveled the file while opening it. `BUILD-PLAN.md §2.34`
has the defect, how it was settled and the fix.

**A value the reader brings is Project's own only if Project was asked the
way the analyst asks it.** `§2.33` had just put that slack on the dashboard,
with every test green, two reviews by Codex and four findings fixed. No test
here could have caught it: the fake does not schedule.

- **The hint was a dialog.** One test opened the file with Project visible, and
  the operator photographed the question the reader had been hiding.
- **The first theory was wrong.** The file had been saved between two reads, and
  that was blamed until the same bytes gave both answers.
- **The operator said this test file is not CUI.** That does not clear its
  contents for this repository, which is public.

**Two launches failed with `0x80080005`** before all this and each left a hidden
Project running, which then has to be ended by hand. After the operator opened
and closed Project once it started normally. The cause is not known, and the
reader does not clean up after itself there.

**The five-minute limit.** A second timed read took 122 s, and its quarters
were 26.3, 26.8, 19.4 and 18.8 s against 19.1, 19.7, 23.1 and 29.0 s in the
first. So time does not grow with the row number, and at this speed the limit
is near 5,300 to 5,600 tasks. The proposal in `§8.1ap` stands and is **not
approved**. One more saving was seen: the second walk over every task, for its
resource assignments, took 15 to 23 s to fetch 197 of them.

On that file the tool's own critical path and Project's differed on 41 of 1018
unfinished tasks. **That was measured on the leveled dates**; measure it again.

Suite: **`2994 passed`**, `ruff` clean. Nine deliberate breakages: eight
caught, one gap closed.
The fix itself has not run on the workstation; the calls it makes have, in a
script.

**The operator has since set leveling to Manual** in Project and saved the file.
A run there will now read right with or without this fix, so it does not test
it: `check` says "automatic leveling switched off for the read" only when it
had to.

### 8.1ar Session of 2026-12-22 (seventh unit) — the operator said what the tool is for, and the dashboard went dark

**Read `CLAUDE.md §2` first.** It now carries the operator's own statement
of what this tool is for, word for word, and it wins over the build plan.
`BUILD-PLAN.md §2.35` has what that does to the plan.

**The rulings, all of 2026-12-22, all in the operator's words.** The scope
paragraph quoted in `CLAUDE.md §2`. Of the dashboard, its DCMA metrics and
its executive summary: *"i never asked for it for this tool"*; then *"i
don't want the legacy dashboard"*; then, asked whether its code should also
be deleted, *"Hidden is enough"*.

#### Where the dashboard came from, as the record has it

The operator asked why it exists. Measured, not argued:

- `docs/sources/Schedule-Forensics-Claude-Code-Prompt-v3.md:276-280` asks
  for an "Executive Dashboard (Main Results Page)", a health score and an
  "Executive Summary". Commit `551df09`, 2026-04-17, author and committer
  the owner's own identity. Who wrote the text cannot be told from here.
- The build plan, merged by the owner's account the next day (`8d7e2ff`),
  says "Scope frozen by user decision" and lists the fourteen metrics and a
  narrative panel. The page was built in #53, 2026-05-07.
- On 2026-09-22 the operator repositioned the product (`§6.5`, `§8.1o`).
  Sessions left the dashboard standing and wrote that down as a ruling.
  **No operator sentence quoted in `docs/STATE` or `CLAUDE.md` before
  2026-12-22 mentions a dashboard, DCMA or an executive summary**, to ask
  for them or to refuse them.
- **The December work on it was the sessions' own.** `AUDIT §2.3`
  question 7 asked whether the launcher should turn the dashboard's reader
  on. The answer recorded in `§8.1am` is an operator sentence that says
  "the program". #128 and #131 followed, and each queue line that names the
  dashboard (`c4112af`, `0603d84`, `7df7a56`) was written by a session.
  `AUDIT §1.5` item 8, whether the rest of the dashboard was still wanted,
  has no recorded answer.

**A sentence that does not answer the question asked is not an answer to
it.** Quote the operator's reply, or ask again.

**Comparing several models and trends inside the chat are new.** No
document before this date records either. Nothing drifted away from them.

#### What changed

- **The schedule pages are off unless `LEGACY_DASHBOARD_ENABLED` is set.**
  `create_app()` then registers no upload, upload-page, dashboard, series
  or narrative blueprint, and their URLs are ordinary 404s. `/` goes to
  `/chat`.
- **The application serves `/static`.** The upload page's blueprint did,
  so a chat without that page had no stylesheet and no script.
- **The launcher no longer sets `SCHEDULE_PARSER_ENABLED`.**
- **Tests run with the pages off**; a test that needs one carries the
  `legacy_dashboard` marker.
- **The test file's name is out of this file** (`§8.1ao` printed it). It
  is still in the history of a public repository.

Suite: **`3080 passed`**, `ruff` clean, run by this session on the tree
that was committed. An agent built the change and four more attacked it.
The builder reports forty-one deliberate breakages, each caught. **That is
its account: this session ran the suite and read the application's side
of the change, and did not repeat the forty-one.** Three reviews were in
when this was first committed: wording to correct, nothing that breaks.
The fourth, which runs the mutants again, was still out.

**A second commit, `3dd7249`, carries the fixes the four asked for:
`3115 passed`, `ruff` clean.** The agent that wrote them was stopped
before it reported, when the operator's weekly allowance for the model
ran out. This session ran the suite on its work and read the one change
outside tests and documents, a field's docstring in `app/config.py`.
**It did not check the six review items one by one**: they are listed in
a comment on the pull request, and the session that merges it holds each
against that commit's diff first.

**A guard that is not chained is not a guard.** The check written to stop
that commit if `app/config.py` had changed in code did fail, on the
docstring, which it took for code; the commands after it were not joined
to it, so the commit and the push went ahead and the note meant for this
file was skipped. The change was read afterwards and is documentation.
`3dd7249`'s message says this section records its limits; it did not until
the commit after it.

#### What exists against each clause of the ruling

Nine agents read one subsystem each and nine more attacked what they
found, on made-up schedules the size of the operator's file. **None of it
ran on the workstation, on Microsoft Project or against a model.** Lines
marked † were re-read by this session; the rest is two agents' testimony.

| The operator wants | At this head |
|---|---|
| Native `.mpp` in the chat | Read once at upload through Project, which must be closed (`msproject_session.py:271-272`). The text is kept on the conversation; the parsed `Schedule` is not. † `mpp.py` |
| A model analyzes the underlying data | Four sections; one line a task, 24 columns, Project's own values (`schedule_text.py:506-535`). **Not read at all**: notes, custom fields and their names, costs, earned value, baselines 1 to 10, calendar working time and holidays, split parts, stop and resume, task mode, priority, percent work complete. `NOT_READ` declares only some of these. † |
| Accurate answers | Instructions in a 925-character system prompt and nothing else: no tool calling, no computed answer, no check of a reply. Both prompt budgets are `None` (`conversation.py:66`, `:91`) and the one limit is a refusal above 4,000,000 characters (`chat.py:406-450`), so the whole file goes with every question: about 0.5 to 0.7 million characters at the operator's counts. No context-window figure exists anywhere. † |
| Trends across several `.mpp` | Two files arrive as two renderings, about 1.1 to 1.24 million characters, no alignment, no difference. `compare_schedules` matches on Unique ID from the files' own values in 0.04 s at this size; its only caller is the series page, and the chat has no `Schedule` to give it. It does not compare start, percent complete, constraint date, baseline start, deadline or names, and nothing renders its result as text. |
| The same prompt to several models | Nothing. One model per browser session. The seams: `select_client(..., model=...)` (`router.py:125-135`) and the gateway's model list (`gateway_client.py:184`). † A stored answer has no model field, the egress log no question id, and the page allows one send at a time. |
| A ring leader, and what the models agree on | Nothing, and nothing defines it: what the leader measures the others against, what two free-text answers agreeing means, what the compiled result shows. |
| Checking a finding in the native file | Nothing. The page prints plain text, the prompt asks for a section label and not a Unique ID (`chat.py:78-79`), and no route shows or downloads what the model was given. `check --compare` picks its ten rows by rule. † |

#### Found on the way, and not fixed here

Each is a unit of its own or part of one. The chat ones matter more now.

1. **A question sent while an attachment is still being read is answered
   without the file**, and nothing says so: the page blocks sending only
   while a send is in flight (`chat.js:1033`), and the route builds the
   request from what is attached at that instant (`chat.py:793`, `:808`).
   A read takes two minutes.
2. **The local size refusal is in no log and leaves the question behind**
   (`chat.py:789-795`, `:808-814`). The README says every refusal is
   recorded. A retry sends the orphaned question again.
3. **The export names one back end for the whole conversation**, the one
   selected when it is exported, and lists a file attached after an answer
   as in scope for it (`chat.py:575-586`, `:674-676`).
4. **The `.xml` route that the reader's own failure messages recommend
   loses every link, every baseline and the status date, and says
   nothing** (`mpp.py:133-141`; `schedule_xml.py:68`, `:143-145`).
5. **With no gateway selected a question goes to a local Ollama model
   named `schedule-analyst`** (`router.py:217`), which `§6.7` says the
   workstation does not have, and which the operator said on 2026-09-22
   not to use at all.
6. `approved_gateways.json:10-13` and three docstrings call the shipped
   gateway entry inert; the code accepts it on attestation
   (`gateway_registry.py:347-366`).
7. Four docstrings say a sanitizer replaces task names before any prompt
   (`base.py:70-72`, `task.py:54-55`). On the chat path names go out as
   they are; the sanitizer is built only in `ai_analyze.py:105`.
8. A schedule kept in a workspace reaches a question as six passages, at
   most 111 of 2,125 rows, with a cost-element checklist ahead of them
   (`retrieval.py:125-161`); a file name is not searchable there.
9. **`check` cannot show whether automatic leveling was put back.** It
   sets the `app.parsers` logger to CRITICAL (`check.py:264-267`), which
   hides the one warning, and the restore is never read back
   (`com_parser.py:529-542`). The words "automatic leveling switched off
   for the read" come from the first of its two Project sessions only. †
10. The reader asks Project for three task properties Microsoft does not
    list (`com_parser.py:1094-1096`), so level of effort, rolling wave and
    margin are always False; and a calendar has no `HoursPerDay`, so no
    task gets hours of its own (`com_parser.py:1273-1276`). (**It no
    longer asks, 2026-12-23, `§8.1as`.** The values are what they were.)
11. `/series` prints a finish slip from this tool's own calculation
    (`parser_backed_provider.py:583`): on a made-up pair whose stored
    finish moved 21 days it read "+0 calendar days" above a list showing
    the move. Left as it is; the page is off.

#### The workstation, 2026-12-22, on `53edc35`

Three more reads of the operator's file: two with Project on Manual
leveling, then one with it on Automatic. Counts and times only; nothing
from the file is written here.

- **108 s**: 2125 tasks, 0 delayed by leveling, and the tool's critical
  path against Project's on **0 of 1018** unfinished tasks. It was 41 while
  leveling was moving dates (`§8.1aq`). The task table took 22.1, 21.7,
  20.1 and 18.2 s by quarter.
- **134 s**, opened in 12 s: 2125 tasks, 2702 links, 88 resources, 6
  inactive, 6 notes of about 2 kinds, no link left out, 197 assignments, 0
  delayed, 0 of 1018. Quarters 29.1, 26.3, 23.7 and 24.1 s; resources and
  assignments 18.4 s.
- Neither of those said "automatic leveling switched off for the read":
  Project was on Manual. The operator confirmed the setting is one for the
  whole of Project, not one per file.
- **Then the fix in #132 met a Project set to Automatic, and held.** The
  operator chose Automatic in a blank project, saw in a fresh Project that
  it had stuck, and ran the check. The first line ended "automatic
  leveling switched off for the read"; 0 tasks delayed; 0 of 1018; and the
  ten printed tasks were line for line those of the Manual read, 142
  lines compared from the two pasted outputs. **Afterwards Leveling
  Options still said Automatic.** 149 s: quarters 30.3, 24.6, 25.0 and
  28.4 s, resources and assignments 28.6 s. The words come from the first
  of the check's two Project sessions; for the full read the evidence is
  the identical lines and the setting found as it was left.
- **The five-minute limit.** Six timed reads now: 123, 129, 122, 108, 134
  and 149 s, on one file and one machine. The operator's first three put
  the limit between 5,300 and 6,400 tasks; at the slowest read's pace it
  is near 4,500. The second walk, for assignments, took 18.4 s in one read
  and 28.6 s in the next. The proposal in `§8.1ap` is still **not
  approved**.

#### Ten tasks against Project's own table

The operator set up a table with the tool's columns and sent screenshots
and the output of `--compare`. **All ten were held against it and every
printed value was equal: twelve a task, one hundred and twenty in all.**
One task's fifty-three predecessors were equal one for one and in order.

- Dates were compared to the day. Project's table showed no clock time.
  The tool's own times were working times, a day's start or its end.
- The inactive task's row is grey and struck through in a screenshot. It
  was read as equal and is the least certain of the ten.
- **One task's duration is twelve working days shorter than the working
  time between its start and finish.** The reader's three values are
  Project's, so the reader is right. Project's Stop and Resume columns put
  the end of its completed part on the status date and the rest on the next
  working day, so the idle days lie inside the completed part: a split.
  **This session first placed the gap just before the status date, from
  arithmetic alone, and Project's Stop column said otherwise.** The reader
  does not ask for Stop, Resume or SplitParts, so neither `check` nor a
  model can say why such a task is short, or where its gap is.
- The comparison prints twelve values a task. Early and late dates, free
  slack, actual dates and resources are read and are not in it.

#### Still open with the operator

- **The reader changes were put to the operator and answered, 2026-12-22:**
  *"I am good and approve a, c, and d however you need to figure out how
  to get 100% reads completed and none skipped in order for b to pass."*
  (a) is the stall clock as reworded for the operator: it resets on any
  finished step, launch and open have their own allowance, the five-minute
  total goes, and the chat shows a running count and a Cancel that ends
  only the Project the tool started. (c) is clean-up after a failed
  launch. (d) is reading Stop and Resume. **(b), assignments in the first
  pass, is approved only if every task row and every assignment is read
  and none is skipped**, which a read has to show each time. The
  operator was told (b) would turn one refusal into a note, and did not
  accept that. **Not built here.** The design to build from, attacked by
  agents and read by this session only in part, is
  `docs/STATE/READER-UNIT-DESIGN.md`. It ends in three decisions that are
  the operator's and were not yet answered.
- One real question on the real file through the gateway, with its model
  list: no rendered schedule has ever been sent to a model, and every
  figure for its size here is from a made-up one.

#### Older sessions were still alive, and one was resumed

The operator had several earlier sessions of this repository open beside
this one and asked which to work in. **Their rule: the newest session of a
project leads the rest.** One session from 2026-12-21, on a clone nine
commits behind `main`, was resumed that evening and announced the first
build unit of an MPXJ reader. `BUILD-PLAN.md §2.32` rules MPXJ out, and the
reader it would have duplicated is merged and was checked against Project
that day. This session stopped it before it changed anything; its branch
was never pushed. Two more old sessions were each asking the operator for a
run that had already been done here.

**List the sessions before building, and say which one leads.** A session
that is typed into reloads its whole context and acts on the tree it
remembers.

The operator's weekly allowance for the model stood at 94% that evening.
That, and this session's own context, is why the reader unit was designed
here and left to be built by the next session.

### 8.1as Session of 2026-12-23 — three rulings, and a stand-in shaped like Project

**#133 was merged as `75890a6` without a bot review.** Codex reported its
usage limit eleven seconds after the pull request was marked ready and
posted no findings. The session stopped and asked; the operator answered
*"Merge 133 now"*. On #134 the same happened, and the answer became a
standing rule: `CLAUDE.md §7`.

**The six review items `§8.1ar` left unchecked were checked**: five by
undoing each on purpose and watching a test fail, the sixth, a docstring,
by reading.

**The operator's three decisions are answered**, at the top of
`READER-UNIT-DESIGN.md`: read a file with a link the tool cannot follow and
name the link; refuse the file when Project will not give a value; keep a
60-minute backstop.

#### What changed: the first step of that design

- **The double for Microsoft Project has Project's shape.** Its collections
  have `Count` and a one-based `Item` and nothing else. They were Python
  lists, so the reader kept a second path for lists and nearly every test
  took it. That path is gone from the reader.
- **A collection that will not give its `Count` refuses the file.** It was
  walked without one before, and what came was taken for all of it. This is
  the only change a real file could meet, and only where Project refuses a
  count: no read on the workstation has reported one. The refusal carries
  the error's number, because a Project that has gone away fails there too.
- **The reader no longer asks for four names Project does not have**:
  `Task.IsLevelOfEffort`, `IsRollingWave`, `IsScheduleMargin` and
  `Calendar.HoursPerDay`. They were always answered with the default, so no
  value changes. Three requests fewer for each task.
- `tests/test_fake_project_shape.py` holds the double, and every name the
  reader asks of the open project and of anything under it, to a list read
  off Microsoft's pages on 2026-12-23. What it asks of `Application` is not
  covered.

Suite: **`3134 passed`**, `ruff` clean. Fifteen deliberate breakages, the
old reader among them. One survived, a Project that stays busy when asked
for a count, and got a test; each is caught now. **Not run against Microsoft Project.**

One agent reviewed it before it was pushed. By its account the old and the
new reader gave the same schedule, notes, reasons and log lines on 1,500
made-up projects read both ways. It found six holes, all closed in the same
commit; the two that mattered were a lost error number and a second walk
whose refusal no test reached.

Two tests had asserted that a task on a 24-hour calendar comes back with 24
hours. They passed on a property only the double had.
`test_no_reason_is_built_from_a_path_an_error_or_file_content` stopped the
first draft of the new refusal, which took its wording from the caller; the
wording is now a closed set.

**#134 on the workstation, 2026-12-23**, at its head `5514f00`: every count
equal to the day before (tasks, links, resources, assignments, inactive,
notes, links left out, the critical path), and the time within the range of
the six reads before it. **The task table has as many rows as the
file has tasks, so that file has no blank row** and says nothing about what
Project answers for one. Its first try was refused because a Project was
running, which is the refusal working.

#### Second unit: Stop and Resume (build-order step 3)

- `Task.stop` and `Task.resume`, read as Project gives them. "NA" is blank
  and leaves no note, because it is the file's own answer until progress is
  entered. Two more requests for each task, against three dropped by #134.
- Two columns in the task table the model gets, after "Actual finish", and
  a note in the summary. The design's wording for it, "a task can also be
  split elsewhere", made any night between the two dates sound like a split;
  it now says that is not one, and that a split inside either part does not
  show. The headings say what each date is, because a workspace hands out
  table passages without the summary. The operator's own split task has its idle
  days inside the finished part, so both dates look ordinary there.
  "The parts of a split task" joined the list of what is not read.
- `check --compare` prints both after "Finish", fourteen values a task, and
  the part that is safe to paste counts how many tasks have each.
- A refusal of either is a note, like any other task value today. Decision 2,
  refusing the file, comes for all values at once in step 5.

Suite: **`3144 passed`**, `ruff` clean. Seventeen deliberate breakages, each caught.
One agent reviewed it before the push; its six findings are fixed here.

**On the workstation, 2026-12-23**, at `c14bb20`: every count as before, and
Stop and Resume equal to Project's own columns to the minute for the six of
the ten tasks that the operator's screenshot shows. What Microsoft does not
document, seen there:

- **A completed task has its finish in both.**
- **A summary row has the same early date in both, whatever its percent
  complete**: seven of seven in the screenshot, and in each a date that work
  under it could have given. The first wording told the model that Stop is
  where the completed part ends, which on a summary row most of the way
  through reads as no work done. The note and both headings now say that it
  is not so there. The wording changed after that run; nothing the reader
  does did.
- A task in progress has the status date and the next working time. The split
  task looks exactly like that, as the design expected.
- An inactive task that was never started has "NA" in both. One was seen.

#### Third unit: the clean-up after a failed launch (build-order step 4)

- **When Windows fails to start Project, what the attempt left is ended only
  if** no Project was running before, exactly one is now, Windows says a
  program started it, and it shows no window. By process id, never by name.
  Any doubt ends nothing.
- **The analyst reads what happened**: `ProjectStartError`, with the number,
  the seconds and what became of the leftover, and the step that worked on
  the workstation: open Project, deal with what it shows, close it. "Ended"
  is said only once the process has gone. It used to say that a `.mpp` can
  only be read where Project is installed.
- The two numbers for a class that is not registered keep that sentence, and
  nothing is looked for.
- The other files of a drop repeat the sentence for ten seconds instead of
  each waiting out a failing launch. There is no automatic second try.
- **A defect found on the way, and closed**: a Project that never answered
  was looked for even after the read had been given up, when the one running
  could be the next read's or the analyst's.
- `check --drill` starts a hidden Project, acts as if the start had failed
  and lets the real clean-up run on it. It is the design's step 10 without
  its second half, which needs the silence clock. No real 0x80080005 can be
  asked for, so its cause, and whether the next start works, stay unproven.

Suite: **`3176 passed`**, `ruff` clean. Twenty-three deliberate breakages,
each caught.

One agent attacked it before the push. **It made the drill end a second
Project**: the drill kept the first process's answers and gave them for any
other, so a Project the analyst opened in the wrong half second would have
been judged by them. It never left the container. Its other findings, all
closed: a drill that called a real failed launch a success; a window list
Windows could not finish, taken for "no window", which is older than this
unit; a launch error lost when time ran out during the clean-up; two
sentences that could be untrue; and lines no test held.

**On the workstation, 2026-12-23**, at `badb3b0`: every count as before, and
the drill ended as expected. One hidden Project after the start, started for a
program, no window, ended by its process id, none left, no administrator
rights. The operator then opened Project by hand and it showed nothing
unusual, so that one forced end left no recovery pane and no question about
safe mode. They had set Project's leveling to Manual themselves on
2026-12-22. Their file has as many rows as tasks, so it has no blank row and
says nothing about what Project answers for one.

#### Fourth unit: a read is whole or refused, and shows which (build-order step 5)

- **Every question to the open project goes through one place**
  (`MPProjectParser._asked`): up to three tries, a quarter of a second apart,
  and none for an error that says Project is gone. The first three holders of
  a value that is refused get all three, and the first ten rows; later ones
  get one. After each failure Project is asked one cheap question, so a dead
  one ends the read there.
- **What is still refused refuses the file**, at the end, naming every value
  and for how many (`IncompleteReadError`). Until now a value of a resource,
  of an assignment or of the project was replaced and nothing said so.
- **The rows are held against Project's own counts**, `NumberOfTasks` and
  `NumberOfResources`, in both directions, wherever a row was blank or would
  not answer (`app/parsers/read_check.py`). Where every row of a table gave a
  task nothing can be missing from it, so a count that differs is shown and
  refuses nothing: Microsoft does not say whether it takes in the project's own
  summary task or inactive tasks. Each task's assignments are held against
  their own count.
- **Two rules that dropped a row are gone.** A row with no Unique ID refuses
  the file; one with neither a name nor a duration is a task with no name.
- **An answer the model cannot hold as given is noted and counted**: text
  where a date or a number belongs, a negative duration, an unknown type. A
  zero in Units or MaxUnits stays a zero.
- **Each read shows it.** `Schedule.read_check` holds the figures. The check
  prints nine lines and a verdict, the model's text has one paragraph, and one
  line stands under the file in the chat. A link the tool cannot follow is
  quoted and counted, and such a read is never called plainly "read in full".

**One agent reviewed it before the push and found ten things**; what is real is
fixed here, each with a test seen failing first. The two that mattered: the
file would have been refused with every row read, if Project's count takes in
more than rows; and pywin32 hands back a method, not an error, for five of
Project's error numbers, which was noted as "not a number" and handed over as
0. Also: a busy Project that has lost its number is waited for; a refusal
names the values refused before it; a link to an ID that two tasks gave is
followed to neither; a path with commas in it is one link and quoted whole (it
was cut, and a piece of digits became a link to that row, which is older than
this unit); projects inserted in the file are named as not read; Work is asked
of people only.

Where it differs from the design: there is no switch for decision 2, because
the operator has made it. A status date that is given and cannot be read
refuses the file, because the text would otherwise say that none is set.
`Resource.Assignments` is only a printed cross-check, so a refusal of it costs
the figure and not the file.

**What it cannot show**: that a value is right; anything about links, for which
Project gives no count; and a row lost on a file that also has rows standing for
other projects' tasks, if Project answers it with nothing and leaves exactly as
many of those out of its count.

#### Fifth unit: one walk, and a row withheld on purpose (build-order step 6)

- **The assignments are read while their task's row is held.** The second walk
  over the task table is gone, and with it about four calls a task. Every row,
  every task's `Assignments` and every item is fetched once, which a test
  counts.
- The timing lines have new names, so that an old paste is not taken for the
  same measure: "resources", and "tasks and their assignments, quarter n of 4".
- **`check --withhold-a-row`** reads the file once more through a stand-in for
  Project's task table that answers nothing for one row that holds a task. That
  read must be refused, for that row: any other refusal, or none, fails the
  check. It is the only way to see the rule work on a real file.

Suite: **`3366 passed`**, `ruff` clean, after both units. Deliberate
breakages: 51 for the fourth unit and 14 for this one, each caught. The reader
of #136 and this one gave the same schedules for 600 made-up healthy projects,
but for MaxUnits, which is no longer asked of materials and costs. **Neither
unit has run against Microsoft Project.**

#### What the operator decided on 2026-12-23, after #136

- Steps 5 and 6 share one pull request, as two commits. That is an exception to
  "one step per pull request", for these two.
- Then step 7, the limit on silence. **Steps 8 and 9, the live count and the Stop
  button, wait until after the chat work**: accurate answers, trends, several
  models.
- The reader and the chat are worked on at the same time, on two branches with
  one pull request each. They touch different files.
- "I approve all requests for this session", of that session's plan.

**Agents must use no connected tool.** That session's agents made 118 lookups
through them, 115 on Microsoft's documentation, and each one that asked stopped
until the operator clicked, up to nine minutes. A rule in
`.claude/settings.json` allows those lookups; it did not stop the prompts in the
session that added it, and whether it does in a new one has not been seen. The
session itself looks things up, or an agent works from pages already read.

**The fourth and fifth units on the workstation, 2026-12-23**, each commit twice:
every count agreed with Project's own, no value was refused, nothing had to be
asked again, every task carried the row number it was fetched at, and the row
withheld on purpose was refused with both figures. The one walk took 114 s both
times, the two walks 124 and 133 s. Merged as #137 without a bot review, Codex
being out of quota.

**It showed one thing**: 11 resource assignments answer `Units` with something
that is not a number, and the note says it "is shown as 1". Nothing shows it, so
the note is wrong. They are probably assignments of cost resources, which have no
units (a blank there was silently 1 before; not checked). To do: do not ask
`Units` of a cost resource, as `Work` already is not, and leave no note for a
blank.

#### The first real question on a real file, 2026-12-23

**The gateway took the whole file and the model answered it.** The question was
which five unfinished tasks finish last. The answer gave six, because of two ties,
and said so; it said where its figures came from and which calendars were not
read. The row that `check --compare` also prints agreed in every value. The other
five rows are the operator's to check in Project. It wrote a table, which the page
shows as plain text. The egress log has 612,536 bytes sent, 93,752 back and 35.6 s
for it, and for a second question in the same conversation 614,646, 9,299 and
6.3 s. Which model it was, and the gateway's list of models, are in the operator's
prompt to the next session and stay out of this repository. No window size is known.

**What the operator asked for that day, in their words**: *"I want the Analyst AI
tool to show some type of indicator that shows that it is thinking when it is
working so that I don't think its doing nothing or stuck. I also want it to have
the same setup as Claude does where I can pick the model and enter responses where
it holds them in memory until its finished or I can send then by hitting a button
and the other features as well. Use your discretion."* Today the page shows
nothing between the question and the model's first words, which on a file of this
size is long.

#### The chat: a question waits for the file that is still being read (C1)

- **The defect.** The message box can be used while a file is being read, which for
  the operator's file takes about two minutes. A question sent in that time was
  answered without the file, and nothing said so.
- **The server refuses it**: 409 `still_reading`, with the names of the files.
  `Conversation.reading` has each file from the moment the server holds it until it
  is attached, under the id it will have as an attachment. Nothing of the question
  is kept, sent or logged. There is one register of what is being read, this one:
  the live count of the reader design's step 8 should use it.
- **The page refuses it first**, and for the whole drop, because the server learns
  of a file only when its turn comes. The question stays in the box as it was typed.
- **A drop, an answer and an error stay with the conversation they are for.** The
  refusal sends the analyst to a new chat, and an answer used to be drawn into
  whichever conversation was open when its first word came.
- **A page that did not send the file**, because it was reloaded or is a second tab,
  asks the server every two seconds how the read ended, and says so if the file did
  not arrive.
- **A question refused for its size leaves the conversation again.** It used to stay,
  and went out a second time with the next one.
- **An answer whose connection is lost says so.** It looked like a whole one.

Suite: **`3503 passed`** with #138 merged in, `ruff` clean. **No model and no real
schedule took part**: the reads are held back by a stand-in, in a real browser. An agent built it, two attacked
it and a fourth repaired it. The two findings that mattered most were an answer drawn
into the wrong conversation, and a question that vanished from the screen while a
project's documents were searched for it. The session then read the code, ran the
suite, ran the new browser tests twelve times under load and broke the code in nineteen
ways of its own. One went unnoticed, a page that never stops asking about a file whose
conversation is gone, and has a test now. By the last agent's account its own 78
breakages are each caught.

**Not covered, and left for item 1 of `NEXT-SESSION-PROMPT.md §2` or later:**

- A document on its way into a project workspace holds no question back.
- A page that is reloaded during a drop forgets the files whose turn had not come.
  If a read fails before such a page opens the conversation, nothing says so.
- An answer that was cut off is stored without a mark, and looks whole when its
  conversation is opened again.
- "Could not change the project for this conversation." is wiped as soon as it is
  said, because `selectProject` opens the conversation again right after it.
- Two questions sent in the moment the first conversation is being made both go out,
  as they did before this unit (tried on both): `send` notes that it is sending only
  after that moment.

### 8.1at Session of 2026-12-23, the second: the calendars that tasks follow

The operator, of the note that two task calendars were not read: *"You need to
resolve this and figure out how to read these calendars."* They are read now:
the project's calendar and each one a task names, with the hours of the week,
every exception and every special work week, and which tasks follow which.

**Every name was looked up on Microsoft's page first**, 43 pages and searches, by
the session and not by an agent. Then a probe asked the operator's Project, on a
copy that was not saved, about the calendars in use, the built-in ones, and one
made up to hold the cases the file does not. **What Microsoft does not document,
seen there (build 16.0.20625):**

- **A shift's time is text**, "8:00 AM", in the form Windows is set to. An unused
  shift answers the number 0 twice. Midnight is "12:00 AM", at either end, so a
  day worked around the clock is "12:00 AM" to "12:00 AM" in `Shift1`.
- **`Exception` has no `Working`**, and only its hours say whether the day is
  worked. A file can have exceptions that make a day a working one.
- **One exception can be a holiday every year for nine years.** `Start` and
  `Finish` are then the bounds of the pattern, and `Finish` can fall before that
  year's day, so `Occurrences` is the count to trust.
- `Month` counts from 1, where the XML form counts from 0.
- **In a special work week, a day left at the usual hours and a day that is off
  give the same answer.** The text says that Project does not say which.
- No calendar in the file had a base calendar of its own.

**How it is read** (`MPProjectParser._calendars_in_use`):

- A value Project refuses refuses the file, as everywhere. An answer that is not
  understood makes that one calendar "not read", all of it: a day whose hours were
  left out would read as a day off. The old note stands for that case only.
- **The tool's own calculation never sees any of it.** `calendar_math` takes an
  exception for an unbroken run of days off, so a yearly holiday would have been
  nine years without work. `Schedule.calendars` is as it was;
  `Schedule.calendars_in_use` is new and is only shown.
- The model gets a CALENDARS section. Each passage names its calendar, because a
  workspace hands them out one by one. A pattern is put in words with its count,
  and one without words is said to be one.
- The line under the file counts the calendars and their exceptions; the check has
  a line of its own, and `check --compare` prints the section below its line, to
  hold against Project's Change Working Time window.

**Still not read**: the calendars of resources, which can move a task that has one.
The text says so.

One agent reviewed it before the push, with no connected tool. All five of its
findings were real and are fixed, each with a test: a task whose calendar was not
read looked as if it followed the project's; another calendar could be taken for
the project's when that one was not read; "days off: N" counted entries and not
days, and a daily entry whose count disagreed with its dates was called an
unbroken run; hours that overlap, as from a 12-hour clock without AM and PM, were
shown as real; and rows for other projects' tasks were said to follow this file's
calendar.

Suite: **`3425 passed`**, `ruff` clean. Thirty-seven deliberate breakages, each
caught; six were caught only after a test was added for them.

**On the workstation, 2026-12-23**, at `d2803dc`: both calendars read with every
exception Project lists, no value refused, nothing asked again, and each of the
2,125 rows accounted for by exactly one calendar. The two exceptions shown as
days worked are the ones for which `Calendar.Period(day).Working` had answered
True in the probe; for those of the rest that the probe asked about, it answered
False. The calendars took 7.8 s of a read of 117 s. The task calendar notes are
gone; the one note left is about `Units` (START HERE, item 2).

**An idea from that run, not built and not asked for**: a calendar whose holidays
stop before the schedule does makes later dates look earlier than they will be.
Both calendars of that file do. It could be counted under POINTS TO CHECK, from
the last exception and the project's finish.

### 8.1au Session of 2026-12-23, the third: the chat shows that it is working

Item 1 of START HERE, the operator's wish of the same day (`§8.1as`, their
words). Screenshots with made-up data went to them before it was published.

**What there is now**

- **The sign.** A line over the message box from the moment of sending: what is
  happening, for how many seconds, and Stop. It names the conversation when that
  is not the one on screen.
- **Held messages.** What is sent during an answer waits in sight and goes out
  when the answer is complete, in order. Send now stops the answer first; Edit and
  Remove. After an answer that is not whole they wait for the analyst, because they
  were written with another answer in mind. One question is answered at a time, in
  the whole page and not for each conversation.
- **The model picker**, by family. Its value goes with each question, because what
  it saved in the session can still be on its way. The server keeps the gateway's
  list in memory, without the names that say "embed" or "image". Saving a key gets
  the list. "Test connection" keeps the model that was chosen.
- **Replies are drawn** (`reply.js`): tables, lists, headings, bold, code, all as
  text nodes. No link and no picture is made. What is not understood is shown as
  it was written, a row with too many cells keeps them, and a dash or a ">" before
  a line stays there, because it can be a sign of the figure after it. A star is a
  mark only where it cannot be a wildcard, a footnote or a multiplication.
- **Copy** gives the text and, for Word and Excel, the tables. Not when a cell looks
  like a formula: a name in a schedule can be written to be one.
- **Each answer names its model and its time**, here and in an export, which used
  to name whichever model was selected when it was made.

**How a silence is survived** (`app/chat/listening.py`). The model is heard on a
thread of its own, and the answer's stream gets a turn four times a second. In a
silence it writes an empty frame: that is the only way to learn that a page is
gone. **Stop is a request** (`POST /chat/conversations/<id>/stop`) and not a
hang-up, so that the half answer is stored before the next question is asked.

**An answer that is not whole is marked** (`Ending` in `conversation.py`) in the
page, in an export, in what is copied, and in what the model is sent with the next
question: stopped, cut off, failed, or ended by the gateway (its length limit, a
filter), whose `finish_reason` was not read before. **A stream that ends without
saying so is an error**: a connection that dropped in the middle of an answer looked
like its end. The same for a local model. A question that got no answer has a turn
that says so.

**Both small gaps of `§8.1as` that this touched are closed**: two questions while
the first conversation is being made, and the answer that looked whole.

**Left out, on purpose**: several answers at once, editing or repeating a question
that was sent, renaming and deleting single conversations, searching them, and
keeping held messages over a reload.

**Known**

- After a Stop the gateway's connection is closed when its next word arrives, not
  before, because the thread is waiting in the network library until then. The line
  in the egress log is written at once.
- Two tabs can ask in one conversation at the same time, as before. The second one
  does not show that the first is being answered, and the answers are stored in the
  order in which they end. Each has the `question_id` of its question now, so they
  can be paired.
- A paste into Word or Excel, a screen reader and Edge were not tried.

One agent reviewed it before the push, with no connected tool, and found seventeen
things. Sixteen are fixed, each with a test but for what a screen reader is told;
the seventeenth is the two tabs. The five that mattered: the dropped connection;
`*.mpp` and `> 10 days` losing a character; two thousand characters of dashes that
took the page down; a held question that vanished when its conversation could not be
made; and a test of this unit that failed now and then, with a real race behind it.

Suite: **`3619 passed`**, `ruff` clean. Sixty-eight deliberate breakages. The
first round of them proved little: the unsteady test had "caught" half of them, and
was found out because the names of the tests that failed were read. Of the rest,
nine went unnoticed until a test was added or sharpened, one changed nothing and its
code was taken out, and all are caught now. The new tests were run against the code
before this unit: 41 of the first 42 in the browser failed there, and the one that
did not was sharpened.

### 8.1av Session of 2026-12-23, the third, second unit: the copy that a stop left

The operator: *"stopping Analyst AI while a file is being read leaves the temporary
copy of my schedule on disk, and nothing clears it at the next start"*, to be fixed
*"without deleting anything the old dashboard stored"*, and *"show me what it would
delete before it deletes anything"*. `designs/SILENCE-LIMIT.md` section 10 named
the uploads folder. **There were two more places**: a document added to a project
was copied to a `tmp…` file straight in `%TEMP%`, and the files of a zip to an
`asas_zip_…` folder there.

- **Every copy is made in one place now**, `being_read` in the uploads folder, in a
  directory of the process that makes it (`new_copy` in `app/documents/scratch.py`).
  The process holds a lock there while it runs, which Windows and POSIX let go of
  however it ends. The next start (`app/main.py`) deletes the copies in directories
  without one and says how many. A second copy of the tool that is reading at that
  moment keeps its file. The dashboard never writes there: its folders are 32 hex
  digits.
- **What earlier versions left is shown and not deleted by itself**, because nothing
  on disk says for certain whose it was: `python -m app.documents.leftovers` lists it
  with sizes and dates, and deletes only the numbers that are typed. Schedules are a
  list of their own, because a dashboard file whose record is missing cannot be told
  from a copy, and the list says so. A folder of
  the uploads folder with a dashboard record in it, or with anything else the chat
  never wrote, is passed over whole and counted.
- **The hidden Project that such a stop leaves is another matter**, and is still
  there: `SILENCE-LIMIT.md`. While it has the copy open, the copy cannot be deleted,
  and the start says so.

One agent reviewed it before the push and found eleven things, all fixed: a disk that
refuses locks made it create directories for ever; an error in the clean-up kept the
tool from starting; the list could only be deleted whole; and it now deletes nothing
but files with a made-up name in folders with one, and follows no link.

Suite: **`3654 passed`**, `ruff` clean. Nineteen deliberate breakages of the code as
it is now, all caught.

**On the workstation, 2026-12-23**, at `c6b431c`: the lock test on a made-up file was
good (kept while it was read, deleted after its process was ended, no folder left),
and nothing was listed. **That output showed what nobody had thought of**: the
temporary folder there is `Temp\3`, one for each remote desktop session, and after
the next sign-in it has another number. A copy left in one would not have been found
from the next. The clean-up and the list now look through the user's `Temp` and every
numbered folder in it, unless `UPLOAD_ROOT` names a place. The lock works between
sessions as it does between processes.

**The same number reaches further.** With their variables unset, the project
workspaces (`PROJECT_ROOT`) and the audit trail (`EGRESS_LOG_PATH`) are in that
temporary folder too. Asked on the workstation at `4e57bf0`: nothing left in `Temp`
or `Temp\3`; `PROJECT_ROOT` is set to a folder of its own; **`EGRESS_LOG_PATH` is
not set**, and the trail in `Temp\3` is one file of 6,646 bytes. There is no other
numbered folder, so whatever trail earlier sessions had is not in `Temp` any more.
The operator was given a script that sets the variable for their user and copies the
file, and ran it. ~~To do in the code~~: done, `§8.1ax`.

### 8.1aw Session of 2026-12-23, the third, third unit: a cost has no units

The operator met *"Units is not a number and is shown as 1, for 11 resource
assignment(s)"* and asked for a deep dive: where the disconnect is, what Project is
trying to relay, and whether it is an issue.

**It is not an issue of the file.** A probe on the workstation asked `Units` of all
197 assignments: 186 of work resources answered a number, and the 11 that did not are
all of one cost resource and answered an empty text, as `Work` does there. A cost
resource is money and has no units. Microsoft's page on `Assignment.Units` does not
say so. **The disconnect was the reader's**: it asked for a number that cannot exist,
and said "shown as 1" of a value that nothing shows. A blank from a cost resource is
taken for what it is now, and `ResourceAssignment.units` is `None` there. Anything
else it answers is kept or told, because the blank was seen in one file only. For work
and material a blank is still told, as "left out".

**Seen on the way**: `Cost` and `ActualCost` of all eleven are 0. The reader reads no
costs, so nothing says that a cost resource has no money on it. A candidate for
`designs/MISSING-DATA.md`.

One agent reviewed it before the push: no consumer of `units` breaks on `None`, and
nothing of a work or material resource is lost in silence. The first version did not
ask a cost resource at all, and would have passed over a number without a word.

Suite: **`3657 passed`**, `ruff` clean.

### 8.1ax Session of 2026-12-23, the fourth: Enter stops it, and the trail stays

**The Stop icon.** The operator clicked it several times and Analyst AI kept
running. The process was one that the script recognizes. **Reproduced here by
running the script**: it asked `Stop it? (y/N)`, Enter meant no, it said "Left
running." and asked for Enter again. That is what the operator most likely met; what
they pressed was not recorded. Enter stops it now, N leaves it running, and an answer
that is neither is not taken for a yes. The last thing said is STOPPED, NOT STOPPED
with the reason, or NOT CONFIRMED.

**Seen on the way**: where Windows refused to end the process, or any call failed,
the script ended there and its window closed with it, so nothing was said at all.
And the process is asked for again after the question, which can stand for hours,
because Windows gives a process number out again.

**The reviewing agent found what twenty deliberate breakages had not.** "Nobody
listens" and "the query failed" are both an error to `Get-NetTCPConnection`, and
silencing them made a failed query a green STOPPED. The first stand-in for it threw
where the cmdlet does not, and took any argument, so neither that nor a wrong
argument could show. **A stand-in for Windows has to refuse a wrong call.** It also
says now when Analyst AI runs on another port, and ends ours when something else
listens on the same one.

`tests/test_stop_script_runs.py` **runs** the script in PowerShell, with the port and
the processes made up. The tests before it looked for words in its text and were all
green while it did the wrong thing. They skip where there is no PowerShell, as in the
managed container (`PWSH` can name one: the Linux archive of PowerShell's GitHub
releases runs from any folder), and **fail** on a CI runner without one.

**Run on the workstation, 2026-12-23**, at `3f1d517`, in Windows PowerShell
5.1.26100.10248, against a test copy of the tool on a port of its own: with N the
window ended with 1 and the copy kept running, with Enter it ended with 0 and the copy
was gone. The desktop icon itself was not clicked.

**The audit trail's default place** is `%LOCALAPPDATA%\AnalystAI-Log\ai-transactions.jsonl`
now, and `~/.local/state/AnalystAI-Log` elsewhere. It was the temporary folder, which
on the workstation is `Temp\3`, one for each remote desktop session. **The operator's
own trail was moved by them the same day**: `EGRESS_LOG_PATH` is set for their user to
`C:\Tool\AnalystAI-Log\ai-transactions.jsonl`, with the 15 entries that were left,
the first of 2026-12-23. Do not ask them to move it again. A trail that somebody else
has in a temporary folder is not brought along.

**The test suite wrote into the trail of whoever ran it**, wherever the variable
pointed: tests are refused on purpose, and a refusal is a line. It has one of its own
now (`conftest.py`).

**Left as it is**: `PROJECT_ROOT` still defaults to the temporary folder, on purpose
(`app/projects/store.py`), because it holds content. The operator has it set.

Suite: **`3698 passed`**, `ruff` clean. Thirty-three deliberate breakages of the code as it is
now, all caught.

### 8.1ay Session of 2026-12-23, the fourth, second unit: the driving path in the chat

The operator asked the chat how many tasks on the driving path to one task are not
complete. It answered that it was given no driving path, which was true, and offered
to trace the links by hand. The operator: *"This is incorrect."*, with the path that
the SSI add-on gives in Microsoft Project, and *"Teach the LLM how to accomplish this
task in the future or fix the code or whatever you have to do to resolve this."*

**The tool calculates it and the model says it.** Walking eighty links through six
hundred thousand characters of table is what a model gets wrong. When a question
names a Unique ID, the path to that task goes with the question: the counts, the
tasks that are not complete, and a table of all (`app/documents/driving_text.py`).
It stays for the questions after it. The parsed `Schedule` is kept beside the text
for that, in memory only (`ExtractedDocument.schedules`).

**It is measured on Project's own dates** (`app/engine/driving_trace.py`), and not on
this tool's CPM pass as `driving_path.py` is, which knows no holidays, no task
calendars and no progress. `app/engine/working_hours.py` counts the working time
between two dates on the calendars that `§8.1at` reads, holidays and their patterns
included, and says when a day was not understood.

**Held against the operator's file, 2026-12-23:**

- The path was the one SSI gives: 76 tasks of 76, none more.
- The smallest slack of a task's links was the free slack Project states, to the
  minute, for 1,014 of 1,016 unfinished tasks, and none of them differed on whether
  there is any. The two that differ are tied to finished work.
- That settled whose calendar counts: the predecessor's. On the successor's, five
  more differed.

The comparison is not in the repository, because it is the operator's file.

**What the reviewing agent found, on the operator's file and on made-up ones.** It
matched SSI and was still wrong in eight ways, all fixed, each with a test. Every
summary task was given a path of one task, with confidence. A link the reader had left
out was not mentioned. A row number was taken for a Unique ID, and "of the 76 tasks",
"top 10" and "2026" for tasks, until the one asked about was pushed out. An elapsed lag
through an inactive task was counted as working time. Work that began too early was
said to be driven by what it had not waited for. **One true answer on one path proves
that path.**

**What stands beside a count** when it is not certain, with the links: a predecessor
link that was not read; a link that could not be measured; a day that was not
understood; a lag between two calendars that disagree, because Microsoft does not say
on whose it runs (searched 2026-12-23); a link that was broken; and a link on a summary
task, which is not followed down to the work under it.

**Which task is meant**: "UID 42" and "Unique ID 42" in their usual spellings, "path to
42" and "what drives 42". Not "task ID 42" and not "row 42": the model asks. Not a name.

**Not known, and not to be claimed**

- One path was held against SSI, and every task on it was unfinished. How SSI treats
  finished work and broken links is not known.
- The operator's file has no elapsed lag, no lag between two calendars, no link on a
  summary task and no broken link. Those are tested on made-up schedules only.
- The calendars of resources are not read. One can move a task, and its links then
  show slack that nobody has. The text says so with every path.
- It works for a file attached to the conversation. A project workspace keeps text
  only, and the text says that it cannot be done there. An .xml or .xer file is not
  read into a `Schedule` either.
- **No model has answered with the new section yet.** On 2026-12-23 the operator's
  question went out with it, and the gateway refused with HTTP 429: the budget of their
  key for the month was used up. They expect a new one at the end of the month. Ask the
  same question then, first thing: 76 with the task itself, 75 without.

**On the workstation, 2026-12-23, at `0489a06`**: `python -m app.parsers.check` read the
file in full in 107 s, and the chat read it in two minutes. **Two reads before those
failed**, in a test copy of the server that a script had started with
`-WindowStyle Hidden` while a message box of the script stood open: one ran into the
five minutes, and in the next Project stopped answering part way. Its process was
still there, and Windows had logged no crash and no hang. Started as the desktop icon
does it (`-NoNewWindow`), the same commit read the file at the first try. That the way
of starting was the cause is likely and not shown. Do not start the server hidden, and
see `designs/SILENCE-LIMIT.md`: nothing told the operator slow from stuck.

**What a question costs.** The whole text of the file goes with every question, so
every question of a conversation pays for it again, and a second version of the file or
a second model multiplies it. That is a design question for items 4 and 5 of START
HERE, and it was not looked at before the budget ran out.

Suite: **`3789 passed`**, `ruff` clean. Fifty-five deliberate breakages: three went
unnoticed; two got a test, and the third was code that did nothing and is gone.
