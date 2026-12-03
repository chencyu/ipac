"""What constrains a range of Python code without being written in it.

Each function returns one ``Group`` of the model, or None when it has nothing
to show. Groups whose facts are matched by name rather than derived from the
code's meaning say so in ``limit`` and in each fact's ``basis``.
"""
from __future__ import annotations

import ast
import sys
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple, Union

from ..model import Answer, Candidate, Fact, Group
from .effects import known_effect
from .frame import Frame, Holder, last_line
from .resolve import ClassV, InstV, START, own_nodes, tail_name
from .scopes import DECORATED, FUNCTION_LIKE, FUNCTIONS, Scope, sights

FunctionLike = Union[ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda]
TRY_NODES = (ast.Try, ast.TryStar) if sys.version_info >= (3, 11) else (ast.Try,)
MATCH_NODES = (ast.Match,) if sys.version_info >= (3, 10) else ()
BRANCH_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler) + MATCH_NODES + TRY_NODES

# Manual acquisition and release, matched by name on the same receiver text.
ACQUIRE_METHODS: Dict[str, Tuple[str, ...]] = {
    "acquire": ("release",), "lock": ("unlock",), "open": ("close",), "connect": ("close", "disconnect"),
    "start": ("stop", "join", "cancel"), "begin": ("commit", "rollback", "end"), "subscribe": ("unsubscribe",),
    "register": ("unregister",), "attach": ("detach",), "mkdir": ("rmdir",),
}
ACQUIRE_CALLS: Dict[str, Tuple[str, ...]] = {
    "open": ("close",), "socket": ("close",), "connect": ("close",), "create_connection": ("close",),
    "urlopen": ("close",), "Popen": ("wait", "communicate", "kill", "terminate"),
    "NamedTemporaryFile": ("close",), "TemporaryFile": ("close",), "TemporaryDirectory": ("cleanup",),
    "ThreadPoolExecutor": ("shutdown",), "ProcessPoolExecutor": ("shutdown",), "Pool": ("close", "terminate"),
    "Session": ("close",), "Thread": ("join",),
}
IO_NAMES = ("print", "input", "open", "read", "readline", "readlines", "write", "writelines", "flush", "send",
            "sendall", "recv", "connect", "request", "get", "post", "put", "patch", "delete", "fetch", "execute",
            "executemany", "commit", "rollback", "load", "dump", "save", "remove", "unlink", "rename", "replace",
            "mkdir", "makedirs", "rmdir", "rmtree", "copy", "move", "system", "run", "call", "check_call",
            "check_output", "sleep", "log", "debug", "info", "warning", "error", "exception", "critical",
            "emit", "publish", "upload", "download", "touch", "write_text", "write_bytes", "read_text", "read_bytes")
MUTATORS = ("append", "extend", "insert", "pop", "popitem", "remove", "clear", "update", "setdefault", "add",
            "discard", "sort", "reverse", "appendleft", "extendleft", "popleft", "rotate", "difference_update",
            "intersection_update", "symmetric_difference_update", "put", "put_nowait", "push")
MUTABLE_DEFAULTS = (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)
MUTABLE_FACTORIES = ("list", "dict", "set", "bytearray", "defaultdict", "OrderedDict", "deque", "Counter")


def groups(frame: Frame) -> Tuple[Group, ...]:
    chain = frame.enclosing()
    builders: Sequence[Callable[[Frame, List[Holder]], Group]] = (
        scope_group, decorator_group, with_group, try_group, assert_group, annotation_group,
        resource_group, hazard_group, effect_group,
    )
    return tuple(g for g in (b(frame, chain) for b in builders) if g.facts)


def fact(frame: Frame, line: int, note: str, basis: str = "", answers: Sequence[Answer] = ()) -> Fact:
    return Fact(frame.source.rel, line, frame.source.code(line), note, basis, tuple(answers))


def innermost_function(chain: Sequence[Holder]) -> Optional[FunctionLike]:
    return next((n for n in reversed(chain) if isinstance(n, FUNCTION_LIKE)), None)


def region(frame: Frame, chain: Sequence[Holder]) -> Tuple[List[ast.AST], str]:
    """The nodes of the innermost enclosing function, outside nested ones, and its
    description; at module level, the nodes of the range."""
    func = innermost_function(chain)
    if func is not None:
        return list(own_nodes(func)), f"function {'<lambda>' if isinstance(func, ast.Lambda) else func.name}"
    return list(frame.nodes_in_range()), "the range"


# --- scope ---------------------------------------------------------------


