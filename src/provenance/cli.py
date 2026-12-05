"""Minimal Provenance v2 CLI: init, brief, check, and hook-guard."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

PINNED_REL = Path(".provenance") / "pinned.md"
NOTES_REL = Path(".provenance") / "notes.md"

TOP_LEVEL_BULLET_RE = re.compile(r"^-\s+(.*)$")
NOTE_DATE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2})\]")
REVIEWED_DATE_RE = re.compile(r"\breviewed:\s*(\d{4}-\d{2}-\d{2})\b")
PLACEHOLDER_RE = re.compile(r"^(?:-\s+)?(?:(?:MUST|NEVER|PREFER|AVOID|ASK):\s*)?<[^<>]+>$")
SUB_BULLET_RE = re.compile(r"^\s+-\s+(.*)$")
RULE_RE = re.compile(r"^-\s+(?:MUST|NEVER|PREFER|AVOID):\s+\S")
ASK_RE = re.compile(r"^-\s+ASK:\s+\S")
OWNER_RE = re.compile(r"^owner:\s+\S")
# Redirects that cannot write a file (`2>/dev/null`, `2>&1`, `&>/dev/null`) are removed before matching.
HARMLESS_REDIRECT_RE = re.compile(r"(?:\d|&)?>>?\s*/dev/null\b|\d?>&\d")
WRITE_HINT_RE = re.compile(
    r">|\btee\b|\bsed\s+(?:-\S*\s+)*-i|\bperl\s+(?:-\S*\s+)*-\S*i|\b(?:mv|cp|rm|truncate|dd|install)\b"
    r"|\bgit\s+(?:checkout|restore|reset|stash|apply|mv|rm)\b|\bpython3?\b|\bnode\b|\bruby\b"
)

PINNED_SECTIONS = ("Goal", "Non-goals", "Focus", "Rules", "Ask first")
POINTER_START = "<!-- provenance:start -->"
POINTER_END = "<!-- provenance:end -->"
POINTER_FILES = ("CLAUDE.md", "AGENTS.md")

REVIEW_AGE_DAYS = 14
REVIEW_COUNT_THRESHOLD = 10
BRIEF_MAX_LINES = 25

PINNED_TEMPLATE = """# Pinned

## Goal
<1-3 sentences describing what this project is trying to achieve.>

## Non-goals
- <Explicit things we are NOT building.>

## Focus
- <1-3 current priorities.>

## Rules
<!-- Optional owner source under any rule or ASK line: `  - owner: "exact words" (YYYY-MM-DD, where said)` -->
- MUST: <Binding constraints that override contrary repo evidence.>

## Ask first
- ASK: <Actions the agent must get owner approval for before taking.>
"""

NOTES_TEMPLATE = """# Notes (Ephemeral Advice)

<!-- Canonical format: `- [YYYY-MM-DD] path: note` (optional `reviewed: YYYY-MM-DD`) -->
<!-- Advice yields to repo evidence. Never silently deleted; cleared via /review-notes. -->
"""

GUIDANCE_POINTER = """<!-- provenance:start -->
## Guidance Hierarchy (Provenance)
- `.provenance/pinned.md` holds the **Goal, Non-goals, Focus, Binding Rules, and Ask-first boundaries**. Read it before implementing if it was not injected at session start. Follow pinned rules for new code and flag legacy mismatches; stop and ask only if a pinned rule conflicts with the current task or forces a workaround. Get the owner's approval in conversation before any `ASK:` action. Flag tasks that conflict with Non-goals or fall outside Focus before implementing.
- `.provenance/notes.md` holds **ephemeral agent advice**. Advice yields to repo evidence: if the codebase contradicts a note, follow the codebase and mention the stale note.
- **Write-side rule:** Record provisional choices as top-level dated entries (`- [YYYY-MM-DD] path: note`) in `.provenance/notes.md`, not in `CLAUDE.md` or `AGENTS.md`; they stay until `/review-notes`.
- **Pinned edits:** Edit `.provenance/pinned.md` only with Edit/Write tools (never via shell/Bash).
- **Boundary check:** Before opening a PR or ending an autonomous run, run `/drift-check`.
- **Proactive cleanup:** When the session brief flags notes ready for review or `pinned.md` overflowing its cap, ask the owner once at a natural stopping point whether to run `/review-notes` or prune `pinned.md`.
<!-- provenance:end -->
"""


def find_repo_root(start: Path) -> Path:
    """Walk upward to find a directory containing .provenance or .git, else return start."""
    cur = start.resolve()
    for parent in (cur, *cur.parents):
        if (parent / ".provenance").exists() or (parent / ".git").exists():
            return parent
    return cur


def _is_placeholder(line: str) -> bool:
    """Return True if a line's entire body is an unfilled <...> template placeholder."""
    return bool(PLACEHOLDER_RE.fullmatch(line.strip()))


