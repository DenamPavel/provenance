# Provenance

A small Claude Code plugin (with `AGENTS.md` support for Codex) and Python CLI for keeping agent guidance accurate on long-running repositories.

It targets two failure modes:

- **Decoherence:** sessions drift from the project's goal or pile up locally valid, mutually incompatible patterns.
- **Calcification:** provisional agent notes harden into permanent rules that override the codebase.

Everything happens in conversation with your agent—no hand-editing config files or manual confirmation rituals.

## How it works

Provenance is two markdown files, one hook script, and two skills.

### Two-tier guidance

- **`.provenance/pinned.md`** holds the project's **Goal**, **Non-goals**, **Focus**, binding **Rules** (`MUST:` / `NEVER:`), and **Ask first** boundaries (`ASK:`). Any rule or `ASK:` line can carry an indented `  - owner: "quote" (YYYY-MM-DD, source)` sub-bullet; the session brief hides `owner:` lines, and `/drift-check` quotes them when flagging a violation. Agents follow pinned rules for new code and flag legacy mismatches, stopping to ask only when a rule conflicts with the current task or forces a workaround.
- **`.provenance/notes.md`** holds dated, ephemeral agent advice (`- [YYYY-MM-DD] path: note`, optional `reviewed: YYYY-MM-DD`). Advice yields to the codebase: if code contradicts a note, follow the code and flag the stale note. Notes are never silently deleted; they are cleared through `/review-notes`.

### Hooks (`hooks/hooks.json`)

- **`SessionStart` (`provenance brief`):** Prints a compact brief (≤25 lines) with Goal, Focus, Non-goals, Rules, and `ASK:` lines, plus warnings if `pinned.md` has uncommitted changes or if `notes.md` has entries ready for review. Inert in repos without `.provenance/pinned.md`.
- **`PreToolUse` (`provenance hook-guard`):** Triggers Claude Code's permission prompt on `Edit` or `Write` to `.provenance/pinned.md` (normalized, case-insensitive). For `Bash`, it acts as a best-effort tripwire when a command names `pinned.md` alongside a write-like token (`>`, `tee`, `sed -i`, `mv`/`cp`/`rm`, `git checkout`/`restore`, or an interpreter). `brief` and `/drift-check` also check `git status` as a backstop.

### Skills

- **`/review-notes`:** Audits `.provenance/notes.md` against the codebase, separates redundant descriptions from still-provisional choices, proposes numbered verbatim promotions to `pinned.md`, and applies your plain-English reply before pruning.
- **`/drift-check`:** Run before opening a PR or ending an autonomous run. Reviews committed, staged, unstaged, and untracked changes against `.provenance/pinned.md` for scope creep, non-goal violations, uncommitted `pinned.md` edits, and competing patterns.

### Codex

Codex does not run Claude Code hooks. `provenance init` writes the guidance pointer into `AGENTS.md`, instructing Codex to read `.provenance/pinned.md` (or run `provenance brief`) and treat pinned edits as requiring owner approval in conversation.

## Install

1. **Add the Claude Code plugin:**
   ```bash
   claude plugin marketplace add DenamPavel/provenance
   claude plugin install provenance@provenance
   ```
   Hooks run via `uv run --project "${CLAUDE_PLUGIN_ROOT}"`, which requires `uv` on `PATH`. The first hook run builds a `.venv` in the plugin directory.

2. **Optional — install the CLI globally:**
   ```bash
   uv tool install git+https://github.com/DenamPavel/provenance.git
   ```

3. **Initialize a repository:**
   ```bash
   provenance init
   ```
   Then ask your agent to draft the Goal, Non-goals, and Focus in `.provenance/pinned.md` (and sort any existing `CLAUDE.md`/`AGENTS.md` guidance into pinned, notes, or delete). Stamp migrated notes with `reviewed: YYYY-MM-DD` so they don't immediately trigger a review. Re-running `provenance init` after upgrades refreshes the pointer block in `CLAUDE.md` and `AGENTS.md` without touching `.provenance/`.

4. **Optional — validate structure in pre-commit or CI (`provenance check`):**
   Exits 1 on unknown sections, missing rule/`ASK:` prefixes, non-`owner:` sub-bullets, brief overflow (>25 lines), or missing/stale/duplicate pointer blocks.
   ```yaml
   - repo: local
     hooks:
       - id: provenance-check
         name: provenance check
         entry: provenance check
         language: system
         pass_filenames: false
   ```

## Development

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```
