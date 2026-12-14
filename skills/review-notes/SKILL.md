---
name: review-notes
description: Review ephemeral agent notes in .provenance/notes.md against the codebase, promote worthy ones to .provenance/pinned.md with user approval, and clear obsolete notes.
---

# Review Notes

Use this skill when the user wants to review `.provenance/notes.md` before clearing it (or when the session brief flags notes ready for review).

## Procedure

1. Read `.provenance/pinned.md` and `.provenance/notes.md`.
2. Deduplicate overlapping notes, then inspect each unique note against the codebase:
   - **Drop (redundant / gone):** The referenced file or pattern no longer exists, or the note merely restates obvious code behavior with no provisional assumption.
   - **Provisional (keep or promote):** A provisional design/working choice. **Do not drop a provisional choice just because code or tests currently implement it**—implemented code only shows the choice exists, not that its provisional status is settled. Present the open assumption so the owner can either promote it, keep it, or replace it.
   - **Promote candidate:** A recurring constraint or settled decision that genuinely deserves to be a binding rule in `.provenance/pinned.md` (aim for 0–3 candidates). A note that only asks for more tests, checks, or logging is not a promote candidate on an agent's say-so: list it under Drop with the reason "process demand, no failure cited" unless it fits Boundary (a note that fits Boundary is a Boundary). Promote it only if the owner states the rule in their own words, quoted on the `owner:` line; the `approved in /review-notes` fallback does not apply.
   - **Boundary (promote to Ask first):** A note that says the agent should ask before doing something (dependency or lockfile changes, heavy builds, destructive data operations). Boundaries are owner intent, not expiring advice; propose them as `- ASK: ...` lines under `## Ask first`.
3. Present a single **numbered** batch to the user grouped by **Promote candidates**, **Keep (provisional)**, and **Drop**, with 1-line reasons. For every promote candidate, show the **exact verbatim bullet** that would be added to `.provenance/pinned.md`, followed by an indented `owner:` line citing where the rule came from (`  - owner: "<owner's exact words>" (YYYY-MM-DD, <where said>)`). Use the owner's words from the note's source or from their reply; never paraphrase into quotes. If there is no owner wording, write `  - owner: approved in /review-notes (YYYY-MM-DD)`.
4. **Unattended policy:** If running unattended with no human available to reply, report the proposals and change nothing.
5. Wait for the user's plain-English reply (e.g., *"promote #2, keep #3, drop #1 and #4"*). Leave any unmentioned notes untouched.
6. Apply approved changes in order:
   - First, apply all approved promotions to `.provenance/pinned.md` in one **Edit/Write** tool call (never via shell/Bash; the `PreToolUse` hook will prompt the owner).
   - Only after the `pinned.md` edit succeeds, update `.provenance/notes.md`: remove promoted and dropped entries, and append `reviewed: YYYY-MM-DD` (today's date) to any explicitly kept entries so they do not immediately re-trigger review.
