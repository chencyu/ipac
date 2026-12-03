"""Whether each path and link in a skill's Markdown resolves against the skill root.

The loader resolves every relative path in a skill against the skill root,
whichever file holds it; a path written as "`path` of skill `name`" resolves
against that sibling skill's root instead.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

import _markdown
from _markdown import Reference
from _report import Finding, Kind

MARKDOWN_SUFFIXES = (".md", ".mdx")
# The spec's conventional directories: a code span starting with one names a file of the skill
# even before that directory exists, so a path into a missing directory is still caught.
SKILL_DIRS = ("scripts", "references", "assets")
LISTED_ENTRIES = 30


def check(page: Path, text: str, root: Path) -> list[Finding]:
    findings = []
    for reference in _markdown.references(text):
        problem = _problem(reference, page, root)
        if problem:
            findings.append(Finding(page, reference.line, Kind.DEFECT, problem))
    return findings


def _problem(reference: Reference, page: Path, root: Path) -> Optional[str]:
    base = root if reference.skill is None else root.parent / reference.skill
    if not base.is_dir():
        return f"{reference.written}: there is no skill `{reference.skill}` beside this one in {root.parent}"
    if reference.form == "path" and reference.skill is None and not _enters_skill(reference.path, root):
        return None
    reached, missing = _walk(base, reference.path)
    if missing:
        return _missing(reference, reached, missing, page, root)
    target = reached if reference.path else page
    if reference.anchor is None or target.suffix not in MARKDOWN_SUFFIXES or not target.is_file():
        return None
    offered = _anchors(target)
    if reference.anchor in offered:
        return None
    return (
        f"{reference.written}: {_shown(target, root)} has no heading with anchor `#{reference.anchor}`; "
        f"its anchors: {', '.join(offered) or 'none'}"
    )


def _enters_skill(path: str, root: Path) -> bool:
    # A bare `scripts/` names the kind of directory; only a path continuing past it names a file of the skill.
    first, _, rest = path.partition("/")
    return bool(rest.strip("/")) and first not in (".", "..") and (first in SKILL_DIRS or (root / first).exists())


def _walk(base: Path, relative: str) -> tuple[Path, list[str]]:
    """Follow `relative` from `base` by exact names; return the last directory reached and the parts not found.

    Names are matched exactly, case included, because the skill must resolve on
    case-sensitive file systems even when checked on a case-insensitive one.
    """
    here = base
    parts = [part for part in relative.split("/") if part not in ("", ".")]
    for index, part in enumerate(parts):
        if part == "..":
            here = here.parent
            continue
        try:
            names = os.listdir(here)
        except OSError:
            return here, parts[index:]
        if part not in names:
            return here, parts[index:]
        here = here / part
    return here, []


def _missing(reference: Reference, reached: Path, missing: list[str], page: Path, root: Path) -> str:
    target = os.path.normpath(reached.joinpath(*missing))
    return f"{reference.written} resolves to {target}, which does not exist\n" + (
        _found_elsewhere(reference, page, root) or f"nearest existing: {_shown(reached, root)} holding {_entries(reached)}"
    )


def _found_elsewhere(reference: Reference, page: Path, root: Path) -> Optional[str]:
    """Name where the path does exist when read the two ways a writer most often means."""
    if reference.skill is not None:
        return None
    own = page.parent
    if own != root and not _walk(own, reference.path)[1]:
        from_root = Path(os.path.relpath(own / reference.path, root)).as_posix()
        return f"read from its own file's directory it exists; a skill's paths start at the skill root: write `{from_root}`"
    for skill in sorted(root.parent.iterdir()):
        if skill != root and skill.is_dir() and not _walk(skill, reference.path)[1]:
            return f"skill `{skill.name}` has it: name a file of another skill in prose, as `{reference.path}` of skill `{skill.name}`"
    return None


@lru_cache(maxsize=None)
def _anchors(page: Path) -> list[str]:
    return _markdown.anchors(page.read_text(encoding="utf-8", errors="replace"))


def _entries(directory: Path) -> str:
    try:
        names = sorted(entry.name + ("/" if entry.is_dir() else "") for entry in os.scandir(directory))
    except OSError:
        return "nothing readable"
    shown = ", ".join(names[:LISTED_ENTRIES])
    return (shown + (", …" if len(names) > LISTED_ENTRIES else "")) or "nothing"


def _shown(path: Path, root: Path) -> str:
    try:
        relative = path.relative_to(root).as_posix()
    except ValueError:
        return os.path.normpath(path)
    return "the skill root" if relative == "." else relative + ("/" if path.is_dir() else "")
