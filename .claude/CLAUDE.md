# Phase 1 Build Context — AI Schedule Analysis Solutions

## 1. Project Identity

- Repo: `polittdj/AI-Schedule-Analysis-Solutions`
- Brand: ScheduleForensics LLC
- Local path convention: `C:\Tool\AI-Schedule-Analysis-Solutions`
- Workstation: HP ZBook Fury 16 G11, Windows 11 Enterprise, no local
  admin rights; portable Python/Java/Ollama runtime tree synchronized
  via OneDrive (CUI working directory held outside OneDrive per
  `cui-compliance-constraints §7`).
- Data sensitivity: CUI by default. All schedule data stays local;
  schedule files and pickled analyses never commit to git
  (`cui-compliance-constraints §§2a, 2c`).

## 2. Phase Identification

- Currently executing: **Phase 1** (tool build).
- Milestones: M1–M14 per `docs/BUILD-PLAN.md §5`.
- Deferred phases: **Phase 2** (multi-version trend analysis, RAG
  upgrade, custom Modelfile iteration) and **Phase 3** (full Earned
  Value Analysis). Explicit scope per BUILD-PLAN §§1.4, 1.5.
- **Operator ruling, 2026-12-22: what this tool is for. Where it and
  the lines above disagree, it wins.** In the operator's words: *"What
  we should be focusing on is being able to load native .mpp files into
  the Analyst AI Chat and have a LLM model analyze the underlying meta
  data and be able to answer questions regarding the data accurately
  and provide insight into trend analysis when I load more than one
  .mpp file into the chat. I want to be able to get the results for the
  same prompts from multiple models and pick one to be the ring leader
  and measure all the responses from all of the other models and then
  compile the results in a way where it is clear what all models agree
  on and what they do not without flooding me with information however
  do want access to the underlying data to verify their findings myself
  in the native .mpp files. Get back on track and stay in scope."*
- **The schedule dashboard is switched off, the same day.** Of the
  dashboard, its DCMA 14-point metrics and its executive summary the
  operator wrote *"i never asked for it for this tool"*, then *"i don't
  want the legacy dashboard"*, and, asked whether its code should be
  deleted, *"Hidden is enough"*. So `/upload`, `/dashboard`, `/series`
  and `/ai-analyze` answer only when `LEGACY_DASHBOARD_ENABLED` is set,
  `/` goes to the chat until then, and nothing was deleted. A
  session's reading of that, not the operator's words: no work on those
  pages, the metric cards, the executive summary, or on closing
  Milestones 13, 13b and 14, unless the operator asks for it again.
  `docs/BUILD-PLAN.md §2.35`; `docs/STATE/HANDOFF.md §8.1ar` has what
  the record shows about where the dashboard came from.

## 3. Branch Naming Convention

- Preferred names — milestone build sessions:
  `claude/milestone-N-{scope}-YYYY-MM-DD`; cleanup / audit / other
  session types: `claude/session-NN-{scope}-YYYY-MM-DD`.
- **Where the harness designates a branch name, the harness wins.**
  The harness forbids pushing to any branch other than the one it
  designates; that is a hard constraint, while the names above are a
  convention. A session on a harness-designated name records the
  deviation in its PR body and proceeds — it does not stop to raise
  the conflict.
- Operator ruling, 2026-09-21. This supersedes the former instruction
  to override the harness, which put every session in an unresolvable
  position between two rules and was logged as an open conflict in
  `docs/STATE/HANDOFF.md §1`.

## 4. One-Session-Per-Milestone Rule

- Each milestone is scoped for a single Claude Code session.
- Milestones flagged in BUILD-PLAN §5 as potentially multi-session
  (M11 manipulation engine, M13 UI) may decompose into `a` / `b`
  sub-sessions at build time if the first session under-runs.
- A milestone that exceeds two sessions is a decomposition candidate
  at plan-review time.

## 5. Canonical Specifications

