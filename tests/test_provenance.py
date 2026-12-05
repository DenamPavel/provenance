from datetime import date
from pathlib import Path

from provenance.cli import (
    BRIEF_MAX_LINES,
    GUIDANCE_POINTER,
    check_repo,
    cmd_check,
    cmd_init,
    evaluate_hook_guard,
    render_brief,
)


def test_init_creates_files_and_is_idempotent(tmp_path: Path) -> None:
    assert cmd_init(tmp_path) == 0
    assert (tmp_path / ".provenance" / "pinned.md").is_file()
    assert (tmp_path / ".provenance" / "notes.md").is_file()
    claude_md = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    assert "<!-- provenance:start -->" in claude_md
    assert "Record provisional choices" in claude_md
    assert "run `/drift-check`" in claude_md
    assert "<!-- provenance:start -->" in (tmp_path / "AGENTS.md").read_text(encoding="utf-8")

    # Fresh init with only placeholders reports setup incomplete
    brief = render_brief(tmp_path, today=date(2026, 12, 4), check_git=False)
    assert brief is not None
    assert "Setup incomplete" in brief

    # Running init a second time does not duplicate pointers or overwrite files
    (tmp_path / ".provenance" / "pinned.md").write_text("# Custom\n", encoding="utf-8")
    assert cmd_init(tmp_path) == 0
    assert (tmp_path / ".provenance" / "pinned.md").read_text(encoding="utf-8") == "# Custom\n"
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8").count(
        "<!-- provenance:start -->"
    ) == 1


def test_brief_is_none_when_uninitialized(tmp_path: Path) -> None:
    assert render_brief(tmp_path, check_git=False) is None


def test_brief_inlines_rules_and_nongoals_and_handles_reviewed_notes(tmp_path: Path) -> None:
    prov = tmp_path / ".provenance"
    prov.mkdir()
    (prov / "pinned.md").write_text(
        "# Pinned\n\n"
        "## Goal\nKeep guidance accurate.\n\n"
        "## Non-goals\n- No hostile-input DoS hardening.\n\n"
        "## Focus\n- Ship v2.\n\n"
        "## Rules\n- MUST: Keep CLI stdlib-only.\n- NEVER: Silently delete notes.\n",
        encoding="utf-8",
    )
    # One old note with reviewed: marker (should NOT trigger), plus nested sub-bullets
    (prov / "notes.md").write_text(
        "# Notes\n"
        "- [2026-11-01] old but reviewed (reviewed: 2026-12-01)\n"
        "  - nested rationale 1\n"
        "  - nested rationale 2\n"
        "- [2026-12-03] fresh note\n",
        encoding="utf-8",
    )

    brief = render_brief(tmp_path, today=date(2026, 12, 4), check_git=False)
    assert brief is not None
    lines = brief.splitlines()
    assert len(lines) <= BRIEF_MAX_LINES
    assert "Goal: Keep guidance accurate." in brief
    assert "Non-goal: No hostile-input DoS hardening." in brief
    assert "Rule: MUST: Keep CLI stdlib-only." in brief
    assert "Rule: NEVER: Silently delete notes." in brief
    assert "ready for review" not in brief

    # Now add an unreviewed old note and verify review trigger fires
    (prov / "notes.md").write_text(
        "# Notes\n- [2026-11-01] stale note\n",
        encoding="utf-8",
    )
    brief2 = render_brief(tmp_path, today=date(2026, 12, 4), check_git=False)
    assert brief2 is not None
    assert "ready for review (run /review-notes)" in brief2


def test_brief_caps_overflow_and_reports_remaining_count(tmp_path: Path) -> None:
    prov = tmp_path / ".provenance"
    prov.mkdir()
    many_rules = "\n".join(f"- MUST: Rule {i}" for i in range(30))
    (prov / "pinned.md").write_text(
        f"# Pinned\n\n## Goal\nTest overflow.\n\n## Focus\n- Trim rules.\n\n## Rules\n{many_rules}\n",
        encoding="utf-8",
    )
    brief = render_brief(tmp_path, today=date(2026, 12, 4), check_git=False)
    assert brief is not None
    assert len(brief.splitlines()) <= BRIEF_MAX_LINES
    assert "more Non-goals/Rules/Ask-first in .provenance/pinned.md" in brief


