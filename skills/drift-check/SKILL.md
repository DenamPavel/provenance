---
name: drift-check
description: Boundary decoherence check—compare branch and working-tree changes against .provenance/pinned.md (Goal, Non-goals, Focus, Rules) and flag scope creep, uncommitted pinned edits, or competing models.
---

# Drift Check

Agent-run boundary check. Run before opening a PR or at the end of an autonomous coding run.

## Procedure

1. Read `.provenance/pinned.md`. If the `provenance` CLI is available, run `provenance check` and include any errors (schema, overflow, stale pointer blocks) in the report.
2. Determine the full change scope before reviewing:
   - Find the real base branch (e.g., `git symbolic-ref refs/remotes/origin/HEAD` or the repo's default branch) and compute `git merge-base HEAD <base>`.
   - Inspect **all four**: committed branch changes (`git diff <merge-base>...HEAD`), staged changes (`git diff --cached`), unstaged changes (`git diff`), and relevant untracked files (`git status --short`).
   - Explicitly state the exact scope reviewed. **If the diff is missing, unreadable, or incomplete, never report "aligned"**—say what could not be inspected.
3. Check the diff against `.provenance/pinned.md` and the existing codebase:
   - **Uncommitted `pinned.md` edits:** Check `git diff HEAD -- .provenance/pinned.md` and `git status --porcelain -- .provenance/pinned.md`. Flag any uncommitted change to `pinned.md` so out-of-band edits are caught.
   - **Non-goals:** Did any change introduce something explicitly listed as a non-goal?
   - **Goal & Focus:** Did the work wander into unasked-for infrastructure, premature hardening, or unrelated refactors?
   - **Rules:** Does any new code violate a pinned `MUST` / `NEVER` rule? When flagging a violation, quote the rule's `owner:` line if it has one, so the owner sees their own words; if it has none, say the rule is unsourced.
   - **Ask first:** Did the change take any pinned `ASK:` action (e.g. a dependency or lockfile change) without the owner approving it in conversation? Treat that as drift even if the change looks correct.
   - **Competing models (structural decoherence):** Did a locally valid change introduce a second pattern or abstraction for something the repo already does another way? Before recommending consolidation, verify that (a) both patterns serve the same responsibility in comparable contexts, (b) their coexistence creates concrete maintenance cost, and (c) it is not an intentional migration, a distinct domain boundary, or required by a pinned rule.
4. Report concisely:
   - State the reviewed scope.
   - If aligned, say so in 1–2 lines.
   - If drifting, name the specific files/changes and ask 1–2 plain-English questions so the user can decide whether to revert, keep, or update `.provenance/pinned.md`.
