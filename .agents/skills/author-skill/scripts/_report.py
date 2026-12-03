"""A validator finding and the report that lists them."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable


class Kind(Enum):
    DEFECT = "defect"  # must be fixed; any one makes the exit status non-zero
    CUE = "cue"  # a judgement for the author, not a failure
    ACCEPTED = "accepted"  # something a check flags that ipac sets on purpose


@dataclass(frozen=True)
class Finding:
    file: Path
    line: int
    kind: Kind
    message: str


def render(root: Path, findings: Iterable[Finding], pages: int) -> tuple[str, int]:
    """Return the report text and the exit status it implies."""
    ordered = sorted(findings, key=lambda f: (f.file != root / "SKILL.md", str(f.file), f.line))
    lines = [f"Validated {root} ({pages} Markdown file{'' if pages == 1 else 's'})"]
    lines += [_line(root, finding) for finding in ordered]
    defects = sum(finding.kind is Kind.DEFECT for finding in ordered)
    if defects:
        lines.append(f"{defects} defect{'s' if defects > 1 else ''} to fix; run the validator again after fixing.")
    else:
        lines.append("Clean: no defect.")
    return "\n".join(lines), int(defects > 0)


def _line(root: Path, finding: Finding) -> str:
    try:
        where = finding.file.relative_to(root).as_posix()
    except ValueError:
        where = str(finding.file)
    first, *rest = finding.message.splitlines()
    return "\n".join([f"{where}:{finding.line}: {finding.kind.value}: {first}"] + ["    " + more for more in rest])