def test_brief_keeps_rules_and_nongoals_with_angle_brackets(tmp_path: Path) -> None:
    prov = tmp_path / ".provenance"
    prov.mkdir()
    (prov / "pinned.md").write_text(
        "# Pinned\n\n"
        "## Goal\nKeep angle-bracket text intact.\n\n"
        "## Non-goals\n"
        "- No manual CLI rituals or hash-bound `confirm <id>` ceremonies.\n\n"
        "## Focus\n- Ship v2.\n\n"
        "## Rules\n"
        "- MUST: return Result<T, E> from parsers.\n"
        "- NEVER: write to <repo>/build by hand.\n"
        "- MUST: keep tests green.\n",
        encoding="utf-8",
    )
    brief = render_brief(tmp_path, today=date(2026, 12, 4), check_git=False)
    assert brief is not None
    assert "confirm <id>" in brief
    assert "Result<T, E>" in brief
    assert "<repo>/build" in brief
    assert "keep tests green." in brief


def test_hook_guard_normalization_case_and_inertness(tmp_path: Path) -> None:
    # Inert when .provenance/pinned.md does not exist
    assert (
        evaluate_hook_guard(
            {
                "tool_name": "Edit",
                "tool_input": {"file_path": str(tmp_path / ".provenance/pinned.md")},
            },
            root=tmp_path,
        )
        is None
    )

    # Active once .provenance/pinned.md exists
    (tmp_path / ".provenance").mkdir()
    (tmp_path / ".provenance" / "pinned.md").write_text("# Pinned\n", encoding="utf-8")

    for variant in (
        r"C:\repo\.provenance\pinned.md",
        "/repo/.provenance/./pinned.md",
        "/repo/.Provenance/Pinned.md",
    ):
        res = evaluate_hook_guard(
            {"tool_name": "Edit", "tool_input": {"file_path": variant}},
            root=tmp_path,
        )
        assert res is not None, f"Expected guard to trigger for {variant}"
        assert res["hookSpecificOutput"]["permissionDecision"] == "ask"

    # Non-pinned files and non-Edit/Write tools pass through
    assert (
        evaluate_hook_guard(
            {"tool_name": "Edit", "tool_input": {"file_path": "/repo/.provenance/notes.md"}},
            root=tmp_path,
        )
        is None
    )
    assert (
        evaluate_hook_guard(
            {"tool_name": "Read", "tool_input": {"file_path": "/repo/.provenance/pinned.md"}},
            root=tmp_path,
        )
        is None
    )


GOOD_PINNED = (
    "# Pinned\n\n"
    "## Goal\nKeep guidance accurate.\n\n"
    "## Non-goals\n- No ledgers.\n\n"
    "## Focus\n- Ship v2.\n- Dogfood it.\n\n"
    "## Rules\n"
    "- MUST: Keep CLI stdlib-only.\n"
    '  - owner: "stdlib only, no deps" (2026-12-04, design review)\n'
    "- NEVER: Silently delete notes.\n\n"
    "## Ask first\n"
    "- ASK: Change dependencies or the lockfile.\n"
    '  - owner: "ask before lockfile changes" (2026-12-04, AGENTS.md)\n'
)


def _init_with(tmp_path: Path, pinned: str) -> None:
    cmd_init(tmp_path)
    (tmp_path / ".provenance" / "pinned.md").write_text(pinned, encoding="utf-8")


def test_brief_renders_ask_first_hides_owner_lines_and_trims_focus_periods(tmp_path: Path) -> None:
    _init_with(tmp_path, GOOD_PINNED)
    brief = render_brief(tmp_path, today=date(2026, 12, 4), check_git=False)
    assert brief is not None
    assert "Ask first: Change dependencies or the lockfile." in brief
    assert "owner:" not in brief
    assert "Focus: Ship v2; Dogfood it" in brief
    assert brief.count("Rule: ") == 2


