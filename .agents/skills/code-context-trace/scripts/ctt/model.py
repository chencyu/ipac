"""The result a language backend hands to the renderer, and its JSON form.

A backend answers three questions about a range of lines:

- ``origins``: for each name or dotted reference used in the range, where it is bound;
- ``callees``: for each call in the range, which definition it reaches;
- ``context``: what constrains the range without being written in it.

Each answer is a list of candidate chains. A chain is the steps the
resolution passed through, each at a file and line, and the end it reached.

Backend contract (the Rust tracer, ``rust_tracer/target/release/rust_tracer``)
-----------------------------------------------------------------------------
``trace.py`` validates the command line, finds the project root and the range,
then runs::

    rust_tracer <file> <start> <end> <root>

``<file>`` and ``<root>`` are absolute paths, ``<start>``/``<end>`` 1-based
inclusive line numbers already clamped to the file. The binary writes one JSON
object on stdout, UTF-8, and exits 0; any other exit status is reported as a
tracer failure together with its stderr. The object is an ``Analysis``::

    Analysis  {parse_error?: ParseError, notes?: [str],
               origins?: [Answer], callees?: [Answer], context?: [Group]}
    ParseError{line: int, column: int, message: str}
    Answer    {subject: str, lines: [int], candidates: [Candidate]}
    Candidate {steps: [Step], end: End, shadowed?: str}
    Step      {path: str, line: int, code: str, note?: str}
    End       {kind: "defined"|"builtin"|"external"|"stopped", name: str,
               cause?: Cause, why?: str, next?: str}
    Group     {kind: str, title: str, limit?: str, facts: [Fact]}
    Fact      {path: str, line: int, code: str, note?: str, basis?: str,
               answers?: [Answer]}

Keys marked ``?`` may be omitted when empty. ``analysis_from_json`` checks
every rule below and names the offending key when one is broken.

- ``path`` is relative to ``<root>`` with ``/`` separators; ``line`` is 1-based;
  ``code`` is that line's source text, stripped (it may be shortened).
- ``subject`` is the source text of the name, path or callee; ``lines`` are the
  range lines where it occurs with this same answer, ascending.
- ``end.kind``: ``defined`` means the last step is the definition reached, so
  ``steps`` is non-empty. ``builtin``: provided by the language (Python
  builtins, the Rust prelude); ``name`` says which. ``external``: lies outside
  the root and is not traversed; ``name`` is the module, crate or item path,
  and ``why`` may say what it is (standard library, an installed package).
  ``stopped``: the chain could not continue; ``cause`` is one of ``CAUSES``,
  ``why`` says what stopped it and ``next`` the move that continues it (a file
  to read, a line to trace again, an expression to look at). Every kind may
  carry ``next`` when a move applies.
- ``shadowed`` non-empty marks a candidate the code admits but that does not
  apply at the use, and says what supersedes it there. When exactly one
  candidate is not shadowed it is the one that applies; when several are not,
  which applies is not statically decidable and each is possible.
- A ``Group`` is one kind of implicit context (``kind`` a stable slug such as
  ``with`` or ``unsafe``, ``title`` its heading). ``limit`` states what a
  heuristic group can miss; each heuristic ``Fact`` states in ``basis`` what it
  was matched on. A fact that refers to definitions carries their ``answers``.
- Empty answers and groups are left out; the renderer omits them anyway.
"""
from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Dict, List, Mapping, Optional, Tuple, TypeVar, Union

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

END_KINDS = ("defined", "builtin", "external", "stopped")

CAUSES = {
    "unbound": "no binding is visible at the use",
    "star-import": "a star or glob import may supply it",
    "reflection": "it is bound or read reflectively",
    "computed": "the callee or receiver is an expression evaluated at run time",
    "unknown-type": "the receiver's class or type is not determined statically",
    "missing": "the module, class or type has no such member",
    "macro": "a macro may generate it",
    "unparsed": "the file holding the next step does not parse",
    "depth": "the chain reached the depth limit",
    "cycle": "the chain returned to a step it had already taken",
}


@dataclass(frozen=True)
class Step:
    path: str
    line: int
    code: str
    note: str = ""


@dataclass(frozen=True)
class End:
    kind: str
    name: str
    cause: str = ""
    why: str = ""
    next: str = ""


@dataclass(frozen=True)
class Candidate:
    steps: Tuple[Step, ...]
    end: End
    shadowed: str = ""


@dataclass(frozen=True)
class Answer:
    subject: str
    lines: Tuple[int, ...]
    candidates: Tuple[Candidate, ...]

    @property
    def live(self) -> Tuple[Candidate, ...]:
        return tuple(c for c in self.candidates if not c.shadowed)


@dataclass(frozen=True)
class Fact:
    path: str
    line: int
    code: str
    note: str = ""
    basis: str = ""
    answers: Tuple[Answer, ...] = ()


@dataclass(frozen=True)
class Group:
    kind: str
    title: str
    facts: Tuple[Fact, ...]
    limit: str = ""


@dataclass(frozen=True)
class ParseError:
    line: int
    column: int
    message: str


@dataclass(frozen=True)
class Analysis:
    origins: Tuple[Answer, ...] = ()
    callees: Tuple[Answer, ...] = ()
    context: Tuple[Group, ...] = ()
    notes: Tuple[str, ...] = ()
    parse_error: Optional[ParseError] = None


@dataclass(frozen=True)
class Report:
    """What ``trace.py`` prints: the run's frame around a backend's analysis."""

    language: str
    file: str
    root: str
    start: int
    end: int
    analysis: Analysis
    notes: Tuple[str, ...] = field(default=())


# --- JSON ------------------------------------------------------------------

