# AM18 Cross-Reference Matrix — Audit Artifact

**Session:** AM18 doc-only — §2.26 Block 1 rewrite + cross-section drift audit
**Branch:** `am18-rewrite-2-26-block-1-and-drift-audit`
**HEAD before branch:** `0c0e636` (`AM17: stale citation refresh + L1814 fragment + M14 block structure (doc-only) (#61)`)
**Base:** `main` @ `0c0e636`
**BUILD-PLAN.md line count:** 3987 (at `0c0e636`) → 4253 (post-AM18), Δ +266 lines
**Scope:** Rewrite §2.26 Block 1 against origin/main reality (split into Block 1a parser-independent + Block 1b parser-dependent); introduce `Severity.ERROR` as the canonical can't-run state (enum change DEFERRED to the Block 1a code PR — AM18 is doc-only); sweep-audit §2.27, Milestone 14, and Milestone 15 for spec-vs-code drift; surface findings; defer fixes to AM19+.
**Code touched:** None. Zero `.py`, zero `tests/`, zero `app/` changes.

---

## 1. Evidence base — STEP 1 re-verification (verbatim)

The M13b Block 1 STEP 1 divergence report (build-chat, 2026-05-19)
claimed six structural divergences plus a metric-module-shape claim.
Each was re-verified against the live repo at `0c0e636` before drafting
the rewrite (H19: verify before drafting). Commands and output below.

### Evidence 1 — `app/metrics/dashboard/` pre-exists with M13a content (Divergence 1)

```
$ ls app/metrics/dashboard/
__init__.py
mock_provider.py
provider.py

$ cat app/metrics/dashboard/__init__.py
"""Executive Dashboard metrics-provider layer (M13 Block 2)...."""
from app.metrics.dashboard.mock_provider import MockMetricsProvider
from app.metrics.dashboard.provider import MetricsProvider, get_active_provider
__all__ = [
    "MetricsProvider",
    "MockMetricsProvider",
    "get_active_provider",
]
```

**Verdict: PASS.** Package exists; ships `MetricsProvider`,
`MockMetricsProvider`, `get_active_provider`. `real_provider.py` does
not exist. → Block 1a EXTENDS `__init__.py`; does not overwrite.

### Evidence 2 — `Severity` has no `ERROR` member (Divergence 2)

```
$ grep -A 15 '^class Severity' app/metrics/base.py
class Severity(StrEnum):
    """Three-state severity ordering used by every metric...."""
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
```

**Verdict: PASS.** Three members only. → AM18 introduces
`Severity.ERROR` (impl in the Block 1a code PR).

### Evidence 3 — `MetricResult` frozen + six required fields (Divergence 3)

```
$ grep -B 2 '^class MetricResult' app/metrics/base.py
@dataclass(frozen=True, slots=True)
class MetricResult:
```

`python3 -c "import dataclasses; from app.metrics.base import MetricResult; ..."`
failed in-sandbox with `ModuleNotFoundError: No module named 'flask'`
(importing `app.metrics.base` triggers `app/__init__.py`, which imports
Flask — not installed in the doc sandbox). Fields were therefore read
directly from `app/metrics/base.py`:

```
    metric_id: str                                  # REQUIRED
    metric_name: str                                # REQUIRED
    severity: Severity                              # REQUIRED
    threshold: ThresholdConfig                      # REQUIRED
    numerator: int                                  # REQUIRED
    denominator: int                                # REQUIRED
    offenders: tuple[Offender, ...] = field(default_factory=tuple)
    computed_value: float | None = None
    notes: str = ""
```

**Verdict: PASS.** Frozen dataclass; six required fields
(`metric_id`, `metric_name`, `severity`, `threshold`, `numerator`,
`denominator`). → Error-state `MetricResult` must populate all six.

### Evidence 4 — no `Schedule` / `CPMResult` in the web layer (Divergence 4)

```
$ grep -rn 'CPMResult' app/web/
(no output)
$ grep -rn 'Schedule(' app/web/ ; grep -rn 'import Schedule' app/web/
(no output)
```

