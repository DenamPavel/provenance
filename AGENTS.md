# Provenance

Minimal Claude Code / Codex guidance tool (`provenance`) that prevents agent decoherence and calcification.

- **Design:** `docs/design-plans/2026-12-04-provenance-v2.md`
- **Codex note:** Codex does not run Claude Code hooks automatically; read `.provenance/pinned.md` (or run `provenance brief`) at session start, and treat `.provenance/pinned.md` edits as requiring explicit owner approval in conversation.

<!-- provenance:start -->
## Guidance Hierarchy (Provenance)
- `.provenance/pinned.md` holds the **Goal, Non-goals, Focus, Binding Rules, and Ask-first boundaries**. Read it before implementing if it was not injected at session start. Follow pinned rules for new code and flag legacy mismatches; stop and ask only if a pinned rule conflicts with the current task or forces a workaround. Get the owner's approval in conversation before any `ASK:` action. Flag tasks that conflict with Non-goals or fall outside Focus before implementing.
- `.provenance/notes.md` holds **ephemeral agent advice**. Advice yields to repo evidence: if the codebase contradicts a note, follow the codebase and mention the stale note.
- **Write-side rule:** Record provisional choices as top-level dated entries (`- [YYYY-MM-DD] path: note`) in `.provenance/notes.md`, not in `CLAUDE.md` or `AGENTS.md`; they stay until `/review-notes`.
- **Pinned edits:** Edit `.provenance/pinned.md` only with Edit/Write tools (never via shell/Bash).
- **Boundary check:** Before opening a PR or ending an autonomous run, run `/drift-check`.
- **Proactive cleanup:** When the session brief flags notes ready for review or `pinned.md` overflowing its cap, ask the owner once at a natural stopping point whether to run `/review-notes` or prune `pinned.md`.
<!-- provenance:end -->
