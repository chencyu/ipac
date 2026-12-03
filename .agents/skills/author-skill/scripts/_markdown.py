"""What a Markdown file refers to and which heading anchors it offers.

Only prose is read: YAML frontmatter and fenced code blocks hold no references.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterator, Literal, Optional
from urllib.parse import unquote


@dataclass(frozen=True)
class Reference:
    line: int
    written: str  # as the reader sees it, for the report
    path: str  # "" for an anchor in the same file
    anchor: Optional[str]
    # A link always names a file; a code span names one only when it is shaped like a path into a skill.
    form: Literal["link", "path"]
    # Set by "`path` of skill `name`": the path lies in that skill, not in the one that holds it.
    skill: Optional[str] = None


_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_OF_SKILL = re.compile(r"\s+of skill\s+`([^`\s]+)`")
_INLINE_LINK = re.compile(
    r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
    r"\(\s*(<[^<>\n]*>|[^\s()<>]*(?:\([^\s()]*\)[^\s()<>]*)*)"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\)))?\s*\)"
)
_LINK_DEFINITION = re.compile(r"^ {0,3}\[[^\]]+\]:\s*(<[^<>]*>|\S+)")
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_PATH_SHAPE = re.compile(r"^[^\s*?<>{}\[\]()|$\"':`\\]+$")
_ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_LINK_TEXT = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")


def prose_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield (line number, line) for each line outside frontmatter and fenced code."""
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        closing = next((i for i in range(1, len(lines)) if lines[i].strip() in ("---", "...")), None)
        start = 0 if closing is None else closing + 1
    fence: Optional[str] = None
    for index in range(start, len(lines)):
        line = lines[index]
        marker = _FENCE.match(line)
        if fence is None and marker:
            fence = marker.group(1)
        elif fence is None:
            yield index + 1, line
        elif marker and marker.group(1)[0] == fence[0] and len(marker.group(1)) >= len(fence) and not line[marker.end() :].strip():
            fence = None


def references(text: str) -> list[Reference]:
    found: list[Reference] = []
    for number, line in prose_lines(text):
        for span in _CODE_SPAN.finditer(line):
            found += _code_span_reference(number, span.group(2).strip(), line[span.end() :])
        outside_code = _CODE_SPAN.sub(lambda span: " " * len(span.group(0)), line)
        targets = [m.group(1) for m in _INLINE_LINK.finditer(outside_code)]
        definition = _LINK_DEFINITION.match(outside_code)
        targets += [definition.group(1)] if definition else []
        found += [ref for target in targets for ref in _link_reference(number, target)]
    return found


def anchors(text: str) -> list[str]:
    """The heading anchors of `text`, in order, numbered as GitHub numbers repeats."""
    seen: dict[str, int] = {}
    result = []
    for _, line in prose_lines(text):
        heading = _ATX_HEADING.match(line)
        if not heading:
            continue
        slug = _slug(heading.group(1) or "")
        repeat = seen.get(slug, 0)
        seen[slug] = repeat + 1
        result.append(slug if repeat == 0 else f"{slug}-{repeat}")
    return result


def _slug(heading: str) -> str:
    text = _LINK_TEXT.sub(r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def _code_span_reference(number: int, content: str, after: str) -> list[Reference]:
    if not _PATH_SHAPE.match(content) or content.startswith(("/", "~", "-")):
        return []
    owner = _OF_SKILL.match(after)
    path, _, anchor = content.partition("#")
    if owner and ("/" in path or "." in path):
        return [Reference(number, f"`{content}` of skill `{owner.group(1)}`", path, anchor or None, "path", owner.group(1))]
    return [Reference(number, f"`{content}`", path, anchor or None, "path")] if "/" in path else []


def _link_reference(number: int, target: str) -> list[Reference]:
    target = target[1:-1] if target.startswith("<") else target
    if not target or _URL_SCHEME.match(target) or target.startswith("/"):
        return []
    path, _, anchor = target.partition("#")
    return [Reference(number, f"link ({target})", unquote(path), unquote(anchor) or None, "link")]