def scope_group(frame: Frame, chain: List[Holder]) -> Group:
    facts: List[Fact] = []
    for node in chain:
        if isinstance(node, (ast.ClassDef,) + FUNCTION_LIKE):
            facts.append(fact(frame, node.lineno, describe_scope(frame, node)))
    func = innermost_function(chain)
    if func is not None:
        scope = frame.info.scope_of[id(func)]
        for node in own_nodes(func):
            if isinstance(node, (ast.Global, ast.Nonlocal)):
                kind = "module" if isinstance(node, ast.Global) else "enclosing function"
                facts.append(fact(frame, node.lineno, f"{', '.join(node.names)}: reads and writes go to the {kind} "
                                  f"binding, not a local of {scope.name}"))
    if not facts:
        facts.append(fact(frame, frame.start, "no function or class holds the whole range: it runs at module "
                          "level, once, when the module is first imported, and names it binds are module globals"))
    return Group("scope", "Enclosing scopes", tuple(facts))


def describe_scope(frame: Frame, node: Union[ast.ClassDef, FunctionLike]) -> str:
    scope = frame.info.scope_of[id(node)]
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(frame.source.segment(b) for b in node.bases) or "no explicit bases"
        return (f"class {node.name} ({bases}): names bound directly in its body become class attributes, "
                "which its methods reach only through self or cls")
    if isinstance(node, ast.Lambda):
        return "lambda: its body runs when the lambda is called, reading enclosing names as they are then"
    parts = [f"{'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}function {scope.name}"]
    cls = scope.enclosing_class
    role = scope.method_role
    first = scope.first_param()
    if cls is not None and not role:
        parts.append(f"static method of {cls.name}: no instance or class is passed")
    elif cls is not None and first is not None:
        what = "an instance of" if role == "instance" else "the class"
        parts.append(f"method of {cls.name}: `{first.arg}` is {what} {cls.name} or a subclass")
    if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in own_nodes(node)):
        parts.append("generator: its body runs as the result is iterated, not when called")
    elif isinstance(node, ast.AsyncFunctionDef):
        parts.append("coroutine: its body runs when the result is awaited")
    if scope.parent is not None and scope.parent.kind in ("function", "lambda"):
        parts.append(f"nested in {scope.parent.name}: free names read the enclosing bindings as they are at call time")
    return "; ".join(parts)


# --- decorators ----------------------------------------------------------


def decorator_group(frame: Frame, chain: List[Holder]) -> Group:
    facts: List[Fact] = []
    for node in chain:
        if not isinstance(node, DECORATED):
            continue
        for d in node.decorator_list:
            target = d.func if isinstance(d, ast.Call) else d
            answer = frame.answer(frame.source.segment(target), [d.lineno],
                                  frame.resolver.refer(target, frame.scope_at(d), START))
            facts.append(fact(frame, d.lineno, f"decorates {node.name}: what it returns replaces {node.name}",
                              answers=[answer]))
    return Group("decorator", "Decorators of enclosing definitions", tuple(facts))


# --- with ----------------------------------------------------------------


def with_group(frame: Frame, chain: List[Holder]) -> Group:
    facts: List[Fact] = []
    for node in chain:
        if not isinstance(node, (ast.With, ast.AsyncWith)):
            continue
        for item in node.items:
            facts.append(with_fact(frame, item, node))
    return Group("with", "Enclosing with blocks", tuple(facts))


def with_fact(frame: Frame, item: ast.withitem, node: Union[ast.With, ast.AsyncWith]) -> Fact:
    expr = item.context_expr
    target = f"; `as {frame.source.segment(item.optional_vars)}` holds what __enter__ returns" if item.optional_vars else ""
    answers = [frame.callee(expr) if isinstance(expr, ast.Call) else frame.origin(expr)]
    scope = frame.scope_at(expr)
    text = frame.source.segment(expr)
    for lead in frame.resolver.value(expr, scope, START):
        if isinstance(lead.val, InstV) and isinstance(lead.val.of, ClassV):
            for hook in ("__enter__", "__exit__"):
                leads = frame.resolver.member(lead, hook)
                answers.append(frame.answer(f"{text}.{hook}", [expr.lineno], leads))
    return fact(frame, expr.lineno, f"`{text}` is entered before L{node.lineno + 1} and exited after L{last_line(node)}, "
                f"also when an exception leaves the block{target}", answers=answers)


# --- try -----------------------------------------------------------------