**Verdict: PASS.** The web layer constructs/holds neither. → Block 1b
drill-down is gated on M14 supplying a parsed `Schedule` + `CPMResult`.

### Evidence 5 — no `app/web/routes.py`; Flask Blueprint pattern (Divergence 5)

```
$ ls app/web/
__init__.py
dashboard_view.py
static
templates
upload_routes.py
upload_view.py

$ grep -n '@.*\.get\|@app\.route\|@.*\.post' app/web/dashboard_view.py app/web/upload_view.py app/web/upload_routes.py
app/web/upload_view.py:64:@upload_view_bp.get("/")
app/web/upload_view.py:78:@upload_view_bp.post("/end-session-form")
app/web/upload_routes.py:63:@upload_bp.post("/upload")
app/web/upload_routes.py:111:@upload_bp.get("/session/files")
app/web/dashboard_view.py:157:@dashboard_view_bp.get("/dashboard/<file_id>")
```

**Verdict: PASS.** No `routes.py`; no `@app.route`. Blueprints
(`upload_view_bp`, `upload_bp`, `dashboard_view_bp`). → Block 1b extends
`dashboard_view_bp` with `/dashboard/<file_id>/metric/<metric_key>`.

### Evidence 6 — `classification_toggle` is JS, not Jinja (Divergence 6)

```
$ find app/web -name 'classification_toggle*'
app/web/static/js/classification_toggle.js

$ grep -rn 'classification_toggle' app/web/templates/
app/web/templates/dashboard.html:257:<script src="/static/js/classification_toggle.js" defer></script>
```

**Verdict: PASS.** A `.js` asset loaded via `<script>` — not a Jinja
partial / `{% include %}`. → Block 1b loads it via `<script>`.

### Evidence 7 — 14 metric modules; non-uniform `run_*` signatures (10 schedule-only, 4 take `cpm_result`)

```
$ ls app/metrics/ | grep '\.py$' | grep -vE '__init__|base|exceptions|options|baseline|README'
baseline_execution_index.py   critical_path_length_index.py
critical_path_test.py         hard_constraints.py
high_duration.py              high_float.py
invalid_dates.py              lags.py
leads.py                      logic.py
missed_tasks.py               negative_float.py
relationship_types.py         resources.py
```

`run_*` signature sweep (representative):

```
run_logic(schedule, options)                          # schedule-only
run_high_float(schedule, cpm_result=None, options=None)   # takes cpm_result
run_negative_float(schedule, cpm_result=None, options=None) # takes cpm_result
run_critical_path_test(schedule, cpm_result=None, options=None) # takes cpm_result
run_cpli(schedule, cpm_result=None, options=None)     # takes cpm_result (module critical_path_length_index)
run_bei(schedule, options)                            # schedule-only (module baseline_execution_index)
```

Schedule-only (10): logic, leads, lags, relationship_types,
hard_constraints, high_duration, invalid_dates, resources,
missed_tasks, bei. CPMResult-consuming (4): high_float, negative_float,
critical_path_test, cpli.

Canonical `metric_id` form is **"DCMA-NN"** (verified: `_METRIC_ID =
"DCMA-1"` … `"DCMA-14"` in the modules; `tests/test_metrics_integration.py`
keys results `"DCMA-1"` … `"DCMA-14"`). The pre-AM18 `"metric_01"` key
scheme was spec drift.

**Verdict: PASS.**

### Evidence summary

| Claim | Verdict |
|---|---|
| Divergence 1 — `dashboard/` pre-exists with M13a content | PASS |
| Divergence 2 — no `Severity.ERROR` | PASS |
| Divergence 3 — `MetricResult` frozen + 6 required fields | PASS |
| Divergence 4 — no `Schedule`/`CPMResult` in web layer | PASS |
| Divergence 5 — no `app/web/routes.py`; Blueprint pattern | PASS |
| Divergence 6 — `classification_toggle` is JS, not Jinja | PASS |
| 14 metric modules; 10 schedule-only / 4 take `cpm_result` | PASS |

All seven PASS. Zero FAIL. The rewrite was drafted against verified
evidence.

---

## 2. §2.26 Block 1 divergence table

