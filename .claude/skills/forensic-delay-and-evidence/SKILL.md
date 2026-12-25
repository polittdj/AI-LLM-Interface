---
name: forensic-delay-and-evidence
description: Delay analysis method selection, concurrency, GAO schedule reliability practices, earned schedule and finish forecasting, and evidence rules for wording forensic findings. Keywords delay analysis, as-planned vs as-built, windows analysis, time impact analysis, TIA, collapsed as-built, but-for, concurrent delay, pacing, excusable, compensable, GAO best practices, earned schedule, SPIt, TFCI, CEI, HMI, EAC, TCPI, merge bias, finding strength.
license: Proprietary — polittdj / AI-Schedule-Analysis-Solutions
---

# Forensic Delay and Evidence

## 1. Purpose, sources and limits

This file fills gaps left by the other skills: delay analysis methods, concurrency, GAO reliability practices, time-based forecasting, and how to word a finding. It does not restate DCMA check mechanics, NASA margin policy, driving slack math or manipulation patterns. Those stay in their own skills.

All text is original. No PMI or AACE text was used or paraphrased. Source tags mark where a statement comes from:

- [GAO] GAO-16-89G, Schedule Assessment Guide, December 2015, web edition.
- [PAM] DCMA-EA PAM 200.1, October 2012.
- [SMH] NASA Schedule Management Handbook, Revision 2, March 15, 2024. Section numbers and values here were checked against it.
- [EVMH] NASA EVM Implementation Handbook, glossary.
- [GP] General professional practice, written without a source check. Treat as guidance. Never cite it as a standard.

Nothing here is legal advice. Entitlement, notice and compensability depend on the contract and the governing law.

## 2. Rules for the model using this file

1. Every number in this file is a reference number. It is a formula input, a published threshold or an invented example. Never report one as a result for the schedule under review.
2. Schedule results come only from the engine or from the document being quoted. If a needed value is missing, say it is missing.
3. When sources disagree, use the order in section 3 and name the conflict.
4. Never state intent. A file comparison shows what changed. It does not show why, or who decided it.
5. Quote a [GP] statement as practice, not as a requirement.

## 3. Precedence when standards conflict

Use this order unless the contract sets another [GP]:

1. The contract, its data requirements and any approved deviation.
2. The approved Schedule Management Plan or equivalent project plan.
3. Agency policy and handbooks that the contract or plan invokes.
4. GAO and DCMA assessment guidance.
5. General professional practice.

Two cautions apply. A handbook is normally guidance unless something above it makes it binding. Also, a threshold set by the project overrides a default threshold in a tool, so a report must say which one was used.

GAO notes that the DCMA 14-point thresholds are a starting point for analysis and not compliance triggers [GAO]. A failed check is therefore a question to investigate. It is never a finding of fault by itself.

## 4. GAO reliability practices as forensic questions

GAO names ten practices, in no required order [GAO]. The forensic question beside each one is this file's own [GP].

| Practice [GAO] | Forensic question [GP] | Evidence to pull |
|---|---|---|
| Capturing all activities | Is work missing that the contract or WBS requires? | WBS map, scope documents, deleted UIDs |
| Sequencing all activities | Does logic drive the dates, or do constraints? | Open ends, constraints, lags |
| Assigning resources | Could the planned crew do this work at this time? | Assignments, over-allocation, staffing records |
| Establishing durations | What supports each duration? | Basis of estimate, historical rates |
| Horizontal and vertical traceability | Do handoffs and summary levels agree? | Interface milestones, summary reports |
| Confirming the critical path is valid | Is the longest path continuous and believable? | Driving path trace, slip test |
| Ensuring reasonable total float | Is high float real or a missing successor? | Float outliers and their logic |
| Conducting a schedule risk analysis | How likely is the date, and which risks drive it? | Risk inputs, simulation output |
| Updating with actual progress and logic | Do actuals match field records? | Daily reports, inspections, invoices |
| Maintaining a baseline | Were baseline changes approved and explained? | Change log, approval records |

### 4.1 How one weakness spreads

Weaknesses compound [GP]. Missing work makes logic incomplete. Incomplete logic makes float wrong. Wrong float makes the critical path wrong. A wrong critical path makes every delay calculation built on it unreliable. Test in that order, and stop to repair or disclose before running a delay analysis.