def try_group(frame: Frame, chain: List[Holder]) -> Group:
    facts: List[Fact] = []
    for node in chain:
        if not isinstance(node, TRY_NODES):
            continue
        facts.append(fact(frame, node.lineno, f"the range is in the {try_part(frame, node)} of this try"))
        for h in node.handlers:
            if h.type is None:
                facts.append(fact(frame, h.lineno, "bare except: catches every exception, including "
                                  "KeyboardInterrupt and SystemExit"))
                continue
            types = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
            names = ", ".join(frame.source.segment(t) for t in types)
            bound = f", bound to `{h.name}`" if h.name else ""
            facts.append(fact(frame, h.lineno, f"catches {names}{bound}", answers=[frame.origin(t) for t in types]))
        else_line = clause_line(frame, node.orelse, "else")
        if else_line:
            facts.append(fact(frame, else_line, "else: runs only when the try body raised nothing"))
        finally_line = clause_line(frame, node.finalbody, "finally")
        if finally_line:
            facts.append(fact(frame, finally_line, "finally: runs on every exit from the try, "
                              "including return, break and exceptions"))
    return Group("try", "Enclosing try blocks", tuple(facts))


def try_part(frame: Frame, node: Union[ast.Try, ast.TryStar]) -> str:
    for part, stmts in (("body", node.body), ("else clause", node.orelse), ("finally clause", node.finalbody)):
        if stmts and stmts[0].lineno <= frame.start and frame.end <= last_line(stmts[-1]):
            return part
    for h in node.handlers:
        if h.lineno <= frame.start and frame.end <= last_line(h):
            return f"handler at L{h.lineno}"
    return "header"


def clause_line(frame: Frame, stmts: Sequence[ast.stmt], keyword: str) -> int:
    """The line of the ``else:``/``finally:`` keyword above a clause's first statement."""
    if not stmts:
        return 0
    line = stmts[0].lineno
    while line > 0:
        text = frame.source.lines[line - 1].strip() if line <= len(frame.source.lines) else ""
        if text.startswith(keyword) and text[len(keyword):].lstrip().startswith(":"):
            return line
        line -= 1
    return stmts[0].lineno


# --- asserts -------------------------------------------------------------


def assert_group(frame: Frame, chain: List[Holder]) -> Group:
    """Asserts within the range, and those run before it by the innermost
    function holding it (the module when none does)."""
    func = innermost_function(chain)
    before = [n for n in executed(func or frame.tree) if isinstance(n, ast.Assert) and n.lineno < frame.start]
    within = [n for n in frame.nodes_in_range() if isinstance(n, ast.Assert)]
    facts: List[Fact] = []
    for node in sorted(before + within, key=lambda n: n.lineno):
        where = "within the range" if frame.in_range(node.lineno) else "before the range: a precondition when reached"
        guard = conditional(frame, node, func)
        facts.append(fact(frame, node.lineno, where + (f"; only on paths through {guard}" if guard else "")
                          + "; skipped entirely under python -O"))
    return Group("assert", "Asserts", tuple(facts))


def executed(body: ast.AST) -> Iterator[ast.AST]:
    """Nodes run when ``body`` runs: class bodies run where they stand, function
    and lambda bodies only when called."""
    stack = list(ast.iter_child_nodes(body))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))


def conditional(frame: Frame, node: ast.AST, func: Optional[ast.AST]) -> str:
    """The innermost branching statement between ``node`` and ``func``."""
    for p in frame.ancestors(node):
        if p is func:
            return ""
        if isinstance(p, BRANCH_NODES):
            return f"the {type(p).__name__.lower().replace('excepthandler', 'except')} at L{p.lineno}"
    return ""


# --- annotations ---------------------------------------------------------


def annotation_group(frame: Frame, chain: List[Holder]) -> Group:
    facts: List[Fact] = []
    func = next((n for n in reversed(chain) if isinstance(n, FUNCTIONS)), None)
    if func is not None:
        outer = frame.info.scope_of[id(func)].parent or frame.info.scope
        args = func.args
        params = args.posonlyargs + args.args + [a for a in (args.vararg,) if a]
        params += args.kwonlyargs + [a for a in (args.kwarg,) if a]
        for a in params:
            if a.annotation is not None:
                facts.append(annotated(frame, a.annotation, outer, f"parameter `{a.arg}`"))
        if func.returns is not None:
            facts.append(annotated(frame, func.returns, outer, f"return of {func.name}"))
    seen: Set[int] = set()
    for node in frame.nodes_in_range():
        if not (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)):
            continue
        use = frame.info.uses.get(id(node))
        if use is None:
            continue
        for sight in sights(use.scope, node.id, use.reaching):
            for b in sight.live:
                if b.annotation is not None and b.kind != "param" and id(b) not in seen and b.source is frame.source:
                    seen.add(id(b))
                    facts.append(annotated(frame, b.annotation, b.home, f"variable `{b.name}`"))
    return Group("annotation", "Annotations in force", tuple(facts))


