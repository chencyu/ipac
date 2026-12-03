"""Markdown form of a ``Report``, the same for every language."""
from __future__ import annotations

from typing import List, Sequence, Tuple

from .model import Answer, Candidate, End, Fact, Group, Report, Step


def render(report: Report) -> str:
    a = report.analysis
    out = [f"# Context trace: {report.file} L{report.start}-L{report.end} ({report.language})", "",
           f"Project root: {report.root} (resolution stays inside it; paths below are relative to it)"]
    out += [f"Note: {n}" for n in report.notes + a.notes]
    if a.parse_error is not None:
        e = a.parse_error
        out += ["", "## Parse error", "",
                f"{report.file}:L{e.line} column {e.column}: {e.message}",
                "Nothing was traced: the file must parse before names in it can be resolved."]
        return "\n".join(out) + "\n"
    for title, answers in (("Origins", a.origins), ("Callees", a.callees)):
        if answers:
            out += ["", f"## {title}", ""]
            for answer in answers:
                out += answer_lines(answer, "")
    if a.context:
        out += ["", "## Context"]
        for group in a.context:
            out += group_lines(group)
    return "\n".join(out) + "\n"


def code(text: str) -> str:
    fence = "``" if "`" in text else "`"
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def step_line(n: int, step: Step, indent: str) -> str:
    note = f" -- {step.note}" if step.note else ""
    shown = f" {code(step.code)}" if step.code else ""
    return f"{indent}{n}. {step.path}:L{step.line}{shown}{note}"


def end_summary(end: End) -> str:
    if end.kind == "defined":
        return end.name
    if end.kind == "stopped":
        return f"stopped ({end.cause}) at {code(end.name)}" if end.name else f"stopped ({end.cause})"
    what = f" ({end.why})" if end.kind == "external" and end.why else ""
    return f"{end.kind} {end.name}{what}"


def end_details(end: End, indent: str) -> List[str]:
    out: List[str] = []
    if end.kind == "stopped" and end.why:
        out.append(f"{indent}why: {end.why}")
    if end.next:
        out.append(f"{indent}next: {end.next}")
    return out


def lines_label(lines: Sequence[int]) -> str:
    return ", ".join(f"L{n}" for n in lines)


def common_prefix(candidates: Sequence[Candidate]) -> Tuple[Step, ...]:
    first = candidates[0].steps
    n = 0
    while all(len(c.steps) > n and c.steps[n] == first[n] for c in candidates):
        n += 1
    return first[:n]


def answer_lines(answer: Answer, indent: str) -> List[str]:
    head = f"{indent}- {code(answer.subject)} ({lines_label(answer.lines)})"
    cands = answer.candidates
    if len(cands) == 1:
        c = cands[0]
        out = [f"{head} -> {end_summary(c.end)}"]
        out += [step_line(i + 1, s, indent + "  ") for i, s in enumerate(c.steps)]
        return out + end_details(c.end, indent + "  ")
    live = answer.live
    if len(live) == 1:
        verdict = f"{len(cands)} candidates; the first one applies here"
    elif live:
        verdict = f"{len(live)} candidates possible here; the trace cannot tell which one applies"
    else:
        verdict = f"{len(cands)} candidates, none reaching this line"
    out = [f"{head}: {verdict}"]
    shared = common_prefix(cands)
    out += [step_line(i + 1, s, indent + "  ") for i, s in enumerate(shared)]
    ordered = list(live) + [c for c in cands if c.shadowed]
    for k, c in enumerate(ordered, 1):
        rest = c.steps[len(shared):]
        if c.shadowed:
            label = f"shadowed: {c.shadowed}"
            rest = rest[:1]
        else:
            label = "applies" if len(live) == 1 else "possible"
        out.append(f"{indent}  {chr(ord('a') + k - 1) if k <= 26 else k}) {label} -> {end_summary(c.end)}")
        out += [step_line(len(shared) + i + 1, s, indent + "     ") for i, s in enumerate(rest)]
        if not c.shadowed:
            out += end_details(c.end, indent + "     ")
    return out


def group_lines(group: Group) -> List[str]:
    out = ["", f"### {group.title}", ""]
    if group.limit:
        out += [f"Heuristic: {group.limit.rstrip('.')}.", ""]
    for f in group.facts:
        out += fact_lines(f)
    return out


def fact_lines(f: Fact) -> List[str]:
    note = f" -- {f.note}" if f.note else ""
    out = [f"- {f.path}:L{f.line} {code(f.code)}{note}"]
    if f.basis:
        out.append(f"  basis: {f.basis}")
    for answer in f.answers:
        out += answer_lines(answer, "  ")
    return out