| # | Divergence claim | Verification command | Output snippet | ✓/✗ |
|---|---|---|---|---|
| 1 | `dashboard/` pre-exists (M13a content) | `ls app/metrics/dashboard/` | `__init__.py mock_provider.py provider.py` | ✓ |
| 2 | No `Severity.ERROR` | `grep -A15 '^class Severity' …/base.py` | `PASS / WARN / FAIL` only | ✓ |
| 3 | `MetricResult` frozen, 6 required fields | `grep -B2 '^class MetricResult'`; read fields | `@dataclass(frozen=True, slots=True)`; 6 no-default fields | ✓ |
| 4 | No `Schedule`/`CPMResult` in web layer | `grep -rn 'CPMResult\|Schedule(' app/web/` | (empty) | ✓ |
| 5 | No `routes.py`; Blueprint pattern | `ls app/web/`; route-decorator grep | `dashboard_view_bp` etc.; no `routes.py` | ✓ |
| 6 | `classification_toggle` is JS | `find`; template grep | `static/js/classification_toggle.js`; `<script>` in `dashboard.html:257` | ✓ |

All six divergences confirmed against origin/main. §2.26 Block 1 was
rewritten accordingly: Block 1a (provider + tests, parser-independent)
and Block 1b (drill-down, parser-dependent, deferred behind M14).

---

## 3. §2.27 (M-Export) drift table

§2.27 spans BUILD-PLAN lines 2139–2602. It is a milestone-introduction
doc describing mostly NEW (build-fresh) files plus references to
existing contracts.

| §2.27 claim | Live-repo verification | Match? |
|---|---|---|
| `archive/prior-build-2026-04-16/app/export/` exists (build-fresh source NOT ported) | `ls` → `__init__.py docx_report.py pdf_report.py xlsx_export.py` | ✓ |
| `app/export/` is NEW (build-fresh; absent now) | `ls -d app/export/` → ABSENT | ✓ |
| `app/export/docx_report.py` / `xlsx_export.py` / `pdf_report.py` NEW | ABSENT (correct, future) | ✓ |
| `app.engine.duration.minutes_to_working_days` (§2.16) | `grep` → `app/engine/duration.py:25:def minutes_to_working_days(...)` | ✓ |
| `ManipulationScoringResult`, `SlackState`, `SeverityTier` | `grep` → all in `app/contracts/manipulation_scoring.py` | ✓ |
| M9 `ComparatorResult` | exists (`app/engine/delta.py`; `app/engine/comparator.py`) | ✓ |
| `requirements.txt` exists; export deps not yet pinned | `ls`/`grep` → present; no python-docx/openpyxl/reportlab | ✓ |
| `Schedule.source_file_name` "contract field already present by M13b" (AC 8) | `grep -rn 'source_file_name' app/` → **NOT FOUND**; `Schedule` exposes `name` | ✗ |
| `metric_detail.html` cited as "M13b Block 1 deliverable" (AC 5) | post-AM18 it is a **Block 1b** deliverable (deferred); label now stale | ✗ (cross-ref) |

**§2.27 totals:** 9 verifiable claims · 7 ✓ · 2 ✗.
The `Schedule.source_file_name` claim is a HARD structural assertion
(a named contract field stated to "already" exist) that is false.

---

## 4. Milestone 14 drift table

M14 (`### Milestone 14`) spans BUILD-PLAN lines 3963–4049.

| M14 claim | Live-repo verification | Match? |
|---|---|---|
| `CPMOptions.auto_synthesize_calendar` default `True` (Block 3 flips → `False`) | `app/engine/options.py:32 class CPMOptions`; `:45 auto_synthesize_calendar: bool = True` | ✓ |
| `pyproject.toml` (Block 2 ruff/mypy config) | `ls` → present | ✓ |
| `.github/workflows/ci.yml` (Block 2; not marked NEW) | `ls` → present (M14 hardens) | ✓ |
| `tests/conftest.py` (Block 1) | `ls` → present | ✓ |
| `tests/test_end_to_end.py` NEW (Block 1) | ABSENT (correct, future) | ✓ |
| `tests/fixtures/` (Block 3 sweep) | `ls -d` → present | ✓ |
| "synthetic `ScheduleData` factory" (Block 1 file scope) | no `class ScheduleData` in `app/`; model is `Schedule` | ✗ |