def annotated(frame: Frame, ann: ast.expr, scope: Scope, what: str) -> Fact:
    answer = frame.annotation(ann, scope)
    return fact(frame, ann.lineno, f"{what}: {frame.source.segment(ann)}", answers=[answer] if answer else [])


# --- resources -----------------------------------------------------------


class Acquisition:
    def __init__(self, line: int, receiver: str, verb: str, releases: Tuple[str, ...], by_call: bool) -> None:
        self.line = line
        self.receiver = receiver
        self.verb = verb
        self.releases = releases
        self.by_call = by_call

    def basis(self) -> str:
        kind = "call" if self.by_call else "method"
        return f"{kind} name `{self.verb}` paired by name with {'/'.join(self.releases)} on `{self.receiver}`"


def acquisitions(frame: Frame, nodes: Sequence[ast.AST]) -> Tuple[List[Tuple[Acquisition, int]], List[Acquisition]]:
    """Manual acquisitions in ``nodes``, split into those released on the same
    receiver (with the release line) and those never released there."""
    managed = {id(i.context_expr) for n in nodes if isinstance(n, (ast.With, ast.AsyncWith)) for i in n.items}
    acquired: List[Acquisition] = []
    released: Dict[Tuple[str, str], int] = {}
    for node in nodes:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and id(node.value) not in managed:
            verb = tail_name(node.value.func)
            if verb in ACQUIRE_CALLS and len(node.targets) == 1:
                acquired.append(Acquisition(node.lineno, frame.source.segment(node.targets[0]), verb, ACQUIRE_CALLS[verb], True))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and id(node) not in managed:
            receiver = frame.source.segment(node.func.value)
            verb = node.func.attr
            if verb in ACQUIRE_METHODS:
                acquired.append(Acquisition(node.lineno, receiver, verb, ACQUIRE_METHODS[verb], False))
            released.setdefault((receiver, verb), node.lineno)
    paired: List[Tuple[Acquisition, int]] = []
    unpaired: List[Acquisition] = []
    for a in acquired:
        line = min((released[(a.receiver, r)] for r in a.releases if (a.receiver, r) in released), default=0)
        if line:
            paired.append((a, line))
        else:
            unpaired.append(a)
    return paired, unpaired


def resource_limit(where: str) -> str:
    return (f"matched by name within {where}: a `with` statement, or an acquisition "
            f"({', '.join(sorted(set(ACQUIRE_METHODS) | set(ACQUIRE_CALLS)))}) released on the same receiver text; "
            "misses resources released in another function, a callback or __del__, receivers renamed or aliased, "
            "and APIs outside these names")


def resource_group(frame: Frame, chain: List[Holder]) -> Group:
    nodes, where = region(frame, chain)
    facts: List[Fact] = []
    for node in nodes:
        if isinstance(node, (ast.With, ast.AsyncWith)) and node not in chain:
            for item in node.items:
                facts.append(fact(frame, item.context_expr.lineno,
                                  f"`{frame.source.segment(item.context_expr)}` held for L{node.lineno}-L{last_line(node)}",
                                  basis="managed by a with statement"))
    paired, _ = acquisitions(frame, nodes)
    for a, line in paired:
        facts.append(fact(frame, a.line, f"`{a.receiver}` acquired by {a.verb}, released at L{line}", basis=a.basis()))
    facts.sort(key=lambda f: f.line)
    return Group("resource", "Resources", tuple(facts), resource_limit(where))


# --- hazards -------------------------------------------------------------