def _parse_section(text: str, heading: str) -> list[str]:
    """Return top-level, non-placeholder lines under `## <heading>` until the next `## `."""
    lines = text.splitlines()
    in_section = False
    out: list[str] = []
    target = f"## {heading}".lower()
    for line in lines:
        stripped = line.strip()
        if SUB_BULLET_RE.match(line):
            continue  # nested detail (e.g. `owner:` quotes) never renders as its own item
        if stripped.lower().startswith("## "):
            if in_section:
                break
            in_section = stripped.lower() == target
            continue
        if in_section and stripped and not stripped.startswith("<!--"):
            if not _is_placeholder(stripped):
                out.append(stripped)
    return out


def _notes_needing_review(notes_text: str, today: date) -> tuple[int, int, int]:
    """Return (total_top_level_notes, stale_notes, undated_notes) from notes.md."""
    total = 0
    stale = 0
    undated = 0
    cutoff = today - timedelta(days=REVIEW_AGE_DAYS)
    for line in notes_text.splitlines():
        m = TOP_LEVEL_BULLET_RE.match(line)
        if not m:
            continue
        body = m.group(1).strip()
        if not body or _is_placeholder(body):
            continue
        total += 1
        dm = NOTE_DATE_RE.match(body)
        if not dm:
            undated += 1
            continue
        try:
            effective_date = date.fromisoformat(dm.group(1))
            rm = REVIEWED_DATE_RE.search(body)
            if rm:
                effective_date = max(effective_date, date.fromisoformat(rm.group(1)))
            if effective_date <= cutoff:
                stale += 1
        except ValueError:
            undated += 1
    return total, stale, undated


def _pinned_has_uncommitted_changes(root: Path) -> bool:
    """Return True if .provenance/pinned.md has uncommitted git changes (best-effort)."""
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--", str(PINNED_REL)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


def render_brief(root: Path, today: date | None = None, check_git: bool = True) -> str | None:
    """Build a compact (<=25 line) session brief, or None if not initialized."""
    pinned_path = root / PINNED_REL
    if not pinned_path.is_file():
        return None

    today = today or date.today()
    pinned_text = pinned_path.read_text(encoding="utf-8")
    notes_path = root / NOTES_REL
    notes_text = notes_path.read_text(encoding="utf-8") if notes_path.is_file() else ""

    goal_lines = _parse_section(pinned_text, "Goal")
    non_goals = [n.lstrip("- ").strip() for n in _parse_section(pinned_text, "Non-goals")]
    focus = [f.lstrip("- ").strip().rstrip(".") for f in _parse_section(pinned_text, "Focus")]
    rules = [
        r.lstrip("- ").strip() for r in _parse_section(pinned_text, "Rules") if r.startswith("-")
    ]
    asks = [
        a.lstrip("- ").strip()
        for a in _parse_section(pinned_text, "Ask first")
        if a.startswith("-")
    ]

    lines = ["=== Provenance Brief ==="]
    if not goal_lines and not non_goals and not focus and not rules and not asks:
        lines.append(
            "Setup incomplete: ask the agent to draft Goal, Non-goals, and Focus "
            "in .provenance/pinned.md."
        )
        return "\n".join(lines)

    lines.append(f"Goal: {' '.join(goal_lines) if goal_lines else '(unset)'}")

    if focus:
        lines.append(f"Focus: {'; '.join(focus[:3])}")
        if len(focus) > 3:
            lines.append(f"  (+{len(focus) - 3} more Focus items in .provenance/pinned.md)")
    else:
        lines.append("Focus: (none set)")

    footer: list[str] = []
    if check_git and _pinned_has_uncommitted_changes(root):
        footer.append(
            "Warning: .provenance/pinned.md has uncommitted changes (review before committing)."
        )

    total_notes, stale_notes, undated_notes = _notes_needing_review(notes_text, today)
    if stale_notes > 0 or total_notes >= REVIEW_COUNT_THRESHOLD or undated_notes > 0:
        parts = [f"{total_notes} total"]
        if stale_notes:
            parts.append(f"{stale_notes} older than {REVIEW_AGE_DAYS}d")
        if undated_notes:
            parts.append(f"{undated_notes} undated")
        footer.append(f"Notes: {', '.join(parts)} — ready for review (run /review-notes).")

    footer.append(
        "Policy: Follow pinned rules for new code and flag legacy mismatches; "
        "stop and ask only if a pinned rule conflicts with the current task or forces a workaround. "
        "Notes yield to repo evidence."
    )

    # Inline Non-goals and Rules up to BRIEF_MAX_LINES (reserving room for footer + overflow line)
    budget = BRIEF_MAX_LINES - len(lines) - len(footer) - 1
    inlined: list[str] = []
    overflow_count = 0

    all_items = [
        *(f"Non-goal: {ng}" for ng in non_goals),
        *(f"Rule: {r}" for r in rules),
        *(f"Ask first: {a.removeprefix('ASK:').strip()}" for a in asks),
    ]
    for item in all_items:
        if len(inlined) < budget:
            inlined.append(item)
        else:
            overflow_count += 1

    lines.extend(inlined)
    if overflow_count > 0:
        lines.append(
            f"(+{overflow_count} more Non-goals/Rules/Ask-first in .provenance/pinned.md "
            "— read before editing; consider pruning)"
        )
    lines.extend(footer)
    return "\n".join(lines[:BRIEF_MAX_LINES])


