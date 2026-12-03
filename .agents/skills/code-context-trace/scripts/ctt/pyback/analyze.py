"""The Python backend: origins, callees and context for a range of one file."""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Iterator, List, Optional, Union

from ..model import Analysis, Answer
from .context import groups
from .frame import Frame, last_line, merge
from .project import Project
from .resolve import START

CHAIN_NODES = (ast.Name, ast.Attribute)


def analyse_range(path: Path, root: Path, start: int, end: int) -> Analysis:
    """``start``/``end`` are 1-based, inclusive and within the file."""
    project = Project(root)
    source = project.source(path)
    if source.tree is None:
        return Analysis(parse_error=source.error)
    frame = Frame(project, source, start, end)
    origins = merge(origin_answers(frame))
    callees = merge(frame.callee(n) for n in frame.nodes_in_range() if isinstance(n, ast.Call)
                    and frame.in_range(last_line(n.func)))
    return Analysis(origins, callees, groups(frame))


def origin_answers(frame: Frame) -> Iterator[Answer]:
    for node in frame.nodes_in_range():
        if isinstance(node, CHAIN_NODES) and is_origin(frame, node):
            yield frame.origin(node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            yield from import_answers(frame, node)


def is_origin(frame: Frame, node: Union[ast.Name, ast.Attribute]) -> bool:
    """A maximal name or dotted path read in the range, other than a callee.

    The receiver of an attribute write (``self`` in ``self.x = v``) is read and
    counts; an attribute written to is a binding, not a use.
    """
    parent = frame.parent(node)
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return isinstance(parent, ast.AugAssign) and parent.target is node
    if not isinstance(node.ctx, ast.Load):
        return False
    if isinstance(parent, ast.Attribute) and parent.value is node and isinstance(parent.ctx, ast.Load):
        return False
    if isinstance(parent, ast.Call) and parent.func is node:
        return False
    return chain_root(node) is not None


def chain_root(node: ast.expr) -> Optional[ast.Name]:
    while isinstance(node, ast.Attribute):
        node = node.value
    return node if isinstance(node, ast.Name) else None


def import_answers(frame: Frame, node: Union[ast.Import, ast.ImportFrom]) -> List[Answer]:
    """Each name an import in the range binds, followed to what it denotes."""
    out: List[Answer] = []
    for alias in node.names:
        b = frame.info.binding_of.get(id(alias))
        if b is None:
            continue
        out.append(frame.answer(b.name, [node.lineno], frame.resolver.follow(b, START)))
    return out
