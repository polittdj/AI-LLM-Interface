# AM17 Cross-Reference Matrix — Audit Artifact

**Session:** AM17 doc-only sweep
**Branch:** `am17-doc-sweep`
**Parent commit:** `d906a11` (AM16 merge)
**BUILD-PLAN.md line count:** 3947 (pre-AM17) → 3987 (post-AM17), Δ +40 lines
**Scope:** Three doc-only concerns folded into one PR — stale citation refresh in §2.26/§2.27, L1814 self-referential fragment fix in §2.26 Motivation, and M14 restructure into three blocks (absorbing §9.1 "Post-M14 cleanup session" entry).

---

## 1. Citation refresh matrix — §2.26

The AM16 insertion (+951 lines, commit `71c3ce6` squashed as `d906a11`) shifted §5 and §9 downstream by ~900 lines. §2.26 retained ten line-number citations pointing at pre-insertion positions. All have been converted to section-anchor form. Line numbers are forbidden in §2.26 cross-references going forward.

| # | §2.26 line (pre-AM17) | Original citation | Pre-AM16 target line | Current target line (post-AM16, informational only) | Post-AM17 section-anchor citation |
|---|---|---|---|---|---|
| A | 1462 | `Milestone 13 (line ≈2738)` | ~2738 | L3627 (`### Milestone 13 — Web UI + transparency / drill-down integration`) | `Milestone 13 (§5 Milestone 13)` |
| B | 1514 | `(per §9.1 ledger, line ≈2948 — "Metric 9 / Metric 14 offender-value narrative enrichment")` | ~2948 | L3901 → L3941 post-M14-restructure (table row "Metric 9 / Metric 14 offender-value narrative enrichment") | `(per §9.1 ledger — "Metric 9 / Metric 14 offender-value narrative enrichment")` |
| C | 1574–1575 | `a standalone template per M13a file scope at line ≈2727` | ~2727 | L3680 (file-by-file list inside `### Milestone 13`, `classification_toggle.html` entry) | `a standalone template per §5 Milestone 13 file-by-file scope` |
| D | 1632 | `(closing the §9.1 ledger entry).` | n/a (no line) | L3941 (table row) | UNCHANGED — already stable section-anchor |
| E | 1791 | `M14 (Integration tests, §5 line ≈2742)` | ~2742 | L3695 → L3697 post-shift (`### Milestone 14 — Integration tests, regression tests, CI`) | `M14 (Integration tests, §5 Milestone 14)` |
| F | 1809 | `(§5 line ≈2738 "Estimated sessions: 1–2. Flag for decomposition...")` | ~2738 | L3691 (Estimated sessions note inside §5 Milestone 13) | `(§5 Milestone 13 "Estimated sessions: 1–2. Flag for decomposition...")` |
| G | 1816 | `the M13 acceptance criteria (line ≈2697 forward)` | ~2697 | L3641 (Acceptance criteria block inside §5 Milestone 13) | `the M13 acceptance criteria (§5 Milestone 13 Acceptance criteria block)` |
| H | 1821 | `the §9.1 ledger entry at line ≈2948` | ~2948 | L3941 (table row) | `the §9.1 ledger entry (Metric 9 / Metric 14 narrative enrichment row)` |
| I | 1844 | `- §5 Milestone 13 (line ≈2697): existing M13 scope and decomposition flag.` | ~2697 | L3641 (Acceptance criteria block) | `- §5 Milestone 13 (Acceptance criteria block): existing M13 scope and decomposition flag.` |
| J | 1846 | `- §9.1 ledger entry (line ≈2948): Metric 9 / Metric 14 narrative enrichment deferred from M7 to M13 (UI).` | ~2948 | L3941 (table row) | `- §9.1 ledger entry (Metric 9 / Metric 14 narrative enrichment row): Metric 9 / Metric 14 narrative enrichment deferred from M7 to M13 (UI).` |

### Drift summary

- Citations A, F, G, I all referenced §5 Milestone 13 anchors at pre-AM16 lines ≈2697–2738 (now §5 lines 3627–3691). Drift: ~+890–930 lines.
- Citations B, H, J all referenced §9.1 ledger row at pre-AM16 line ≈2948 (now L3941 after both M14 restructure and §9.1 row deletion). Drift: ~+993 lines (compounded by AM17 line growth).
- Citation E referenced §5 Milestone 14 at pre-AM16 line ≈2742 (now L3697 after AM17 shift). Drift: ~+955 lines.
- Citation C referenced M13a file scope at pre-AM16 line ≈2727 (now L3680). Drift: ~+953 lines.
- Citation D had no line number — already stable, no edit.

---

## 2. Citation refresh matrix — §2.27

**Subagent B sweep result: ZERO stale citations.** §2.27 spans lines 1871–2334 (pre-AM17) → 1873–2336 (post-AM17, after §2.26 +2 line growth) and contains no `L≈`, `line ≈`, or `line ~` patterns. All ~70 external citations in §2.27 use stable section-anchor form (§X.Y), milestone-ID form (M11, M13, M13b, M14, M15, M-Export), or external skill-doc names.