## 5. Choosing a delay analysis method

Method names vary between firms and publications. State what was done, not just the label [GP]. For a formal classification, consult a licensed copy of AACE Recommended Practice 29R-03.

### 5.1 Selection table

| Method | Core comparison | Needs | Main weakness |
|---|---|---|---|
| As-planned vs as-built | Baseline dates against actual dates | A usable baseline and reliable actuals | Weak on shifting critical paths |
| Windows (contemporaneous period) | Update to update, one period at a time | Regular updates close to when events happened | Inherits every error in the updates |
| Impacted as-planned | Baseline with delay events inserted | A sound baseline and defined events | Ignores what actually happened |
| Time impact analysis | Nearest update with an event fragment inserted | A current update and an event fragment | Sensitive to how the fragment is built |
| Collapsed as-built (but-for) | As-built model with delays removed | A logic-linked as-built model | After-the-fact logic is a judgment call |

### 5.2 Decision rules

- Regular, credible updates exist: start with windows analysis.
- The event is still in the future: use time impact analysis from the latest accepted update.
- Only a baseline and actual dates exist: use as-planned vs as-built, and limit the claim to what it can show.
- No credible baseline exists: do not manufacture one silently. Disclose any reconstruction and test how much the answer depends on it.
- The contract names a method: use it, and run a second method as a check when the data allows.

### 5.3 As-planned vs as-built

Steps [GP]: confirm which baseline is approved, validate actual dates against field records, compare the planned and actual controlling paths, then assign each variance to a cause with evidence.

Failure modes: treating every late activity as project delay, assuming the planned critical path stayed critical, and accepting actual dates that nobody verified.

### 5.4 Windows analysis

Steps [GP]:

1. Set window boundaries at data dates, or at events that changed the critical path.
2. Record the forecast finish at the start and end of each window.
3. Identify the path that controlled the finish during the window.
4. Separate the change into progress, logic edits, duration edits, calendar edits and constraint edits.
5. Tie each part to records from that period.
6. Add the windows and confirm that the sum equals the total movement.

Invented example: the forecast finish moves by +12, -3 and +9 working days across three windows. The net movement is +18. If the first and last files show a different total, a window is missing or a calendar changed.

Failure modes: windows so long that they hide a path shift, silent repair of updates, and crediting mitigation that was only a logic edit.

### 5.5 Time impact analysis

Steps [GP]: select the last update before the event, correct only documented errors, build the smallest fragment (fragnet) that represents the event, insert it, recalculate, and compare the finish before and after.

Record the fragment's activities, durations, logic ties and the reason for each tie. If the finish does not move, report that result. The event consumed float and did not delay completion in that model.

Failure modes: a fragment tied directly to the finish milestone, a duration taken from the claim rather than from records, and a stale update.

### 5.6 Impacted as-planned

This method answers a narrow question: what the original plan predicted if these events were added [GP]. It cannot prove actual delay, because actual progress is not in the model. Use it early in a project, or as a disclosed supporting view.

### 5.7 Collapsed as-built

Build a logic-linked model that reproduces actual dates, remove the delay events, and measure how far the finish moves earlier [GP]. The model must reproduce the as-built finish before anything is removed. If it does not, stop.

Failure modes: logic invented to get an answer, removal of one party's delays only, and ignoring that the team might have worked differently without the delay.

## 6. Classifying delay

### 6.1 Core terms

These are common commercial usages, and the contract controls [GP].

- **Critical delay** moves the completion date, or a contract milestone that matters.
- **Noncritical delay** consumes float and leaves completion where it was.
- **Excusable delay** may support more time.
- **Compensable delay** may support money as well as time.
- **Nonexcusable delay** is the performing party's own responsibility.

The scheduler establishes the size, timing and path of a delay. Whether it is excusable or compensable is a contract and legal conclusion. Keep those two statements separate in a report.

### 6.2 Concurrent delay

Concurrency is a claim that two or more independent delays affected completion in the same period [GP]. Test it in this order:

1. Did both delays occur, with records for each?
2. Are they independent, or did one cause the other?
3. Would each alone have delayed completion?
4. Do they overlap in time, under the contract's definition of overlap?
5. Is the second delay really pacing?

Some analysts require true overlap in time. Others accept separate delays that affect the same period. State the definition used, then test whether the answer changes under the other one.

### 6.3 Pacing