- Authoritative Phase 1 spec: `docs/BUILD-PLAN.md`. Read in full
  before writing code in any milestone.
- Tagged-source dictionary: `docs/sources/README.md`.
- Domain knowledge base: `.claude/skills/` (see §6).

## 6. Domain Knowledge Base (`.claude/skills/`)

Eight authoritative skill directories; each milestone reads the
skills it references before coding:

- `cui-compliance-constraints`
- `mpp-parsing-com-automation`
- `driving-slack-and-paths`
- `dcma-14-point-assessment`
- `nasa-schedule-management`
- `nasa-program-project-governance`
- `forensic-manipulation-patterns`
- `acumen-reference`

Skills are read-only reference material in Phase 1 — milestones do
not modify them.

## 7. Known Bugs and Environmental Constraints

- COM automation parser (Milestone 3) requires MS Project installed
  on the host. Parser fails fast if the COM interface is absent; no
  CI runner exercises it.
- Java and Node.js PATH must be set manually per session when
  operating from the portable-runtime tree on OneDrive/Desktop.
- A `SessionStart` hook (`.claude/hooks/session-start.sh`, registered
  in `.claude/settings.json`) runs on the managed web container only —
  it is guarded by `$CLAUDE_CODE_REMOTE` and exits silently on the
  local workstation. It installs dependencies around the two `pip`
  traps in `docs/STATE/HANDOFF.md §5`, then prints that file's §0
  falsification block together with the head **measured at start**, so
  a stale document contradicts itself on screen instead of being
  believed. `SessionStart` is one of the few hook events whose stdout
  becomes session context, so the installer's output is deliberately
  sent to stderr.
- HP ZBook corporate IT agents (SentinelOne EDR, SCCM/CcmExec,
  Intune, BigFix, Splunk forwarders, Nessus) consume workstation
  resources and cannot be modified. The tool coexists with them per
  `cui-compliance-constraints §6`; it does not evade them.
- Auto-merge is disabled at the repo level (confirmed by user
  settings check). Every Claude Code PR opens as **DRAFT**.
- **Operator ruling, 2026-12-21: Claude sessions do all merging.** In
  the operator's words: *"I want you to do all merging from now on."*
  This supersedes *never mark ready, never merge* wherever this
  repository says it. The gate, all of it, every time: (1) the unit on
  the branch is whole and nothing further is planned for it; (2) the
  `test` check is green on the exact head, the pytest count read from
  the job log and not from the badge; (3) no question is open that is
  the operator's to decide; (4) **no bot review is still running on that
  head** — marking a pull request ready starts one, so wait for its
  verdict and deal with anything real in it first (added on the
  operator's instruction, 2026-12-21, after #124 merged 2 minutes 7
  seconds before Codex finished with it); (5) squash merge, then one
  comment on the pull request saying a session merged it under this ruling — **the
  API records the operator's account as the merger either way**, so
  that comment is the only trail. Never merge on red, never bypass a
  protection, never approve. **A session merging its own work is not
  review.** The remedy the 2026-09-21 ruling prescribed was applied on
  2026-12-21 in the form that fits this ruling: `main` requires the
  `test` check, for administrators too, so clause (2) is GitHub's rule
  and not a session's promise. An approving review is not required; it
  would leave nobody able to merge.
- **Eighteen impulse-merge incidents are recorded.** The first six:
  Sessions 2, 6, 17/18,
  two on 2026-09-21 — PR #95, marked ready at `19:40:04Z` and merged at
  `19:40:07Z` (three seconds); and PR #96, marked ready at `20:15:41Z`
  and merged at `20:15:46Z` (five seconds) — and **PR #100 on
  2026-09-22, marked ready at `02:21:02Z` and merged at `02:21:09Z`
  (seven seconds).** None had a human review or a bot review; the Codex
  reviewer reported its quota exhausted on all three of #95, #96 and
  #100. **PR #96 was the pull request that recorded incident #4 and
  prescribed the remedy below. PR #100 was the pull request whose own
  body reported incident #5 and the unapplied control — and it was
  merged in seven seconds anyway.**