**Self-referential framing check:** §2.27 contains one self-reference at L2307 (`- §2.26 (this AM): M13b deliverables on which M-Export depends.`) — this is precise, scoped, and necessary to clarify that AM16 introduced both §2.26 and §2.27 simultaneously. NOT a "this amendment" fragment of the kind §2.26 carried. NO edits required.

**Conclusion:** §2.27 is clean. No AM17 edits applied to §2.27. This row of the cross-reference matrix is intentionally empty.

---

## 3. L1814 self-referential fragment fix — §2.26 Motivation

The Type-field framing in §2.26 was reframed to third-person in commit `793a425` (during AM16 hardening) but one body-text instance survived in the Motivation paragraph.

### Old text (verbatim, lines 1807–1817 pre-AM17):

```
  Motivation:
    Milestone 13 was always flagged as a decomposition
    candidate (§5 line ≈2738 "Estimated sessions: 1–2.
    Flag for decomposition into 'base UI + DCMA cards' (13a)
    and 'comparator + driving path + manipulation + AI panel'
    (13b) at build time"). The 13a / 13b split shipped at
    build time when the M13 session under-ran on the UI
    skeleton alone. This amendment formalizes the M13b scope
    that was previously distributed across the M13 acceptance
    criteria (line ≈2697 forward), giving M13b its own
    block-by-block AC list and file scope.
```

### New text (verbatim, lines 1807–1817 post-AM17):

```
  Motivation:
    Milestone 13 was always flagged as a decomposition
    candidate (§5 Milestone 13 "Estimated sessions: 1–2.
    Flag for decomposition into 'base UI + DCMA cards' (13a)
    and 'comparator + driving path + manipulation + AI panel'
    (13b) at build time"). The 13a / 13b split shipped at
    build time when the M13 session under-ran on the UI
    skeleton alone. Milestone 13b formalizes the scope
    that was previously distributed across the M13 acceptance
    criteria (§5 Milestone 13 Acceptance criteria block),
    giving M13b its own block-by-block AC list and file scope.
```

### Change summary

- "This amendment formalizes the M13b scope" → "Milestone 13b formalizes the scope". Mirrors the third-person framing already in the §2.26 Type field as reframed in commit `793a425`.
- `§5 line ≈2738` → `§5 Milestone 13` (Citation F).
- `line ≈2697 forward` → `§5 Milestone 13 Acceptance criteria block` (Citation G).

---

## 4. M14 restructure — flat 5 ACs → three blocks (7 ACs total)

### Pre-AM17 structure (verbatim from §5 Milestone 14, lines 3695–3742)

Flat 5-AC list with no block sub-headings:

1. `pytest -q` passes end-to-end with zero real `.mpp` files and no JVM/COM dependencies on the CI runner. The parser is monkey-patched per `cui-compliance-constraints §2e`.
2. Regression tests referenced in every prior milestone's "Test strategy" section exist and are named consistently (`tests/test_*_regression.py` or similar).
3. The always-100 manipulation bug regression test lives here or in Milestone 11 and is run in CI.
4. CI workflow runs on every push and every PR; a red run blocks merge (configured in branch protection rules, if available, or enforced by review discipline).
5. Coverage report is uploaded as a CI artifact; thresholds above are advisory in Phase 1, enforced in a later phase.

### Post-AM17 structure (block-distributed)

**Block 1 — Conftest factory + end-to-end test:**

- New AC 1 (formerly flat AC 1, unchanged): `pytest -q` passes end-to-end with zero real `.mpp` files and no JVM/COM dependencies on the CI runner. The parser is monkey-patched per `cui-compliance-constraints §2e`.
- New AC 2 (formerly flat AC 3, unchanged): The always-100 manipulation bug regression test lives here or in Milestone 11 and is run in CI.

**Block 2 — CI hardening: mypy + ruff format + sweep:**

- New AC 3 (formerly flat AC 2, unchanged): Regression tests referenced in every prior milestone's "Test strategy" section exist and are named consistently (`tests/test_*_regression.py` or similar).
- New AC 4 (formerly flat AC 4, lightly expanded to make the mypy/ruff binding explicit by reference to Deliverables): CI workflow runs on every push and every PR; a red run blocks merge (configured in branch protection rules, if available, or enforced by review discipline). The workflow runs `ruff` lint, `mypy` (skipping `win32com` on non-Windows), and pytest with coverage per the Deliverables paragraph.
- New AC 5 (formerly flat AC 5, unchanged): Coverage report is uploaded as a CI artifact; thresholds above are advisory in Phase 1, enforced in a later phase.

**Block 3 — Calendar default flip + fixture sweep (NEW ACs, verbatim-sourced from the deleted §9.1 ledger row):**

- New AC 6 (NEW; sourced verbatim from the §9.1 "Post-M14 cleanup session" Item column pre-AM17): `CPMOptions.auto_synthesize_calendar` default flips from `True` to `False`. (Verbatim source: "`CPMOptions.auto_synthesize_calendar` default flip T→F".)
- New AC 7 (NEW; sourced verbatim from the §9.1 "Post-M14 cleanup session" Reason column pre-AM17): Existing M4 / M5 / M6 fixtures carry explicit calendars after the wide fixture sweep so the new default does not regress any prior-milestone tests. (Verbatim source: "Existing M6 fixtures do not universally carry explicit calendars; flipping the default at M7 time would force a wide fixture sweep.")