Pacing means slowing work on purpose because another delay has already created float [GP]. Evidence that supports pacing: a parent delay that came first, float available at that time, a written decision from that time, and the ability to resume at the normal rate. Without those records, describe the slowdown and do not label it pacing.

### 6.4 Float ownership

Who owns the float depends on the contract. Many contracts say who may use it, and some say nothing [GP]. Never assume an owner. Report who consumed float, when, and how much. Leave the question of entitlement to the contract reader.

## 7. Float, margin and what a loss means

Float is a result of network logic. Margin is a deliberate allowance based on risk and uncertainty [SMH 5.5.11]. This difference matters when reading a change:

- Float fell and margin did not: work slipped or logic changed.
- Margin fell and the finish held: margin absorbed the change. Look for the approval.
- Margin fell with no slip or risk event: ask why it was released.
- Both rose with no new scope decision: check for deleted logic, cut durations or a looser calendar.

The handbook expects margin to be visible in the schedule and under the project manager's control [SMH 5.5.11.1]. An unlabeled task that behaves like margin should be raised as a question.

## 8. Forecasting the finish

No single index proves a date. Use at least two independent views and explain any gap between them [GP].

### 8.1 Critical path length index

CPLI = (critical path length + total float) / critical path length [PAM 3.1.2.3]. DCMA guidance points to investigation below 0.95 [PAM 4.13].

Invented example: 120 working days remain with total float of -12. CPLI = (120 - 12) / 120 = 0.90. The remaining path must be finished in 90 percent of its planned length to hold the date.

Caution: a constraint can create or hide the float value, so check constraints first.

### 8.2 Earned schedule

Earned schedule (ES) is the time at which the plan expected to have earned what has actually been earned. Actual time (AT) is the time elapsed.

- Time-based schedule variance: SVt = ES - AT [SMH 7.3.3.1.1]
- Time-based performance index: SPIt = ES / AT [SMH 7.3.3.1.4]
- Simple duration forecast: planned duration / SPIt [GP]

Invented example: cumulative planned value is 500 at month 5 and 620 at month 6. Earned value at month 7 is 560. ES = 5 + (560 - 500) / (620 - 500) = 5.5 months. SVt = -1.5 months. SPIt = 5.5 / 7 = 0.79. A 12-month plan then forecasts about 15.3 months.

Why it matters: cost-based SPI returns to 1.0 when all work is complete, even on a late project [GP]. SPIt does not have that flaw. Neither one knows the critical path, so noncritical progress can hide a critical slip.

### 8.3 Total float consumption index

TFCI = (actual duration + critical path total float) / actual duration. Predicted float = planned duration x (TFCI - 1) [SMH 7.3.3.1.7]. The handbook limits it to projects that are already behind, and warns against using it early, when a small elapsed duration distorts the ratio.

Invented example: 200 days elapsed, critical path float of -20, planned duration of 500. TFCI = 180 / 200 = 0.90. Predicted float at completion = 500 x (0.90 - 1) = -50 days.

### 8.4 Execution trend indexes

- **BEI** compares tasks completed with tasks that should have been completed under the baseline. DCMA guidance points to investigation below 0.95 [PAM 3.1.2.4, 4.14].
- **CEI** compares tasks finished in a window with tasks forecast to finish in it, so it tests the forecast and not the baseline. A trend at or below 0.55 is an early sign of a bow wave [SMH 7.3.3.1.3].
- **HMI** asks how many tasks with a baseline finish in the month were done on time or early. A trend at or below 0.40 is an early sign of a baseline that cannot be held [SMH 7.3.3.1.3].

All three count tasks and ignore their importance or size. A narrow window can also exaggerate a slip of a few days [SMH 7.3.3.1.3].

Read them together [GP]. A healthy BEI with a weak CEI suggests that old work was completed while near-term commitments are being missed. A sudden improvement right after a replan is a reason to check what left the denominator. The handbook shows a project whose SPI stayed healthy while BEI fell, because finished work had been added to the baseline afterward [SMH 7.3.3.1.4].

### 8.5 Cost forecasts that bear on schedule

Standard earned value relationships [EVMH]:

- CPI = earned value / actual cost
- EAC = actual cost to date + estimate to complete
- TCPI to budget = (BAC - earned value) / (BAC - actual cost)