POINTER_BLOCK_RE = re.compile(
    re.escape(POINTER_START) + r".*?" + re.escape(POINTER_END) + r"\n?", re.DOTALL
)


def _pointer_status(text: str) -> str:
    """Classify a guidance file's pointer block: missing, duplicate, stale, or current."""
    blocks = POINTER_BLOCK_RE.findall(text)
    if not blocks:
        return "missing"
    if len(blocks) > 1:
        return "duplicate"
    return "current" if blocks[0].rstrip("\n") == GUIDANCE_POINTER.rstrip("\n") else "stale"


def _sync_pointer(path: Path) -> bool:
    """Write the current GUIDANCE_POINTER into a file, replacing old or duplicate blocks."""
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    status = _pointer_status(existing)
    if status == "current":
        return False
    if status == "missing":
        sep = ""
        if existing and not existing.endswith("\n\n"):
            sep = "\n" if existing.endswith("\n") else "\n\n"
        path.write_text(existing + sep + GUIDANCE_POINTER, encoding="utf-8")
        return True
    first = POINTER_BLOCK_RE.search(existing)
    assert first is not None
    head = existing[: first.start()]
    tail = POINTER_BLOCK_RE.sub("", existing[first.start() :])
    path.write_text(head + GUIDANCE_POINTER + tail, encoding="utf-8")
    return True


def cmd_init(root: Path) -> int:
    """Create .provenance files if missing and write the current pointer into CLAUDE.md/AGENTS.md."""
    prov_dir = root / ".provenance"
    prov_dir.mkdir(exist_ok=True)
    created: list[str] = []

    pinned = root / PINNED_REL
    if not pinned.exists():
        pinned.write_text(PINNED_TEMPLATE, encoding="utf-8")
        created.append(str(PINNED_REL))

    notes = root / NOTES_REL
    if not notes.exists():
        notes.write_text(NOTES_TEMPLATE, encoding="utf-8")
        created.append(str(NOTES_REL))

    for name in POINTER_FILES:
        if _sync_pointer(root / name):
            created.append(name)

    if created:
        print("Initialized or updated Provenance:", ", ".join(created))
    else:
        print("Provenance is already initialized.")
    return 0


def cmd_brief(root: Path) -> int:
    """Print the session brief if initialized; exit 0 silently otherwise."""
    brief = render_brief(root)
    if brief:
        print(brief)
    return 0


