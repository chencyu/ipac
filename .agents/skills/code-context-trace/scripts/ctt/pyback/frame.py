"""One run over a range of one file: the file, its analysis, and the answers
built for it, shared by the origin, callee and context passes."""
from __future__ import annotations

import ast
import sys
from dataclasses import replace
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Tuple, Union

from ..model import Answer, Candidate
from .project import Project, Source
from .resolve import (START, ClassV, FuncV, InstV, Lead, Resolver, TRANSPARENT_DECORATORS, VarV, tail_name,
                      to_candidate)
from .scopes import DECORATED, ModuleInfo, Scope, ScopeNode

# A node that can hold a whole range and shapes what runs around it.
Holder = Union[ast.stmt, ast.Lambda, ast.ExceptHandler]


def last_line(node: Union[ast.stmt, ast.expr, ast.ExceptHandler]) -> int:
    """The line ``node`` ends on; ``ast.parse`` always sets ``end_lineno``."""
    return node.end_lineno if node.end_lineno is not None else node.lineno


class Frame:
    def __init__(self, project: Project, source: Source, start: int, end: int) -> None:
        self.project = project
        self.source = source
        self.start = start
        self.end = end
        self.resolver = Resolver(project)
        self.info: ModuleInfo = self.resolver.info(source)
        self.parents: Dict[int, ast.AST] = {}
        assert source.tree is not None
        self.tree: ast.Module = source.tree
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                self.parents[id(child)] = node
        self.callee_answers: Dict[int, Answer] = {}

    # --- positions -----------------------------------------------------

    def in_range(self, line: int) -> bool:
        return self.start <= line <= self.end

    def nodes_in_range(self) -> Iterator[ast.AST]:
        for node in ast.walk(self.tree):
            line = getattr(node, "lineno", None)
            if line is not None and self.in_range(line):
                yield node

    def parent(self, node: ast.AST) -> Optional[ast.AST]:
        return self.parents.get(id(node))

    def ancestors(self, node: ast.AST) -> Iterator[ast.AST]:
        p = self.parent(node)
        while p is not None:
            yield p
            p = self.parent(p)

    @staticmethod
    def first_line(node: Holder) -> int:
        """Where a statement starts, decorators included."""
        decorators = node.decorator_list if isinstance(node, DECORATED) else []
        return min([d.lineno for d in decorators] + [node.lineno])

    def encloses(self, node: Holder) -> bool:
        return self.first_line(node) <= self.start and self.end <= last_line(node)

    def enclosing(self) -> List[Holder]:
        """Statements, handlers and lambdas holding the whole range, outermost first."""
        out: List[Holder] = []
        body: List[Holder] = list(self.tree.body)
        while True:
            holder = next((n for n in body if self.encloses(n)), None)
            if holder is None:
                return out
            out.append(holder)
            body = held(holder)

    def scope_at(self, node: ast.AST) -> Scope:
        """The scope ``node`` is evaluated in: decorators, defaults and annotations
        of a function belong to the scope around it, its body to its own."""
        path = [node]
        for p in self.ancestors(node):
            scope = self.info.scope_of.get(id(p))
            if scope is not None and inside_body(scope.node, path):
                return scope
            path.append(p)
        return self.info.scope

    def scope_of_node(self, node: ast.AST) -> Scope:
        return self.info.scope_of.get(id(node)) or self.scope_at(node)

    # --- answers -------------------------------------------------------

    def answer(self, subject: str, lines: Sequence[int], leads: Sequence[Lead]) -> Answer:
        candidates = dedupe(to_candidate(l, self.project) for l in leads)
        return Answer(subject, tuple(sorted(set(lines))), candidates)

    def origin(self, expr: ast.expr) -> Answer:
        leads = self.resolver.refer(expr, self.scope_at(expr), START)
        return self.answer(self.source.segment(expr), [expr.lineno], leads)

    def callee(self, call: ast.Call) -> Answer:
        if id(call) not in self.callee_answers:
            leads = self.resolver.refer(call.func, self.scope_at(call), START)
            leads = [x for l in leads for x in self.called(l)]
            self.callee_answers[id(call)] = self.answer(self.source.segment(call.func), [call.func.lineno], leads)
        return self.callee_answers[id(call)]

    def called(self, lead: Lead) -> List[Lead]:
        """What calling ``lead``'s value runs: a class runs its ``__init__``, an
        instance its ``__call__``, a variable what it holds."""
        if lead.shadowed:
            return [lead]
        r = self.resolver
        v = lead.val
        if isinstance(v, VarV):
            return [x for l in r.as_value(lead) for x in (self.called(l) if not isinstance(l.val, VarV) else [l])]
        if isinstance(v, ClassV):
            inits = [m for m in r.class_member(v.scope, "__init__", lead, instance=False, after=None)
                     if isinstance(m.val, FuncV) or m.shadowed]
            if not inits:
                return [lead.noted(f"no __init__ in the project classes of the MRO of {v.scope.name}")]
            return [m if m.shadowed else m.noted(f"the call constructs {v.scope.name} and runs this __init__") for m in inits]
        if isinstance(v, FuncV):
            wrappers = [d for d in v.scope.decorators
                        if tail_name(d.func if isinstance(d, ast.Call) else d) not in TRANSPARENT_DECORATORS]
            if wrappers:
                names = ", ".join("@" + v.scope.source.segment(d) for d in wrappers)
                return [lead.noted(f"decorated with {names}: the call reaches what the decorator returns")]
            return [lead]
        if isinstance(v, InstV) and isinstance(v.of, ClassV):
            return r.member(lead, "__call__")
        return [lead]

    def annotation(self, ann: ast.expr, scope: Scope) -> Optional[Answer]:
        """The project definitions an annotation names, or None when it names none."""
        leads = self.resolver.annotation_value(ann, scope, START)
        answer = self.answer(self.source.segment(ann), [ann.lineno], leads)
        defined = tuple(c for c in answer.candidates if c.end.kind == "defined")
        return replace(answer, candidates=defined) if defined else None


