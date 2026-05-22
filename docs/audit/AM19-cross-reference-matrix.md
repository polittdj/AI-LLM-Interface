# AM19 Cross-Reference Matrix — Audit Artifact

**Amendment:** AM19 — MetricSeverity.ERROR contract bridge spec + M14 Block 1 AC
**Type:** doc-only (`docs/BUILD-PLAN.md` + this matrix)
**HEAD before branch:** `46d6327` (`QA-1: add RealMetricsProvider threshold-table parity test (#63 follow-up) (#64)`)
**Preceded by:** AM18 (PR #62, commit `1785fb0`)
**Date:** 2026-05-22

This matrix records the verbatim evidence behind every AM19 claim (H19) and stress-tests cross-AC consistency (H20). AM19 is narrow: it documents the contract-side mirror of the engine `Severity.ERROR` state and the M14 Block 1 AC that lands it. No `.py` / `.html` / `.css` files are touched.

## 1. Evidence base — verbatim capture at 46d6327

- **E1 — engine `Severity` has ERROR, uppercase values.** `app/metrics/base.py:42` `class Severity(StrEnum)`: `PASS = "PASS"`, `WARN = "WARN"`, `FAIL = "FAIL"`, `ERROR = "ERROR"`. The ERROR member shipped in M13b Block 1a (§2.26 AC 1a-6).
- **E2 — contract `MetricSeverity` has four members, lowercase values.** `app/contracts/dashboard_metrics.py:59` `class MetricSeverity(StrEnum)`: `PASS = "pass"`, `WARN = "warn"`, `FAIL = "fail"`, `NOT_APPLICABLE = "not_applicable"`. No ERROR member at 46d6327.
- **E3 — case asymmetry forces name-based mapping.** Uppercase vs lowercase values; a `.value`-equality converter maps nothing.
- **E4 — no converter exists; the name is free.** `MetricSeverity` appears in `app/metrics/dashboard/` only in `mock_provider.py`; `provider.py`, `real_provider.py`, `__init__.py` have zero matches. No `_to_` / `bridge` / `convert` function in the package. `severity_bridge.py` / `severity_to_metric_severity` claim no existing convention.
- **E5 — `MetricCard` is strict.** A frozen pydantic model that rejects unknown values; an ERROR result with no contract tier raises a validation error at the M14 Block 1 e2e test. (Exact `model_config` to be re-confirmed verbatim in the AM19 audit session.)
- **E6 — renderer ERROR-tier targets.** `dashboard.html:202` `{% if card.severity.value == "not_applicable" %}`. `dashboard.css:25-32` `--color-severity-{pass,warn,fail,na}-{bg,fg}`; `:227-244` `.severity-badge--{pass,warn,fail,not_applicable}`; `:187-199` `.metric-card` border-left per tier.
- **E7 — AC renumber precedent.** `AM17-cross-reference-matrix.md:108-120` documents AM17's prior renumber of M14 ACs with an old→new map. AM19 follows it; the AM17 matrix is a frozen HEAD-stamped snapshot and is NOT retro-edited.

## 2. Contract change

`MetricSeverity` gains a fifth member `ERROR = "error"` (lowercase, matching siblings). Authority: the §2.26 error-surfacing contract introduced `Severity.ERROR` engine-side; the contract layer must mirror it or `MetricCard` rejects every error result.

## 3. Converter spec

`severity_to_metric_severity(Severity) -> MetricSeverity` at `app/metrics/dashboard/severity_bridge.py`, name-based:

| engine `Severity` | contract `MetricSeverity` |
|---|---|
| PASS | PASS |
| WARN | WARN |
| FAIL | FAIL |
| ERROR | ERROR (new) |

Tests `tests/test_severity_bridge.py`: parametrized exhaustiveness over `list(Severity)` + explicit-mapping test of the four equalities.

## 4. M14 Block 1 AC insertion + renumber map

| pre-AM19 | post-AM19 | block | text (abridged) |
|---|---|---|---|
| 1 | 1 | Block 1 | pytest end-to-end, monkey-patched parser |
| 2 | 2 | Block 1 | always-100 manipulation regression test |
| — | 3 (NEW) | Block 1 | MetricSeverity.ERROR + converter + renderer |
| 3 | 4 | Block 2 | regression tests named consistently |
| 4 | 5 | Block 2 | CI workflow + red blocks merge |
| 5 | 6 | Block 2 | coverage artifact |
| 6 | 7 | Block 3 | calendar default flip |
| 7 | 8 | Block 3 | fixtures carry explicit calendars |

## 5. Renderer follow-up scope (M14 Block 1 code PR, not AM19)

`dashboard.css`: `--color-severity-error-bg` / `-error-fg`, `.severity-badge--error`, `.metric-card--error` border-left. `dashboard.html`: extend the `card.severity.value` conditional to handle `"error"`. AM19 contains no `.css` / `.html` text.

## 6. Cross-reference consistency (H20)

- No live `BUILD-PLAN.md` text references M14's flat ACs 3–7 by number; all `AC#` references belong to §2.2/§2.25 (`AC#3/#5`), §2.26 (`AC 1a-N` / `AC 1b-N`), §2.27 (`AC 8`), or milestone-closure sections. The cascade breaks no live in-doc reference.
- `AM17-cross-reference-matrix.md:163` ("preserved verbatim in M14 Block 3 ACs 6 and 7") is a frozen snapshot; post-AM19 those are ACs 7 and 8. Not retro-edited per the historical-artifact convention.
- New AC 3's "(§2.26 AC 1a-6)" citation is consistent with §2.26 AC 1a-6 and `app/metrics/base.py`.

## 7. Residual drift re-deferred to AM20+ (NOT fixed by AM19)

- §2.27 AC 8 — `Schedule.source_file_name` does not exist (`Schedule` exposes `name`). MATERIAL.
- M14 Deliverables — "synthetic `ScheduleData`" names a nonexistent type (model is `Schedule`).
- M15 — `ClientUnavailable` named but absent from `app/`.
- AM16 — stale citation of M14 at "§5 / line ≈2742"; M14 sits near line 3963.
- §2.26 residual — Block 2/3 scope still prescribes `app/web/routes.py` / `app/web/views/`; item (c) attributes `ComparatorResult` to `app/engine/comparator.py` (definition site is `app/engine/delta.py`).

## 8. Closing note

AM19 documents the contract bridge and the AC that lands it; the code ships in the M14 Block 1 PR. AM18-surfaced drift is consciously re-deferred to AM20+. Two-audit ritual (H19/H20): this matrix is the write-side artifact; a separate read-only audit session verifies every citation before merge.