State the efficiency assumption behind every EAC [GP]. If the EAC implies years of staffing beyond the forecast finish, one of the two forecasts is wrong.

## 9. Schedule risk results in a forensic setting

Where parallel paths meet, the merge point tends to finish later than any single path suggests. This is merge bias [GP]. A date with a single-path look can therefore carry low confidence even when each path seems comfortable.

Before relying on a risk analysis, check [GP]:

- The model is free of hard constraints that block movement.
- Duration ranges have a recorded basis and are not one blanket percentage.
- Correlation was addressed. Leaving it out usually makes the result look too certain.
- Risks are not counted twice, once in durations and again as events.
- Margin was removed or handled in a disclosed way.

Report a confidence level with the data date and model version. A percentile describes the model and its inputs. It is not a promise about the project.

## 10. Evidence and data integrity

### 10.1 Evidence ranking

Prefer records made at the time by people with direct knowledge [GP]. A useful order:

1. Native schedule files with a preserved hash, plus signed field records.
2. Submitted updates and their transmittals or narratives.
3. Correspondence and meeting minutes from the period.
4. Exports and screenshots, which can omit logic, calendars or constraints.
5. Later recollection.

### 10.2 Intake checks

Record the file name, hash, data date, author metadata, project calendar and count of activities. Confirm that UniqueIDs persist between versions. Match a sample of names and WBS positions, because a rebuilt file can reuse the same identifier for different work.

### 10.3 Corrections

Never correct a source file in place. Keep the original, make a working copy, and log every change with the reason and the effect on the finish. If a correction changes the conclusion, present both results.

## 11. Wording a finding

### 11.1 Finding strength ladder

| Level | Use when | Wording pattern |
|---|---|---|
| Observation | A difference exists between files | "Version B removes the link from UID x to UID y." |
| Effect | The recalculated impact is known | "Restoring it moves the forecast finish by n working days." |
| Unexplained change | No approval or reason was found in the records reviewed | "No supporting record was found in the material provided." |
| Supported conclusion | Independent records agree on the cause | "The records support the conclusion that..." |

Do not skip levels. Words such as fraud, manipulation, concealment or bad faith need evidence from outside the schedule file, and a decision by the responsible reviewer.

### 11.2 Required parts of a finding

Each finding needs the two file versions, the data dates, the UniqueIDs, the before and after values, the measured effect, the method, the records checked, and the best alternative explanation.

### 11.3 Alternative explanations to test

- Approved scope change or replan.
- Better information as near-term work was detailed.
- Correction of an earlier error.
- Calendar or software setting change.
- Import, export or conversion defect.
- Work moved to another file or subproject.

If one of these fits the evidence as well as the adverse reading, say so in the finding.

### 11.4 Questions to ask before release

1. Can another analyst repeat the result from the listed files?
2. Does the finding survive if the most favorable assumption is reversed?
3. Were changes that helped and changes that hurt treated the same way?
4. Is every number traceable to a file, a UniqueID or a formula?
5. Are fact, calculation, opinion and legal conclusion kept apart?

## 12. Failure points and controls

| Failure | Control |
|---|---|
| Model repeats an example as a project result | Section 2, rule 1, and an engine-side figure check |
| Threshold treated as proof of fault | Section 3 |
| One method chosen because it favors a side | Section 5.2 and a second-method check |
| Outdated handbook value cited | Source tags, and a check when a new revision is issued |
| Intent claimed from file changes | Sections 2 and 11.1 |
| General practice cited as a standard | [GP] tag |

## 13. Cross-skill pointers

- Check formulas and populations: `dcma-14-point-assessment`
- Margin, status date discipline and replanning: `nasa-schedule-management`
- Path tracing and slack to a target: `driving-slack-and-paths`
- Change signatures between versions: `forensic-manipulation-patterns`
- Decision authority and baseline approval: `nasa-program-project-governance`

## 14. References

- GAO-16-89G, Schedule Assessment Guide: https://gaoinnovations.gov/schedule-guide
- DCMA-EA PAM 200.1: https://www.dcma.mil/Portals/31/Documents/Policy/DCMA-PAM-200-1.pdf
- NASA Schedule Management Handbook, Revision 2: `docs/sources/schedule-management-handbook-20240315-update.pdf`
- NASA EVM Implementation Handbook: `docs/sources/nasaevmimplementationhandbook.pdf`
