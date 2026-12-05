# Provenance v2 Design

> **Status:** Implemented (`provenance-v2`), pending full step-1 behavioral validation.

## Goal

Prevent two failure modes in long-running, agent-assisted repositories—**decoherence** (agents drifting from the goal and adding unasked-for complexity) and **calcification** (provisional agent notes becoming permanent, unquestioned rules)—while keeping the workflow **autonomous and low-friction**:

- The human never hand-edits guidance files or runs CLI rituals; everything happens in conversation with an agent.
- Agents work autonomously by default; human attention is only requested at natural boundaries (reviewing notes before they clear, or resolving a real product/scope fork).
- No hostile-repo threat model: this is a local developer tool, not a public CI sandbox for untrusted inputs.

---

## Architecture: 2 Files, 1 Hook, 2 Skills

### 1. `.provenance/pinned.md` (Human-directed North Star + Binding Rules)
Short by design (target: <40 lines). Contains only:
- **Goal:** 1–3 sentences on what the project is trying to achieve.
- **Non-goals:** Explicit things we are *not* building (the strongest defense against scope creep).
- **Focus:** 1–3 current priorities.
- **Rules:** Short, binding `MUST` / `NEVER` constraints.

**Guardrail:** A `PreToolUse` hook intercepts `Edit` and `Write` calls targeting `.provenance/pinned.md` and triggers Claude Code's normal permission prompt so the human approves changes in-band. Agents are instructed to edit `pinned.md` only via Edit/Write; `brief` and `/drift-check` run a `git status` / `git diff` backstop to surface any out-of-band shell edits.

### 2. `.provenance/notes.md` (Agent-writable Ephemeral Guidance)
Agents write working choices, temporary conventions, and observations here freely during normal work. Each entry has:
- Date added
- Optional file/path reference
- 1–2 line note + brief rationale

Agents treat `notes.md` as **advice, not law**—if the codebase contradicts a note, follow the codebase and mention it.

Nothing in `notes.md` is silently deleted. Instead, notes accumulate until a review threshold is reached (e.g., any note older than 14 days, or more than 10 notes total).

### 3. The Hook (Thin Script)
Two lightweight hook points:
- **`SessionStart`:** Reads `pinned.md` and `notes.md` and injects a compact brief (≤25 lines):
  - Goal, Focus, Non-goals, and Pinned rules inline (with a `+N more` overflow pointer if `pinned.md` exceeds the cap)
  - Policy reminder: *Follow pinned rules for new code and flag legacy mismatches; stop and ask only if a pinned rule conflicts with the current task or forces a workaround. Notes yield to repo evidence.*
  - Warning if `.provenance/pinned.md` has uncommitted git changes
  - If `notes.md` crossed the age/count threshold, one line: `Notes: ... — ready for review (run /review-notes).`
- **`PreToolUse` (Edit/Write):** Triggers Claude Code's normal permission prompt on edits to `.provenance/pinned.md` (inert in repos without `.provenance/pinned.md`).

### 4. Skill: `review-notes` (Review Before Clearing)
Triggered when the user says "let's review the notes" (or at a milestone):
1. Agent inspects `notes.md` against the current codebase.
2. Marks notes that are clearly obsolete (referenced file/pattern gone, or already enforced by code/tests) as **Drop**.
3. Groups/deduplicates the rest and highlights the 0–3 candidates that might actually deserve to be **Pinned**.
4. Presents a single concise batch to the human.
5. Human replies in plain English (e.g., *"promote #2, keep #4 for now, drop the rest"*).
6. Agent updates `pinned.md` and clears/prunes `notes.md`.

### 5. Skill: `drift-check` (Boundary Decoherence Check)
Runs at a PR/merge boundary or at the end of a long autonomous run—not on every file edit:
- Compares the diff against `pinned.md` (Goal, Non-goals, Focus, Rules).
- Flags only genuine scope creep, non-goal violations, or unasked-for infrastructure.
- Surfaces any real product/design forks as 1–2 plain-English questions for the human.

---

## What Is Cut From v1 (and Why)

| Cut from v1 | Why |
|---|---|
| Hostile-input DoS hardening (`globmatch.py`, CPU budgets, CJK range caps, `O_NOFOLLOW`) | Wrong threat model; consumed ~35% of `src/` and ~2,000 lines of tests before any feature worked. |
| `confirm <id>` exact-render ceremony + local prompt logs + `decisions.md` | Too much human friction; causes people to abandon the tool or route around it. |
| `areas.md` + per-edit branch-area warnings | Noisy mid-task; boundary drift checks catch real sprawl with less friction. |
| `queue.md` + CI merge gates + multi-adapter triage | Heavy governance bureaucracy; defer unless the simple loop proves insufficient. |
| 6-level × 6-firmness taxonomy + HTML overview | Replaced by 2 tiers (Pinned vs. Notes) and a ≤25-line brief. |

---

## Rollout Plan (3 Steps)

1. **Validate the premise first (no CLI required):**
   Create a small static fixture repo with `pinned.md` + `notes.md` + a stale note + a binding rule + an out-of-scope task. Run `claude -p` / Codex across 3 arms (v2 brief, flat `CLAUDE.md`, no rules) to verify the two-tier split actually changes agent behavior.
2. **Build the minimal plugin:**
   Implement `init` (creates `.provenance/pinned.md` and `.provenance/notes.md`), the `SessionStart` + `PreToolUse` hook, and the `review-notes` and `drift-check` skills. Target: ~200–300 lines of code total.
3. **Dogfood on a real project:**
   Use it on an active repo (and on Provenance itself) for a week before considering any additions like CI gates or review-finding triage.