Json = Union[None, bool, int, float, str, List["Json"], Dict[str, "Json"]]
# What the model's dataclasses hold: their field values, at any depth.
Plain = Union[None, str, int, Tuple["Plain", ...], "DataclassInstance"]


def to_json(report: Report) -> str:
    return json.dumps(_plain(report), indent=2, ensure_ascii=False)


def _plain(value: Plain) -> Json:
    """Dataclasses to objects, leaving out fields equal to their empty default;
    tuples to arrays."""
    if dataclasses.is_dataclass(value):
        out: Dict[str, Json] = {}
        for f in dataclasses.fields(value):
            item: Plain = getattr(value, f.name)
            if item in ("", (), None):
                continue
            out[f.name] = _plain(item)
        return out
    if isinstance(value, tuple):
        return [_plain(v) for v in value]
    return value


class ContractError(ValueError):
    """Backend output that breaks the contract in this module's docstring."""

    def __init__(self, where: str, problem: str) -> None:
        super().__init__(f"{where}: {problem}")


T = TypeVar("T")


def analysis_from_json(text: str) -> Analysis:
    try:
        raw: Json = json.loads(text)
    except ValueError as exc:
        raise ContractError("stdout", f"not JSON ({exc})") from exc
    return _analysis(_obj(raw, "$"), "$")


def _obj(raw: Json, where: str) -> Mapping[str, Json]:
    if not isinstance(raw, dict):
        raise ContractError(where, "expected an object")
    return raw


def _str(o: Mapping[str, Json], key: str, where: str, required: bool = True) -> str:
    if key not in o:
        if required:
            raise ContractError(f"{where}.{key}", "missing")
        return ""
    v = o[key]
    if not isinstance(v, str):
        raise ContractError(f"{where}.{key}", "expected a string")
    return v


def _int(o: Mapping[str, Json], key: str, where: str, least: int) -> int:
    v = o.get(key)
    if not isinstance(v, int) or isinstance(v, bool) or v < least:
        raise ContractError(f"{where}.{key}", f"expected an integer >= {least}")
    return v


def _seq(o: Mapping[str, Json], key: str, where: str, item: Callable[[Json, str], T]) -> Tuple[T, ...]:
    v = o.get(key, [])
    if not isinstance(v, list):
        raise ContractError(f"{where}.{key}", "expected an array")
    return tuple(item(x, f"{where}.{key}[{i}]") for i, x in enumerate(v))


def _path(o: Mapping[str, Json], where: str) -> str:
    p = _str(o, "path", where)
    if not p or "\\" in p or p.startswith("/") or (len(p) > 1 and p[1] == ":"):
        raise ContractError(f"{where}.path", f"expected a root-relative path with '/' separators, got {p!r}")
    return p


def _step(raw: Json, where: str) -> Step:
    o = _obj(raw, where)
    return Step(_path(o, where), _int(o, "line", where, 1), _str(o, "code", where), _str(o, "note", where, False))


def _end(raw: Json, where: str) -> End:
    o = _obj(raw, where)
    kind = _str(o, "kind", where)
    if kind not in END_KINDS:
        raise ContractError(f"{where}.kind", f"expected one of {', '.join(END_KINDS)}, got {kind!r}")
    cause = _str(o, "cause", where, False)
    if kind == "stopped" and cause not in CAUSES:
        raise ContractError(f"{where}.cause", f"a stopped end needs a cause, one of {', '.join(CAUSES)}")
    if kind == "stopped" and not _str(o, "why", where, False):
        raise ContractError(f"{where}.why", "a stopped end needs why")
    return End(kind, _str(o, "name", where), cause, _str(o, "why", where, False), _str(o, "next", where, False))


def _candidate(raw: Json, where: str) -> Candidate:
    o = _obj(raw, where)
    steps = _seq(o, "steps", where, _step)
    end = _end(o.get("end"), f"{where}.end")
    if end.kind == "defined" and not steps:
        raise ContractError(f"{where}.steps", "a defined end needs the definition as its last step")
    return Candidate(steps, end, _str(o, "shadowed", where, False))


def _line_no(raw: Json, where: str) -> int:
    if not isinstance(raw, int) or isinstance(raw, bool) or raw < 1:
        raise ContractError(where, "expected a line number >= 1")
    return raw


def _answer(raw: Json, where: str) -> Answer:
    o = _obj(raw, where)
    cands = _seq(o, "candidates", where, _candidate)
    if not cands:
        raise ContractError(f"{where}.candidates", "an answer needs at least one candidate")
    return Answer(_str(o, "subject", where), tuple(sorted(_seq(o, "lines", where, _line_no))), cands)


def _fact(raw: Json, where: str) -> Fact:
    o = _obj(raw, where)
    return Fact(
        _path(o, where), _int(o, "line", where, 1), _str(o, "code", where),
        _str(o, "note", where, False), _str(o, "basis", where, False), _seq(o, "answers", where, _answer),
    )


def _group(raw: Json, where: str) -> Group:
    o = _obj(raw, where)
    return Group(_str(o, "kind", where), _str(o, "title", where), _seq(o, "facts", where, _fact), _str(o, "limit", where, False))


def _note(raw: Json, where: str) -> str:
    if not isinstance(raw, str):
        raise ContractError(where, "expected a string")
    return raw


def _analysis(o: Mapping[str, Json], where: str) -> Analysis:
    pe = o.get("parse_error")
    parse_error = None
    if pe is not None:
        p = _obj(pe, f"{where}.parse_error")
        w = f"{where}.parse_error"
        parse_error = ParseError(_int(p, "line", w, 0), _int(p, "column", w, 0), _str(p, "message", w))
    return Analysis(
        _seq(o, "origins", where, _answer), _seq(o, "callees", where, _answer),
        _seq(o, "context", where, _group), _seq(o, "notes", where, _note), parse_error,
    )
