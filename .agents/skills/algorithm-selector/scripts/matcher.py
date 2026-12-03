"""Match problem tags against the algorithm catalogue.

    python matcher.py --tags              the vocabulary, by the step-1 list each tag describes
    python matcher.py TAG [TAG ...] [-m N]   entries sharing at least N of the tags
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from catalog import CATALOGUE, Catalogue, Category, Entry, Tag

# More entries than this is more than an agent examines one by one in a run.
LONG_LIST = 15

_CATEGORY_ORDER = {category: index for index, category in enumerate(Category)}


class UnknownTags(Exception):
    def __init__(self, unknown: Sequence[Tuple[str, List[str]]]) -> None:
        super().__init__(", ".join(word for word, _ in unknown))
        self.unknown = tuple(unknown)


@dataclass(frozen=True)
class Match:
    entry: Entry
    shared: Tuple[Tag, ...]
    other: Tuple[Tag, ...]


@dataclass(frozen=True)
class Result:
    selection: Tuple[Tag, ...]
    minimum: int
    listed: Tuple[Match, ...]
    count_at_least: Dict[int, int]
    below_by_paradigm: Dict[str, Tuple[Match, ...]]


def parse_selection(words: Sequence[str], catalogue: Catalogue) -> Tuple[Tag, ...]:
    """Tags as written in the vocabulary, any case, with or without '#', separated by spaces or commas."""
    selection: List[Tag] = []
    unknown: List[Tuple[str, List[str]]] = []
    for word in (w.strip().lstrip("#").lower() for raw in words for w in raw.split(",")):
        if not word:
            continue
        tag = catalogue.vocabulary.get(word)
        if tag is None:
            unknown.append((word, catalogue.closest_tags(word)))
        elif tag not in selection:
            selection.append(tag)
    if unknown:
        raise UnknownTags(unknown)
    return tuple(selection)


def default_minimum(selection_size: int) -> int:
    """Half the selection, rounded up: a fair part of it, low enough to keep recall high."""
    return max(1, (selection_size + 1) // 2)


def _tag_key(tag: Tag) -> Tuple[int, str]:
    return _CATEGORY_ORDER[tag.category], tag.name


def match(selection: Sequence[Tag], minimum: int, catalogue: Catalogue) -> Result:
    chosen = set(selection)
    matches = []
    for entry in catalogue.entries:
        shared = tuple(tag for tag in selection if tag in entry.tags)
        if shared:
            other = tuple(sorted(entry.tags - chosen, key=_tag_key))
            matches.append(Match(entry, shared, other))
    # Fewer other tags first: on equal overlap, the entry built for fewer unselected properties fits more tightly.
    matches.sort(key=lambda m: (-len(m.shared), len(m.other), m.entry.name.lower()))

    listed = tuple(m for m in matches if len(m.shared) >= minimum)
    count_at_least = {j: sum(1 for m in matches if len(m.shared) >= j) for j in range(1, len(selection) + 1)}
    listed_paradigms = {m.entry.paradigm for m in listed}
    below: Dict[str, List[Match]] = {}
    for m in matches:
        if len(m.shared) < minimum and m.entry.paradigm in listed_paradigms:
            below.setdefault(m.entry.paradigm, []).append(m)
    return Result(tuple(selection), minimum, listed, count_at_least,
                  {p: tuple(ms) for p, ms in sorted(below.items())})


# ------------------------------------------------------------------ rendering


def render_vocabulary(catalogue: Catalogue) -> str:
    width = max(len(name) for name in catalogue.vocabulary)
    lines = [
        "A tag names a property of the problem; on an entry it means the entry is built for problems",
        "with that property. Take every tag that step 1's lists support, then run: matcher.py TAG [TAG ...]",
    ]
    for category in Category:
        lines += ["", "%s: %s" % (category.title, category.scope)]
        lines += ["  %-*s  %s" % (width, tag.name, tag.meaning)
                  for tag in catalogue.vocabulary.values() if tag.category is category]
    return "\n".join(lines) + "\n"


def _movement_hint(result: Result) -> Optional[str]:
    counts = result.count_at_least
    if not result.listed:
        wider = max((j for j, c in counts.items() if j < result.minimum and c), default=None)
        if wider is None:
            return "No entry shares any of these tags."
        return "No entry shares %d or more of these tags. Widen: -m %d lists %d." % (
            result.minimum, wider, counts[wider])
    if len(result.listed) > LONG_LIST:
        narrower = min((j for j, c in counts.items() if j > result.minimum and c), default=None)
        if narrower is None:
            return ("Long list, and every listed entry shares the same tags: add a tag that step 1 supports "
                    "to separate them.")
        return "Long list. Narrow: -m %d lists %d." % (narrower, counts[narrower])
    return None


def _render_match(rank: int, m: Match, selection_size: int) -> List[str]:
    entry = m.entry
    field = "   %-16s %s"
    lines = [
        "%d. %s  [paradigm: %s]  shares %d/%d" % (rank, entry.name, entry.paradigm, len(m.shared), selection_size),
        field % ("shares:", ", ".join(t.name for t in m.shared)),
    ]
    if m.other:
        lines.append(field % ("also built for:", ", ".join(t.name for t in m.other)))
    lines.append(field % ("use:", entry.use))
    lines.append("   needs:")
    lines += ["     - %s" % need for need in entry.needs]
    lines.append(field % ("time:", entry.time))
    lines.append(field % ("space:", entry.space))
    return lines


def render_result(result: Result) -> str:
    k = len(result.selection)
    ladder = " | ".join(
        "-m %d: %d%s" % (j, c, " (shown)" if j == result.minimum else "")
        for j, c in sorted(result.count_at_least.items()))
    lines = [
        "Selected %d: %s" % (k, ", ".join(t.name for t in result.selection)),
        "Listed: %d %s sharing at least %d of the %d tags, most shared first, then fewest other tags."
        % (len(result.listed), "entry" if len(result.listed) == 1 else "entries", result.minimum, k),
        "Entries per minimum: %s" % ladder,
    ]
    hint = _movement_hint(result)
    if hint:
        lines.append(hint)
    for rank, m in enumerate(result.listed, 1):
        lines.append("")
        lines += _render_match(rank, m, k)
    if result.below_by_paradigm:
        lines += ["", "Same paradigm as a listed entry, sharing fewer tags (catalogue entries only; shared count):"]
        lines += ["  %s: %s" % (paradigm, ", ".join("%s (%d)" % (m.entry.name, len(m.shared)) for m in ms))
                  for paradigm, ms in result.below_by_paradigm.items()]
    return "\n".join(lines) + "\n"


def render_unknown(error: UnknownTags) -> str:
    lines = []
    for word, closest in error.unknown:
        known = "closest known: %s" % ", ".join(closest) if closest else "no known tag is close"
        lines.append("unknown tag %r; %s" % (word, known))
    lines.append("Run `matcher.py --tags` for the vocabulary.")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------ CLI


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("the minimum must be 1 or more, got %d" % value)
    return value


def main(argv: Optional[Sequence[str]] = None, catalogue: Catalogue = CATALOGUE) -> int:
    parser = argparse.ArgumentParser(prog="matcher.py", description="Match problem tags against the catalogue.")
    parser.add_argument("tags", nargs="*", help="tags from --tags; case-insensitive, '#' optional")
    parser.add_argument("--tags", dest="list_tags", action="store_true", help="list the tag vocabulary")
    parser.add_argument("-m", "--min", dest="minimum", type=_positive,
                        help="least number of shared tags an entry needs to be listed (default: half the tags, "
                             "rounded up)")
    args = parser.parse_args(argv)

    if args.list_tags:
        sys.stdout.write(render_vocabulary(catalogue))
        return 0
    try:
        selection = parse_selection(args.tags, catalogue)
    except UnknownTags as error:
        sys.stderr.write(render_unknown(error))
        return 2
    if not selection:
        parser.error("give the problem's tags, or --tags to list them")
    minimum = args.minimum if args.minimum is not None else default_minimum(len(selection))
    sys.stdout.write(render_result(match(selection, minimum, catalogue)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