def held(holder: Holder) -> List[Holder]:
    """The nodes inside ``holder`` that may in turn hold a range: its statements
    and handlers, the statements of its match cases, and the lambdas within it."""
    out: List[Holder] = []
    for child in ast.iter_child_nodes(holder):
        if isinstance(child, (ast.stmt, ast.ExceptHandler)):
            out.append(child)
        elif sys.version_info >= (3, 10) and isinstance(child, ast.match_case):
            out.extend(child.body)
    out.extend(l for l in ast.walk(holder) if isinstance(l, ast.Lambda) and l is not holder)
    return out


def inside_body(holder: ScopeNode, path: Sequence[ast.AST]) -> bool:
    """Whether the node at ``path[0]``, reached from ``holder`` through ``path``
    reversed, runs in ``holder``'s own scope."""
    child = path[-1]
    if isinstance(holder, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return child in holder.body
    if isinstance(holder, ast.Lambda):
        return child is holder.body
    first = holder.generators[0]
    return not (child is first and len(path) > 1 and path[-2] is first.iter)


def dedupe(candidates: Iterable[Candidate]) -> Tuple[Candidate, ...]:
    out: List[Candidate] = []
    for c in candidates:
        if c not in out:
            out.append(c)
    return tuple(out)


def merge(answers: Iterable[Answer]) -> Tuple[Answer, ...]:
    """One answer per subject and result, holding every line it occurs on."""
    merged: Dict[Tuple[str, Tuple[Candidate, ...]], List[int]] = {}
    for a in answers:
        merged.setdefault((a.subject, a.candidates), []).extend(a.lines)
    out = [Answer(subject, tuple(sorted(set(lines))), cands) for (subject, cands), lines in merged.items()]
    return tuple(sorted(out, key=lambda a: (a.lines[0], a.subject)))