- **Seventh incident, 2026-09-22: PR #101, marked ready at `04:16:20Z`
  and merged at `04:16:26Z` — six seconds.** Codex again reported its
  quota exhausted, at `04:16:25Z`, one second before the merge. Its
  distinguishing feature is what the speed cost rather than what it
  risked: a further commit was in flight, so the merge took the PR at
  the head it happened to hold, the branch was closed under the session
  still working on it, and that work had to be replayed onto a new base
  and reopened as a separate pull request. Nothing broke — the merged
  head was green and `main` stayed green — but roughly fifteen minutes
  of a session's output was orphaned by six seconds of haste.
- **Eighth incident, 2026-09-22: PR #103, marked ready at `06:34:28Z`
  and merged at `06:34:34Z` — six seconds.** Codex reported its quota
  exhausted at `06:34:33Z`, one second before the merge. It is #7
  repeated in the same session: a second commit was in flight, the
  merge took the PR at the head it held, and the README rewrite the
  operator had asked for minutes earlier was left behind while the
  first unit landed intact. Recovered by rebasing the orphaned commit
  onto the new `main` and opening a fresh pull request.
  `docs/STATE/HANDOFF.md §8.1p`.
- **Ninth incident, 2026-09-22: PR #114, marked ready at `18:08:31Z`
  and merged at `18:08:39Z` — eight seconds.** Codex reported its quota
  exhausted at `18:08:36Z`, three seconds before the merge. Its
  distinguishing feature is that the PR body said, in its first
  paragraph, *"DRAFT. Do not mark ready, do not merge"*, listed the
  eight prior incidents, and stated in bold that **a second unit was
  planned for this branch**. It was marked ready and merged anyway. The
  merged head was green (`2286 passed`, verified from the job log, not
  the badge), so nothing broke — but the session's next unit had to be
  rebased onto a new `main` and opened as a separate pull request, which
  is incidents #7 and #8 for the third time.