### AC mapping table (flat → block)

| Pre-AM17 flat AC # | Pre-AM17 verbatim summary | Post-AM17 block | Post-AM17 AC # | Change |
|---|---|---|---|---|
| 1 | pytest -q e2e + parser monkey-patch | Block 1 | 1 | Unchanged |
| 2 | Regression-test naming consistency | Block 2 | 3 | Unchanged |
| 3 | Always-100 manipulation regression | Block 1 | 2 | Unchanged |
| 4 | CI workflow + red blocks merge | Block 2 | 4 | Expanded to bind `ruff`/`mypy` references from Deliverables |
| 5 | Coverage report uploaded | Block 2 | 5 | Unchanged |
| (NEW) | Calendar default flip T→F | Block 3 | 6 | NEW — verbatim-sourced from §9.1 Item column |
| (NEW) | M4/M5/M6 fixture sweep | Block 3 | 7 | NEW — verbatim-sourced from §9.1 Reason column |

### Deliverables paragraph — addition

The M14 Deliverables paragraph was extended with one sentence absorbing the §9.1 work:

> `CPMOptions.auto_synthesize_calendar` default flips from `True` to `False`, with a fixture sweep across the M4 / M5 / M6 test data so every fixture carries an explicit calendar (absorbing the work previously recorded as the §9.1 "Post-M14 cleanup session" ledger entry pre-AM17).

A summary list of the three blocks was also added immediately below Deliverables for at-a-glance scope.

### File-by-file scope — restructured

The flat 4-file scope was redistributed by block:

| Pre-AM17 file | Post-AM17 block |
|---|---|
| `tests/conftest.py` | Block 1 |
| `tests/test_end_to_end.py` | Block 1 |
| `.github/workflows/ci.yml` | Block 2 |
| `pyproject.toml` | Block 2 |
| (NEW) engine module owning `CPMOptions.auto_synthesize_calendar` | Block 3 |
| (NEW) `tests/fixtures/` and per-milestone fixture modules (M4 / M5 / M6 scope) | Block 3 |

### §9.1 ledger row deletion

The pre-AM17 §9.1 row was deleted in full:

```
| `CPMOptions.auto_synthesize_calendar` default flip T→F | M4 / M5 / M6   | Post-M14 cleanup session                | Existing M6 fixtures do not universally carry explicit calendars; flipping the default at M7 time would force a wide fixture sweep.  |
```

The §9.1 table now contains four rows (down from five). The work is preserved verbatim in M14 Block 3 ACs 6 and 7.

---

## 5. STEP 2 conflicts flagged (not forced)

### Conflict: Block 2 name vs. existing ACs

The Block 2 name "CI hardening: mypy + ruff format + sweep" implies mypy/ruff-passing ACs, but no existing flat AC enumerated mypy or ruff. However, `ruff` lint and `mypy` (skipping `win32com` on non-Windows) ARE mentioned in the M14 Deliverables paragraph as part of the GitHub Actions workflow scope. The conservative resolution applied: keep the existing AC 4 (CI workflow + red blocks merge) and lightly expand it to reference the Deliverables paragraph's mypy/ruff binding explicitly. No new mypy/ruff-passing ACs were added to Block 2. The audit session may revisit whether Block 2 needs dedicated mypy/ruff-passing ACs as a separate decision; the present rewrite does not force that decision.

### Non-conflict: M14 Block 3 reference scope

The task brief stated: "§2.26 and §2.27 references to M14 must cite 'M14 Block 3' where the calendar-flip is the referent." Sweep result: neither §2.26 nor §2.27 contains any calendar-flip reference. §2.26 references M14 once (Citation E, the e2e-test reference, refreshed to `§5 Milestone 14`); §2.27 references M14 in §7.4 e2e context and dependency-merge order. No "M14 Block 3" replacement was therefore needed in either section.

---

## 6. Verification checklist

- [x] `grep -nE 'L≈|line ≈|line ~' docs/BUILD-PLAN.md` shows zero hits in lines 1444–2336 (§2.26 + §2.27 range).
- [x] One residual hit remains at L1150 — inside §2.25 (Amendment AM15). OUT OF SCOPE for AM17. Flagged for a future doc sweep if §2.25 ever requires citation refresh.
- [x] §9.1 ledger table reduced from five rows to four; "Post-M14 cleanup session" row deleted.
- [x] M14 section now contains three Block sub-headings under Acceptance criteria.
- [x] M14 file-by-file scope restructured by block.
- [x] §2.26 Motivation paragraph no longer contains "This amendment formalizes" framing; rewritten to "Milestone 13b formalizes".
- [x] All 10 §2.26 citations refreshed (A–J). Citation D was already stable; remaining nine rewritten.
- [x] §2.27 sweep confirmed clean. No edits applied.
- [x] Final BUILD-PLAN.md line count: 3987 (Δ +40 from 3947 pre-AM17).
