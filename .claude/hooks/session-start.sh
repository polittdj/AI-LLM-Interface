#!/bin/bash
# SessionStart hook — Claude Code on the web.
#
# Two jobs, in this order:
#
#   1. Install the Python dependencies, working around the two
#      container traps documented in docs/STATE/HANDOFF.md §5. Without
#      them a session either installs nothing at all (Trap 1) or
#      installs everything and then watches four PDF tests fail for
#      reasons that have nothing to do with this repository (Trap 2).
#      Both have cost real sessions real time, and Trap 2 once read as
#      damage done by the session that merely observed it.
#
#   2. Print docs/STATE/HANDOFF.md §0 — the falsification block —
#      alongside the head measured right now, so a session begins by
#      measuring the repository rather than believing its kickoff. A
#      kickoff describing an entirely different project reached a
#      session here once already.
#
# stdout is not incidental here: SessionStart is one of the few hook
# events whose plain-text stdout is added to the session context.
# Everything noisy therefore goes to stderr, which lands in the debug
# log instead of the context window.

set -uo pipefail   # deliberately not -e: a failed install should warn,
                   # not abort a session before it has begun.

# These traps belong to the managed web container. The local Windows
# workstation runs a portable runtime tree and must not have pip
# pointed at it from here.
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0

# ── 1. dependencies ──────────────────────────────────────────────────
install_ok=1
{
  # Trap 1: Debian's blinker carries no RECORD file, so pip refuses to
  # uninstall it and exits 1 having installed nothing.
  python3 -m pip install --ignore-installed blinker \
      -r requirements.txt -r requirements-dev.txt || install_ok=0

  # Trap 2: the fix for Trap 1 leaves cryptography resolving to the
  # Debian system copy, whose Rust extension cannot import
  # _cffi_backend. Four PDF tests then fail inside pypdf with a
  # pyo3 PanicException that looks nothing like its cause.
  python3 -m pip install --ignore-installed cffi cryptography || install_ok=0
} >&2

if [ "$install_ok" -ne 1 ]; then
  echo "WARNING: dependency install did not complete cleanly. Run the two"
  echo "commands in docs/STATE/HANDOFF.md §5 by hand before trusting any"
  echo "test result, and do not read a failure as a repository defect"
  echo "until you have."
  echo
fi

# ── 2. repository state ──────────────────────────────────────────────
# Measured now, rather than quoted from a document that may be stale.
echo "=== Measured at session start ==="
if [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = "true" ]; then
  echo "origin/main: SHALLOW CLONE — run 'git fetch --unshallow origin' first."
  echo "             Commit counts and history queries are unreliable"
  echo "             until you do, and can report a commit absent when"
  echo "             it is merely unfetched."
else
  echo "origin/main: $(git rev-parse origin/main 2>/dev/null || echo unknown)"
  echo "commits:     $(git rev-list --count origin/main 2>/dev/null || echo unknown)"
fi
echo

# §0 by range match rather than a fixed line count. A fixed count
# silently drops the falsification commands off the end the moment
# anything is inserted above them — and a hook that injects an
# authoritative-sounding document with its "check this first" section
# missing is worse than no hook at all.
if [ -f docs/STATE/HANDOFF.md ]; then
  sed -n '/^## 0\. VERIFY FIRST/,/^---$/p' docs/STATE/HANDOFF.md
else
  echo "docs/STATE/HANDOFF.md is absent — this tree predates the state carrier."
fi
