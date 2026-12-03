"""Source text split into the lines a language's line numbers count.

``str.splitlines`` also breaks at form feeds, vertical tabs, \\x1c-\\x1e, \\x85,
\\u2028 and \\u2029, which neither Python's tokenizer nor rustc counts; a line
taken from it after one of those is the wrong line.
"""
from __future__ import annotations

import re
from typing import Tuple

LINE_BREAKS = {
    "python": re.compile(r"\r\n|\r|\n"),
    "rust": re.compile(r"\n"),
}


def split_lines(text: str, language: str) -> Tuple[str, ...]:
    """The lines of ``text`` as ``language`` numbers them, without their breaks;
    a break at the very end opens no further line."""
    lines = LINE_BREAKS[language].split(text)
    if lines[-1] == "":
        lines.pop()
    return tuple(lines)