def test_check_passes_on_good_repo_and_counts_unsourced(tmp_path: Path) -> None:
    _init_with(tmp_path, GOOD_PINNED)
    errors, notices = check_repo(tmp_path)
    assert errors == []
    assert notices == ["1 pinned rule/ask item(s) have no `owner:` source line"]


def test_check_flags_schema_violations(tmp_path: Path) -> None:
    _init_with(
        tmp_path,
        "# Pinned\n\n## Goal\nG.\n\n## Usage\nrun it\n\n"
        "## Rules\n- Always be nice.\n- MUST: ok.\n  - because reasons\n\n"
        "## Ask first\n- MUST: wrong prefix.\n",
    )
    errors, _ = check_repo(tmp_path)
    joined = "\n".join(errors)
    assert "unknown section '## Usage'" in joined
    assert "pinned.md:10: rule must start" in joined
    assert "only `owner:` sub-bullets" in joined
    assert "Ask first items must start `- ASK:`" in joined
    assert cmd_check(tmp_path) == 1


def test_check_flags_overflow_and_missing_pinned(tmp_path: Path) -> None:
    assert check_repo(tmp_path)[0] == [".provenance/pinned.md is missing; run `provenance init`."]
    rules = "\n".join(f"- MUST: Rule {i}" for i in range(30))
    _init_with(tmp_path, f"# Pinned\n\n## Goal\nG.\n\n## Rules\n{rules}\n")
    assert any("overflows" in e for e in check_repo(tmp_path)[0])


def test_init_replaces_stale_and_duplicate_pointer_blocks(tmp_path: Path) -> None:
    stale = "<!-- provenance:start -->\nold text\n<!-- provenance:end -->\n"
    (tmp_path / "CLAUDE.md").write_text(f"# Repo\n\n{stale}\nAfter.\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text(f"# A\n\n{stale}\n{stale}", encoding="utf-8")
    (tmp_path / ".provenance").mkdir()
    (tmp_path / ".provenance" / "pinned.md").write_text(GOOD_PINNED, encoding="utf-8")

    errors, _ = check_repo(tmp_path)
    assert "CLAUDE.md: provenance pointer block is stale; run `provenance init`" in errors
    assert "AGENTS.md: provenance pointer block is duplicate; run `provenance init`" in errors

    cmd_init(tmp_path)
    claude = (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert claude == f"# Repo\n\n{GUIDANCE_POINTER}\nAfter.\n"
    assert agents.count("<!-- provenance:start -->") == 1
    assert "old text" not in agents
    assert check_repo(tmp_path)[0] == []
    # Re-running init on current blocks changes nothing
    cmd_init(tmp_path)
    assert (tmp_path / "CLAUDE.md").read_text(encoding="utf-8") == claude


def test_hook_guard_bash_tripwire(tmp_path: Path) -> None:
    (tmp_path / ".provenance").mkdir()
    (tmp_path / ".provenance" / "pinned.md").write_text("# Pinned\n", encoding="utf-8")

    def ask(command: str) -> bool:
        res = evaluate_hook_guard(
            {"tool_name": "Bash", "tool_input": {"command": command}}, root=tmp_path
        )
        return res is not None

    for cmd in (
        "echo '- MUST: x' >> .provenance/pinned.md",
        "sed -i '' 's/a/b/' .provenance/pinned.md",
        "cat x | tee .provenance/pinned.md",
        "git restore .provenance/pinned.md",
        "python3 -c \"open('.provenance/pinned.md','w')\"",
        "mv /tmp/p .provenance/pinned.md",
    ):
        assert ask(cmd), cmd
    for cmd in (
        "cat .provenance/pinned.md",
        "git diff -- .provenance/pinned.md",
        "git status --porcelain -- .provenance/pinned.md",
        "echo hi > notes.txt",
        "grep -n MUST .provenance/pinned.md 2>/dev/null",
        "git diff -- .provenance/pinned.md 2>&1 | head",
        "cat .provenance/pinned.md &>/dev/null",
    ):
        assert not ask(cmd), cmd