def check_repo(root: Path) -> tuple[list[str], list[str]]:
    """Return (errors, notices) for pinned.md structure and the guidance pointer blocks."""
    pinned_path = root / PINNED_REL
    pinned_str = PINNED_REL.as_posix()
    if not pinned_path.is_file():
        return [f"{pinned_str} is missing; run `provenance init`."], []

    errors: list[str] = []
    notices: list[str] = []
    allowed = {s.lower() for s in PINNED_SECTIONS}
    section: str | None = None
    last_item_kind: str | None = None
    unsourced = 0
    pending_unsourced = False
    for n, line in enumerate(pinned_path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        where = f"{pinned_str}:{n}"
        if stripped.startswith("## "):
            section = stripped[3:].strip()
            if section.lower() not in allowed:
                errors.append(
                    f"{where}: unknown section '## {section}' "
                    f"(allowed: {', '.join(PINNED_SECTIONS)}); move reference material to CLAUDE.md"
                )
            last_item_kind = None
            continue
        if not stripped or stripped.startswith("<!--") or stripped.startswith("# "):
            continue
        if _is_placeholder(stripped):
            continue
        sub = SUB_BULLET_RE.match(line)
        if sub:
            if last_item_kind not in ("rule", "ask"):
                errors.append(f"{where}: nested bullet outside a Rules/Ask first item")
            elif not OWNER_RE.match(sub.group(1).strip()):
                errors.append(f"{where}: only `owner:` sub-bullets are allowed under a rule")
            else:
                pending_unsourced = False
            continue
        if pending_unsourced:
            unsourced += 1
            pending_unsourced = False
        key = (section or "").lower()
        if key == "rules":
            if not RULE_RE.match(stripped):
                errors.append(
                    f"{where}: rule must start `- MUST:`, `- NEVER:`, `- PREFER:` or `- AVOID:`"
                )
                last_item_kind = None
                continue
            last_item_kind, pending_unsourced = "rule", True
        elif key == "ask first":
            if not ASK_RE.match(stripped):
                errors.append(f"{where}: Ask first items must start `- ASK:`")
                last_item_kind = None
                continue
            last_item_kind, pending_unsourced = "ask", True
        else:
            last_item_kind = None
    if pending_unsourced:
        unsourced += 1

    brief = render_brief(root, check_git=False) or ""
    if "more Non-goals/Rules/Ask-first" in brief:
        errors.append(
            f"{pinned_str} overflows the {BRIEF_MAX_LINES}-line brief; prune or merge items"
        )

    for name in POINTER_FILES:
        path = root / name
        status = _pointer_status(path.read_text(encoding="utf-8")) if path.is_file() else "missing"
        if status != "current":
            errors.append(f"{name}: provenance pointer block is {status}; run `provenance init`")

    if unsourced:
        notices.append(f"{unsourced} pinned rule/ask item(s) have no `owner:` source line")
    return errors, notices


def cmd_check(root: Path) -> int:
    """Print structural problems and exit 1 if any; for pre-commit or CI."""
    errors, notices = check_repo(root)
    for e in errors:
        print(f"ERROR: {e}")
    for msg in notices:
        print(f"note: {msg}")
    if not errors:
        print("provenance check: ok")
    return 1 if errors else 0


def _targets_pinned(file_path: str) -> bool:
    """Return True if a normalized, case-insensitive path targets .provenance/pinned.md."""
    if not file_path:
        return False
    norm = os.path.normpath(file_path).replace("\\", "/").lower()
    return norm == ".provenance/pinned.md" or norm.endswith("/.provenance/pinned.md")


def evaluate_hook_guard(payload: dict, root: Path | None = None) -> dict | None:
    """Return a PreToolUse 'ask' response if a tool call may write an active .provenance/pinned.md.

    Edit/Write are matched on the normalized path. Bash is a best-effort tripwire: it asks when
    the command names pinned.md alongside a write-like token (redirect, sed -i, mv, git restore,
    an interpreter, ...). Read-only commands such as `git diff -- .provenance/pinned.md` pass.
    """
    if root is not None and not (root / PINNED_REL).is_file():
        return None
    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    if tool_name in ("Edit", "Write"):
        hit = _targets_pinned(str(tool_input.get("file_path", "")))
    elif tool_name == "Bash":
        command = str(tool_input.get("command", ""))
        hit = "pinned.md" in command.lower() and bool(
            WRITE_HINT_RE.search(HARMLESS_REDIRECT_RE.sub(" ", command))
        )
    else:
        return None
    if hit:
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": (
                    "Editing .provenance/pinned.md changes pinned goals/rules "
                    "and requires owner approval."
                ),
            }
        }
    return None


def cmd_hook_guard(root: Path) -> int:
    """Read Claude Code PreToolUse JSON from stdin and emit a permission prompt for pinned.md."""
    if not (root / PINNED_REL).is_file():
        return 0
    raw = sys.stdin.read().strip()
    if not raw:
        return 0
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return 0
    decision = evaluate_hook_guard(payload, root=root)
    if decision is not None:
        print(json.dumps(decision))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="provenance")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="initialize .provenance/pinned.md and notes.md")
    sub.add_parser("brief", help="print compact session brief")
    sub.add_parser(
        "check", help="validate pinned.md structure and pointer blocks (exit 1 on error)"
    )
    sub.add_parser("hook-guard", help="PreToolUse hook guarding .provenance/pinned.md")

    args = parser.parse_args(argv)
    root = find_repo_root(Path.cwd())
    if args.command == "init":
        return cmd_init(root)
    if args.command == "brief":
        return cmd_brief(root)
    if args.command == "check":
        return cmd_check(root)
    if args.command == "hook-guard":
        return cmd_hook_guard(root)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
