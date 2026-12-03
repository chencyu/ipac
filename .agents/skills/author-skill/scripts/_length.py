"""Each authored Markdown file's length against references/shape.md#length."""

from __future__ import annotations

from pathlib import Path

from _report import Finding, Kind

SKILL_MD_LIMIT = 500  # the spec keeps SKILL.md under 500 lines
AIM = 50  # ipac aims every authored page under 50 lines


def check(page: Path, text: str, root: Path) -> list[Finding]:
    count = len(text.splitlines())
    if page == root / "SKILL.md" and count >= SKILL_MD_LIMIT:
        return [
            Finding(
                page,
                SKILL_MD_LIMIT,
                Kind.DEFECT,
                f"{count} lines; the spec keeps SKILL.md under {SKILL_MD_LIMIT}: "
                "move each part read at a moment the rest is not to a page of its own",
            )
        ]
    if count >= AIM:
        return [
            Finding(
                page,
                AIM,
                Kind.CUE,
                f"{count} lines, past ipac's aim of under {AIM}: a part read at a moment the rest is not "
                "moves to a page of its own; a file whose lines all serve one moment stays whole",
            )
        ]
    return []