def hazard_group(frame: Frame, chain: List[Holder]) -> Group:
    facts: List[Fact] = []
    for node in chain:
        if isinstance(node, FUNCTION_LIKE):
            facts += mutable_defaults(frame, node)
    nodes, where = region(frame, chain)
    func = innermost_function(chain)
    if func is not None:
        scope = frame.info.scope_of[id(func)]
        for b in frame.info.binding_of.values():
            if b.home is scope and b.scope is not scope:
                owner = "module-level" if b.scope.kind == "module" else f"{b.scope.name}'s"
                facts.append(fact(frame, b.line, f"writes {owner} `{b.name}` (declared {scope.declared.get(b.name)}): "
                                  "the change outlives this call and is seen by every reader of that binding"))
    for n in nodes:
        if isinstance(n, ast.ExceptHandler) and n.type is None:
            facts.append(fact(frame, n.lineno, "bare except: also swallows KeyboardInterrupt and SystemExit"))
    _, unpaired = acquisitions(frame, nodes)
    for a in unpaired:
        facts.append(fact(frame, a.line, f"`{a.receiver}` acquired by {a.verb} and not released in {where}",
                          basis=f"{a.basis()}, found on no line of {where} (the Resources limit applies)"))
    facts.sort(key=lambda f: f.line)
    return Group("hazard", "Hazards", tuple(dedupe_facts(facts)))


def mutable_defaults(frame: Frame, func: FunctionLike) -> Iterator[Fact]:
    args = func.args
    positional = args.posonlyargs + args.args
    pairs: List[Tuple[ast.arg, ast.expr]] = list(zip(positional[len(positional) - len(args.defaults):], args.defaults))
    pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None]
    for a, d in pairs:
        if isinstance(d, MUTABLE_DEFAULTS) or (isinstance(d, ast.Call) and tail_name(d.func) in MUTABLE_FACTORIES):
            yield fact(frame, d.lineno, f"mutable default `{a.arg}={frame.source.segment(d)}`: "
                       "evaluated once, so every call shares one object")


def dedupe_facts(facts: Sequence[Fact]) -> List[Fact]:
    out: List[Fact] = []
    for f in facts:
        if f not in out:
            out.append(f)
    return out


# --- side effects --------------------------------------------------------


EFFECT_LIMIT = ("matched within the range only: calls into the standard library and common packages by a table of "
                "what each does (whole modules such as subprocess, socket and shutil; single functions and "
                "methods in modules that mix I/O with pure code, such as os, json, threading, logging and "
                "pathlib), builtins likewise (print, input, open); any other call named like I/O (open, write, "
                "send, execute, ...) as one that may perform I/O; mutator methods (append, update, ...), "
                "attribute and subscript writes, and del; effects inside project functions the range calls are "
                "not followed, and calls reached through aliases, reflection or unresolved receivers are "
                "classified by name alone")


def effect_group(frame: Frame, _: List[Holder]) -> Group:
    facts: List[Fact] = []
    for node in frame.nodes_in_range():
        if isinstance(node, ast.Call):
            f = call_effect(frame, node)
            if f is not None:
                facts.append(f)
        elif isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(node.ctx, ast.Store):
            kind = "attribute" if isinstance(node, ast.Attribute) else "subscript"
            facts.append(fact(frame, node.lineno, f"writes `{frame.source.segment(node)}`", basis=f"{kind} assignment target"))
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, (ast.Attribute, ast.Subscript)):
            facts.append(fact(frame, node.lineno, f"updates `{frame.source.segment(node.target)}` in place",
                              basis="augmented assignment target"))
        elif isinstance(node, ast.Delete):
            names = ", ".join(frame.source.segment(t) for t in node.targets)
            facts.append(fact(frame, node.lineno, f"deletes {names}", basis="del statement"))
    facts.sort(key=lambda f: f.line)
    return Group("effect", "Side effects in the range", tuple(dedupe_facts(facts)), EFFECT_LIMIT)


def call_effect(frame: Frame, call: ast.Call) -> Optional[Fact]:
    text = frame.source.segment(call.func)
    unclassified: List[Candidate] = []
    for c in frame.callee(call).live:
        k = known_effect(c.end)
        if k is None:
            unclassified.append(c)
        elif k.effect:
            via = "" if c.end.name == text else f" ({c.end.name})"
            return fact(frame, call.lineno, f"`{text}(...)`{via}: {k.effect}", basis=k.basis)
    defined = [c.end.name for c in unclassified if c.end.kind == "defined"]
    name = tail_name(call.func)
    if name in IO_NAMES and unclassified and not defined:
        return fact(frame, call.lineno, f"`{text}(...)` may perform I/O", basis=f"callee name `{name}`")
    if name in MUTATORS and isinstance(call.func, ast.Attribute):
        return fact(frame, call.lineno, f"`{text}(...)` may mutate `{frame.source.segment(call.func.value)}`",
                    basis=f"method name `{name}`")
    if name in IO_NAMES and defined:
        return fact(frame, call.lineno, f"`{text}(...)` calls {', '.join(defined)}, named like I/O; read it for "
                    "its effects", basis=f"callee name `{name}`")
    return None
