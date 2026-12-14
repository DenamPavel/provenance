# Pinned

## Goal
Keep a repository's agent guidance coherent and uncalcified with minimal human friction, using two files (`pinned.md` and `notes.md`), one thin hook, and two conversational skills (`review-notes` and `drift-check`).

## Non-goals
- No hostile-input DoS threat model (no custom glob automata, CPU budgets, or `O_NOFOLLOW` hardening).
- No manual CLI rituals or hash-bound `confirm <id>` ceremonies for the human.
- No multi-file ledger bureaucracy (`areas.md`, `decisions.md`, `queue.md`, HTML overviews) unless dogfooding proves a real gap.

## Focus
- Dogfood Provenance v2 on real repositories and verify the `review-notes` and `drift-check` skills in daily use.

## Rules
- MUST: Keep the entire Python CLI standard-library-only and concise.
- NEVER: Silently delete entries from `.provenance/notes.md` without a human review session.
- MUST: Keep hooks inert (exit 0 with no output) in repositories without `.provenance/pinned.md`.
- NEVER: Add a test or check whose only justification is that the repo already has similar ones.
  - owner: "basically I'm trying to get ahead of potential issues" (2026-12-11, conversation adopting panel-trimmed additions)