**M14 totals:** 7 verifiable claims · 6 ✓ · 1 ✗.
The `ScheduleData` reference is a non-existent type name; the model is
`Schedule`. This is a doc-wide shorthand (also in §7.2 / §7.4), not an
M14-local error — non-critical.

---

## 5. Milestone 15 drift table

M15 lives in §2.25 (Amendment AM15 — Milestone 15 introduction),
BUILD-PLAN lines 1143–1442. There is no standalone `### Milestone 15`
in §5.

| M15 claim | Live-repo verification | Match? |
|---|---|---|
| `app/ai/router.py` + `select_client(classification)` | `router.py:21:def select_client(classification: str) -> AIClient:` | ✓ |
| `app/ai/ollama_client.py:18-19` = `OLLAMA_DEFAULT_ENDPOINT` / `OLLAMA_DEFAULT_MODEL` | `:18 OLLAMA_DEFAULT_ENDPOINT = "http://localhost:11434"`; `:19 OLLAMA_DEFAULT_MODEL = "schedule-analyst"` | ✓ |
| Default endpoint/model values (`http://localhost:11434`, `schedule-analyst`) | match exactly | ✓ |
| `app/ai/claude_client.py` + `ClaudeClient` | present; `is_available` / `generate` | ✓ |
| `app/ai/llamacpp_client.py` NEW | ABSENT (correct, future) | ✓ |
| `app/config.py` + `Config` | `config.py:18:class Config:` | ✓ |
| `app/routes/ai_analyze.py` | present (`app/routes/` = `ai_analyze.py`, `classification.py`, `health.py`) | ✓ |
| `OllamaClient`/`ClaudeClient` already satisfy `is_available()->bool`, `generate(prompt)->Iterator[str]` | `AIClient` ABC + both clients implement | ✓ |
| `ClientUnavailable` (contract: "raises ClientUnavailable on transport failure") | `grep -rn 'ClientUnavailable' app/` → NOT FOUND; absent from M15 file-by-file scope | ✗ |
| Disambiguation note: "Milestone 14 … at §5 / line ≈2742" | M14 is at line **3963** (off ~+1221) | ✗ |
| `ConfigError` (raised on invalid `INFERENCE_BACKEND`) | not yet in `app/`; but scoped under `app/config.py` in M15 file-by-file | ✓ (scoped future) |