- **Tenth incident, 2026-09-22: PR #115, marked ready at `19:24:42Z`
  and merged at `19:24:47Z` — five seconds.** Codex reported its quota
  exhausted at `19:24:46Z`, one second before the merge. It was recorded
  here as the fastest of the ten; **it was not** — #95 is recorded above
  at three seconds, and on the API clock (#14) #115 was four, tying #95
  and #96. Nothing was orphaned this time — the session had no commit
  in flight — so the cost was zero, which is the only thing that
  distinguishes it from #9 and is not a reason to expect the same next
  time.
- **Eleventh incident, 2026-09-22: PR #116, marked ready at `20:23:52Z`
  and merged at `20:23:56Z` — four seconds.** It was recorded here as a
  new record; **it was not** — #95 is recorded at three, and on the API
  clock #116 was four, tying #95, #96 and #115. Nothing orphaned; the
  session had already finished the unit. **That is twice in a row that
  luck, not a control, prevented the loss** — and the three occasions
  it did not hold (#7, #8, #9) cost a rebase each.
- **Twelfth incident, 2026-09-22: PR #117, marked ready at `21:03:45Z`
  and merged at `21:03:49Z` — four seconds**, tying #11. Codex posted
  its quota notice at `21:03:49Z`, the same second as the merge — on
  the recorded clock. On the API's, the notice was created at
  `21:03:47Z` against `merged_at` `21:03:48Z`: one second before.
  Nothing orphaned. **Three consecutive incidents have now cost
  nothing because the session happened to be idle**, which is a
  property of the timing, not of any control.
- **Thirteenth incident, 2026-09-22: PR #118, marked ready at `21:36:53Z`
  and merged at `21:36:57Z` — four seconds**, tying #11 and #12. Codex
  posted its quota notice at `21:36:55Z`; `get_reviews` is empty.
  Nothing orphaned — the head branch still points at the merged head
  `681f30f`. **Those two times are the operator's, not the API's.** The
  ready time is unverified (no session tool reads the PR timeline —
  **wrong, see #14**: the API puts it at `21:36:51Z`, four seconds); the
  API's `merged_at`, and the merge commit itself, say `21:36:55Z`, which
  is two seconds. Every recorded merge time from #114 to #117 runs one
  to two seconds behind `merged_at` in the same way, so **compare
  durations within one source, never across two.** Eight incidents fell
  on 2026-09-22 alone — #100, #101, #103, #114–#118 — at a recorded mean
  of 5.5 seconds.
- **Fourteenth incident, 2026-09-23: PR #119, marked ready at
  `00:22:06Z` and merged at `00:22:09Z` — three seconds, both times the
  API's.** The ready time is the `ready_for_review` event from
  `GET /repos/polittdj/AI-LLM-Interface/issues/119/events`; the merge
  time is `merged_at`, which the merge commit `fab78eb` matches. The
  notification relay put ready at `00:22:07Z`, one second late — a
  third clock. **#13 said no session tool reads the PR timeline. That
  was wrong:** the REST API returns it to `curl` from the managed
  container — whose proxy authenticates the request as the repository
  owner; the repository was private then, and an unauthenticated call got
  404 (corrected 2026-09-24; this line once said "unauthenticated").
  **Measured 2026-12-21T21:12:07Z: the repository is now public**
  (`GET /repos/polittdj/AI-LLM-Interface` reads `"visibility":
  "public"`, `updated_at` `2026-12-21T20:40:30Z`), so the timeline no
  longer needs the proxy. On that one clock all eleven incidents with a PR number
  compare, as #13's rule requires: #95 4, #96 4, #100 8, #101 5, #103
  6, #114 8, #115 4, #116 4, #117 4, #118 4 and #119 **3** seconds — a
  mean of 4.9, and #119 the fastest. **The ready and merge times
  recorded for #4–#13 above are left as written; every one is zero to
  two seconds off the API's.** CI had finished green before the
  merge, as it had on all ten before it, but **by only 22 seconds** —
  the narrowest margin of the eleven, where the others ran from 98
  seconds (#103) to 36 minutes (#101). Both `test` jobs on head
  `b6c2b7b` report `2441 passed` in their logs: job `106992751406`
  completed at `00:21:24Z`, job `106992829898` at `00:21:47Z`. Green is
  not reviewed: `get_reviews` is empty, there are no review threads,
  and no human or bot reviewed it. **At the merge, Codex had posted
  nothing.** Its quota notice was created at `00:23:12Z`, 63 seconds
  after `merged_at` — the only one of the eleven created after the
  merge; the other ten were created between five seconds before it and
  the same second. Nothing orphaned — the PR body said the branch held
  one complete unit with nothing further planned, and
  `claude/sleepy-einstein-tri74b` still points at the merged head.
- **Fifteenth incident, 2026-09-23: PR #120, marked ready at
  `00:55:13Z` and merged at `00:55:18Z` — five seconds, both times the
  API's** (`issues/120/events` `ready_for_review`; `pulls/120`
  `merged_at`, which the merge commit `3550fee` matches). **PR #120 was
  the pull request that recorded incident #14** — as #96 recorded #4
  and became #5, and #100 reported #5 and became #6. Its body opened
  **"DRAFT."**, stated that `CLAUDE.md §7` records fourteen incidents,
  that `main` was measured `"protected": false`, and that **"This
  branch holds one complete unit. Nothing further is planned for it."**
  It was documentation only — the kind of pull request
  `NEXT-SESSION-PROMPT.md §3` says not to open, which is why #15 is
  recorded here inside a work commit instead. On the one clock, all
  twelve incidents with a PR number: #95 4, #96 4, #100 8, #101 5, #103
  6, #114 8, #115 4, #116 4, #117 4, #118 4, #119 3 and #120 **5**
  seconds — 59 over twelve, a mean of 4.9, unchanged at one decimal
  place. CI had finished green before the merge, as on all eleven
  before it: both `test` jobs on head `5a7601f` report `2441 passed`
  in their logs — job `107000122965` completed at `00:53:38Z`, job
  `107000070933` at `00:53:39Z` — **99 seconds** before `merged_at`,
  inside the 98-second-to-36-minute span of the others apart from
  #119's 22. Green is not reviewed: `pulls/120/reviews` and
  `pulls/120/comments` are empty; no human or bot reviewed it. Codex's
  quota notice was created at `00:55:17Z`, **one second before**
  `merged_at`. Nothing orphaned — `claude/gallant-cori-c2xp20` still
  points at the merged head `5a7601f`.
- **Sixteenth incident, 2026-09-23: PR #121, marked ready at
  `12:44:54Z` and merged at `12:45:00Z` — six seconds, both times the
  API's** (`issues/121/events` `ready_for_review`; `pulls/121`
  `merged_at`, which the merge commit `3174b6f` matches). **PR #121 was
  the pull request that recorded incident #15** — the fourth time the
  record of one incident has become the next (#96 recorded #4 and
  became #5, #100 reported #5 and became #6, #120 recorded #14 and
  became #15). Its body opened **"DRAFT."**, said this section recorded
  fifteen incidents and `main` was measured `"protected": false`, and
  stated **"This branch holds one complete unit. Nothing further is
  planned for it."** On the one clock, all thirteen incidents with a PR
  number: #95 4, #96 4, #100 8, #101 5, #103 6, #114 8, #115 4, #116 4,
  #117 4, #118 4, #119 3, #120 5 and #121 **6** seconds — 65 over
  thirteen, a mean of 5.0. CI had finished green before the merge, as on
  all twelve before it: both `test` jobs on head `a930fe3` report
  `2558 passed` in their logs — job `107047895863` completed at
  `04:44:55Z`, job `107048114471` at `04:45:50Z`, the later of the two
  **7 hours 59 minutes** before `merged_at`, the widest margin of the
  thirteen (the
  others ran from #119's 22 seconds to #101's 36 minutes). Green is not
  reviewed: `pulls/121/reviews` is empty; no human or bot reviewed it.
  Codex's quota notice was created at `12:44:58Z`, **two seconds
  before** `merged_at`. Nothing orphaned — `claude/magical-mayer-a0k6hk`
  still points at the merged head `a930fe3`.
- **Seventeenth incident, 2026-09-24: PR #122, marked ready at
  `05:55:04Z` and merged at `05:55:10Z` — six seconds, both times the
  API's** (`issues/122/events` `ready_for_review`; `pulls/122`
  `merged_at`; the squash commit `30ea578` is dated `05:55:09Z`).
  **PR #122 was the pull request that recorded incident #16** — the
  fifth time the record of one incident has become the next. Its body
  opened **"DRAFT."** and said, in bold, *"One more follow-up commit is
  planned … Do not mark ready until it lands."* **It was merged with
  that commit in flight**, as #7, #8 and #9 were: the review-round fix
  was committed at `05:55:30Z`, twenty seconds after the merge, and
  pushed onto the branch of a closed pull request. Recovered by
  rebasing it onto the new `main` and opening a fresh pull request —
  the fourth orphaning. On the one clock, all fourteen incidents with a
  PR number: #95 4, #96 4, #100 8, #101 5, #103 6, #114 8, #115 4, #116
  4, #117 4, #118 4, #119 3, #120 5, #121 6 and #122 **6** seconds —
  71 over fourteen, a mean of 5.1. CI had finished green before the
  merge, as on all thirteen before it: both `test` jobs on head
  `1a1867b` report `2609 passed` in their logs — job `107510845047`
  completed at `05:49:35Z`, job `107510859704` at `05:49:38Z` — **5
  minutes 32 seconds** before `merged_at`. Green is not reviewed:
  `pulls/122/reviews` is empty; no human or bot reviewed it. Codex's
  quota notice was created at `05:55:07Z`, **three seconds before**
  `merged_at`.
- **Eighteenth incident, 2026-09-24: PR #123, marked ready at
  `06:59:11Z` and merged at `06:59:19Z` — eight seconds, both times the
  API's** (`issues/123/events` `ready_for_review`; `pulls/123`
  `merged_at`; the squash commit `961c9f0` is dated `06:59:18Z`).
  **PR #123 was the pull request that recorded incident #17** — the
  sixth time the record of one incident has become the next. Its body
  opened **"DRAFT."** and said, in bold, *"One more follow-up commit is
  planned … Do not mark ready until it lands"* — the sentence #122
  carried. Nothing was orphaned this time, and only because the commit
  it announced was never written: the review it waited on was stopped
  after the merge, so `HANDOFF.md §8.1ah`'s promise of a skeptics'
  record stood unkept until the commit recording this struck it. On
  the one clock, all fifteen incidents with a PR number: #95 4, #96 4,
  #100 8, #101 5, #103 6, #114 8, #115 4, #116 4, #117 4, #118 4, #119
  3, #120 5, #121 6, #122 6 and #123 **8** seconds — 79 over fifteen, a
  mean of 5.3. CI had finished green before the merge, as on all
  fourteen before it: both `test` jobs on head `e4aa600` report
  `2626 passed` in their logs — job `107515328857` completed at
  `06:09:30Z`, job `107515339181` at `06:09:46Z`, the later of the two
  **49 minutes 33 seconds** before `merged_at` — and the job on the
  merge commit, `107528396316`, reports the same count (all three logs
  re-read 2026-12-21). Green is not reviewed: `pulls/123/reviews` is
  empty; no human or bot reviewed it. Codex's quota notice was created
  at `06:59:15Z`, **four seconds before** `merged_at`.
- **Codex reviews again, as of 2026-12-21.** On #124 it opened its
  summary at `21:50:21Z`, finished at `21:52:38Z` on head `a066778` with
  no findings, and left a 👍 at `21:52:41Z`. The merge, at `21:50:31Z`,
  had not waited for it, which is why the gate above has clause (4).
  (#124 was marked ready at `21:50:09Z`, 22 seconds before the merge, all
  from the API. It is not an incident: a session merged it under the
  ruling.) **It ran out again on 2026-12-23**, on #133 and #134, within
  twelve seconds of the ready mark. **Operator ruling, 2026-12-23**, to the
  question whether to merge #134 without Codex and do the same whenever its
  quota is out: *"Merge, same rule later"*. As it was put to them: the tests
  pass on the exact head, one reviewing agent has attacked the change and
  what is real is fixed, and the workstation run is good. A Codex that is
  working is still waited for, and the merge comment says that no bot
  reviewed the head. Read what Codex did on the pull request in hand; the entry
  below is the record of when it could not run, not a prediction.
- **Until then its quota was exhausted every time.** Fifteen for fifteen across #95, #96, #100, #101,
  #103, #114, #115, #116, #117, #118, #119, #120, #121, #122 and #123. A report that #119 had no
  Codex comment at all was true until `00:23:12Z` and false after it.
  **An absence holds only as of the moment it was checked — record the
  moment with it, and re-read before relying on it.**
  This entry used to conclude that no bot would ever review here. #124
  disproved it within the day.
- **A draft is not protection.** Both #7 and #8 orphaned a commit that
  was pushed to a branch whose PR was still in draft. A session cannot
  make a merge wait, so it must not leave a half-finished unit sitting
  on the branch: push each unit whole, or hold the push until it is.
- The former mitigation — *do not open the PR tab in a browser before
  pasting the audit verdict into build-chat* — was procedural and
  failed on all four occasions. **Operator ruling 2026-09-21: it is
  replaced by GitHub branch protection on `main`** — require a pull
  request before merging, require at least one approving review, and
  enable *Do not allow bypassing the above settings* so repository
  admins are bound by it as well. A control the sole admin can bypass
  at will is not a control, and a written rule nobody follows corrodes
  the ones that matter.
- **Status of that control, measured 2026-09-21T20:20Z: NOT ENABLED.**
  `list_branches` reports `main` as `"protected": false`. Incident #5
  did not bypass the protection; there is no protection to bypass. Until
  the ruleset exists, the paragraph above describes an intention rather
  than a control, and a session reading it should not assume `main` is
  guarded.
- **Still not enabled as of 2026-09-22T04:16Z, when incident #7
  occurred.** Three incidents have now happened *after* the ruling that
  was supposed to prevent them. The ruling is good intentions and zero
  enforcement — it is dated 2026-09-21, and this line once called it
  "eleven months" old, in a repository whose first commit is
  2026-04-09; the gap between "recorded remedy"
  and "applied control" is the whole finding. A session must not cite
  this section as evidence that merges are gated.
- **Measured again 2026-09-22T21:41Z, after incident #13: `main` is
  `"protected": false`.** Nine incidents, #5 through #13, now post-date
  the ruling.
- **Measured again 2026-09-23T00:34Z, after incident #14:
  `main @ fab78eb` (160 commits) is `"protected": false`.** Ten
  incidents, #5 through #14, now post-date the ruling.
- **Measured again 2026-09-23T03:24:05Z, after incident #15:
  `main @ 3550fee` (161 commits) is `"protected": false`**
  (`GET /repos/polittdj/AI-LLM-Interface/branches/main`). Eleven
  incidents, #5 through #15, now post-date the ruling.
- **Measured again 2026-09-24T05:05:48Z, after incident #16:
  `main @ 3174b6f` (162 commits) is `"protected": false`** (same
  endpoint). Twelve incidents, #5 through #16, now post-date the ruling.
- **Measured again 2026-09-24T05:57:55Z, after incident #17:
  `main @ 30ea578` (163 commits) is `"protected": false`** (same
  endpoint). Thirteen incidents, #5 through #17, now post-date the
  ruling, and the fourth of them to orphan a commit did so against a
  pull-request body that said, in its first line, not to.
- **Measured again 2026-12-21T21:11:44Z, after incident #18:
  `main @ 961c9f0` (164 commits) is `"protected": false`** (same
  endpoint). Fourteen incidents, #5 through #18, now post-date the
  ruling. Nothing was pushed to `main` in the 88 days between.
- **Measured 2026-12-21T22:05:31Z: `main @ 6a12a85` (165 commits) is
  `"protected": true`**, for the first time. The API reports the `test`
  check required, administrators bound by it, force pushes refused, and
  no review required. Red can no longer be merged; unreviewed still can.
  GitHub's settings page says the operator's Free plan enforces such a
  rule on public repositories only (operator-reported, not checked here),
  so making this repository private would switch it off.
- Stream-idle timeouts have been observed on long Write tool calls.
  Documents exceeding ~3,000 words are written via the chunked
  bash-heredoc append pattern (the same pattern used to author
  `docs/BUILD-PLAN.md`).
- Session resumption risk: the Claude Code harness occasionally
  resumes a stale session. If audit reports surface with the wrong
  branch or skill name, kill the session and restart.

## 8. Communication Style

- **Build-chat scope** (between Papicito and Claude): technical,
  terse, one action per message, with a plain-language explanation
  preceding each command and both success and failure signatures
  shown when running commands.
- **Tool-to-user voice** (web UI copy, DOCX / PDF / XLSX export
  narrative, error messages surfaced to the analyst): neutral,
  professional, specification-grade. Codified in Milestone 13 (UI)
  and the export modules.