**M15 totals:** 11 verifiable claims · 9 ✓ · 2 ✗.
Both ✗ are non-critical: `ClientUnavailable` is a contract-exception
name for a future Protocol (missing from M15's own NEW-file scope), and
the `≈2742` line reference is a hedged navigational aid superseded by
the document's growth.

---

## 6. Cross-reference table

Every `§X.Y` / milestone / line cross-reference inside §2.26, §2.27,
M14, and M15 was checked against its cited target.

| Cross-reference (in target sections) | Cited target | Resolves? |
|---|---|---|
| §2.2, §2.4, §2.5, §2.7, §2.9, §2.13, §2.16, §2.17, §2.18 | §2 numbered decisions (`2.N **…**`) | ✓ all present |
| §2.19, §2.20, §2.22 | `### 2.N` headings | ✓ |
| §2.25, §2.26, §2.27 | `## 2.N` headings | ✓ |
| §5 / §6 | `## 5.`, `## 6.` | ✓ |
| §7.4 (integration test scope) | `**7.4 Integration test scope.**` | ✓ |
| §7.7 (manual verification) | `**7.7 Manual verification.**` | ✓ |
| §9.1 (deferral ledger) | `### 9.1 Post-milestone deferral ledger` (L4197) | ✓ |
| M15 note: "§5 / line ≈2742" → Milestone 14 | actual `### Milestone 14` @ L3963 | ✗ (stale line) |
| §2.26 Authority: `CLAUDE.md §6.f` (sub-session decomposition) | CLAUDE.md §6 has no `(f)` sub-item; rule is CLAUDE.md §4 | ✗ (soft) |
| §2.27 / §2.26 cite "§5 Milestone 13b / 15" | §5 has Milestone 13 + 14 only (13b → §2.26; 15 → §2.25) | ✗ (soft imprecision) |
| Skill citations (`dcma-14-point-assessment §§4.x`, `driving-slack-and-paths §x`, `cui-compliance-constraints §2x`, `forensic-manipulation-patterns §x`) | external skill docs, not BUILD-PLAN anchors | n/a (out of anchor scope) |

**Cross-reference totals:** all BUILD-PLAN internal `§X.Y` anchors
resolve. 3 ✗, all non-critical: one stale `≈2742` line number (the
exact class AM17 fixed elsewhere; this M15 instance was added by AM16
and not swept by AM17), one CLAUDE.md `§6.f` mis-citation, one loose
"§5 Milestone 13b/15" attribution.

---

## 7. Summary verdicts

| Section | Claims | ✓ | ✗ | Verdict |
|---|---|---|---|---|
| §2.26 Block 1 (six divergences) | 6 | 6 | 0 | RESOLVED (rewritten) |
| §2.27 (M-Export) | 9 | 7 | 2 | **MATERIAL DRIFT** |
| Milestone 14 | 7 | 6 | 1 | MINOR DRIFT |
| Milestone 15 | 11 | 9 | 2 | MINOR DRIFT |
| Cross-references | (all internal anchors) | resolve | 3 | MINOR DRIFT |

**§2.27 is MATERIAL DRIFT** because of one ✗ on a hard structural claim:
`Schedule.source_file_name` is asserted as an existing contract field
(AC 8) but exists nowhere in `app/`. This is flagged in §2.26's "AM18
rationale" sub-section for AM19+ follow-up.

M14 and M15 are MINOR DRIFT (≤2 ✗, all non-critical). The
cross-reference sweep is MINOR DRIFT (internal anchors clean; stale
line/CLAUDE.md sub-item references only).

### Residual §2.26 drift (out of AM18 scope)

Per the AM18 scope boundary, only §2.26 **Block 1** was rewritten.
The PRESERVED Block 2 / Block 3 file-by-file scope still references
`app/web/routes.py` (lines ~1920, ~1933) and `app/web/views/` — the
same Divergence-5 pattern AM18 corrected in Block 1. §2.26 item (c)
also cites `app/engine/comparator.py` while `ComparatorResult` is
defined in `app/engine/delta.py` (comparator.py exists and re-exports).
These are NOT fixed by AM18 (Block 2/3 are out of the Block 1 rewrite
scope) and are AM19+ candidates.

---

## 8. Closing note — AM18 surfaces, AM19+ fixes

AM18 is doc-only. It rewrites §2.26 Block 1 to match origin/main, splits
it into a parser-independent Block 1a (ships immediately) and a
parser-dependent Block 1b (deferred behind M14), and documents the
introduction of `Severity.ERROR` as the canonical can't-run state — the
enum change itself is implementation and ships in the Block 1a code PR,
not here.

The cross-section sweep SURFACES drift; it does not FIX it:

- **§2.27 (MATERIAL DRIFT)** — `Schedule.source_file_name` (AC 8) does
  not exist. AM19+ either adds the field in code or re-cites the actual
  file-name source-of-truth.
- **M14 (MINOR)** — "synthetic `ScheduleData` factory" names a
  non-existent type (model is `Schedule`).
- **M15 (MINOR)** — `ClientUnavailable` named but absent from code and
  from M15's NEW-file scope; M14 cited at stale "line ≈2742".
- **Cross-refs (MINOR)** — one stale `≈2742` line number, one
  CLAUDE.md `§6.f` mis-citation, one loose "§5 Milestone 13b/15".
- **Residual §2.26 Block 2/3** — preserved `app/web/routes.py` /
  `app/web/views/` references and the `comparator.py` vs `delta.py`
  attribution.

The §9.1 ledger row "Metric 9 / Metric 14 offender-value narrative
enrichment" is UNTOUCHED by AM18; it remains open until M13b Block 1b
ships the narrative (post-M14).
