"""Python scopes, the bindings in each, and which bindings reach each use.

A module is analysed in two passes. The first builds the scope tree and one
``Binding`` per binding construct, placing each in the namespace Python puts it
in (``global``/``nonlocal`` redirect it). The second walks each scope's code in
evaluation order and records, for every ``Name`` read, the set of bindings that
can reach it: reaching definitions over the structured syntax tree, so loops
iterate to a fixpoint and every branch, handler and ``break`` joins its state.
``UNBOUND`` in a set means the name may be unbound there, which at module and
class level hands the lookup to the enclosing namespace, as Python does.
"""
from __future__ import annotations

import ast
import sys
from dataclasses import dataclass, field
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Set, Tuple, Union

from .project import Source

COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
FUNCTION_LIKE = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
DECORATED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
Comprehension = Union[ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp]
ScopeNode = Union[ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, Comprehension]
IMPLICIT_CLASSMETHODS = ("__new__", "__init_subclass__", "__class_getitem__")


class _Unbound:
    def __repr__(self) -> str:
        return "UNBOUND"


UNBOUND = _Unbound()
Reach = FrozenSet[Union["Binding", _Unbound]]
UNBOUND_ONLY: Reach = frozenset((UNBOUND,))


@dataclass(eq=False)
class Binding:
    """One construct binding ``name``.

    ``value`` is the expression the name is bound to when the binding carries
    it whole (``x = v``, ``a, b = c, d``); ``context`` is what a ``for``,
    ``with`` or ``except`` binding draws its value from. ``home`` is the scope
    the construct is written in, ``scope`` the namespace it binds in.
    """

    name: str
    kind: str
    home: "Scope"
    scope: "Scope"
    node: ast.AST
    line: int
    value: Optional[ast.expr] = None
    annotation: Optional[ast.expr] = None
    context: Optional[ast.expr] = None
    module: str = ""
    level: int = 0
    imported: str = ""
    inner: Optional["Scope"] = None

    @property
    def source(self) -> Source:
        return self.home.source


@dataclass(eq=False)
class Scope:
    kind: str  # module | class | function | lambda | comprehension
    node: ScopeNode
    name: str
    parent: Optional["Scope"]
    source: Source
    bindings: Dict[str, List[Binding]] = field(default_factory=lambda: {})
    extra: Dict[str, List[Binding]] = field(default_factory=lambda: {})
    declared: Dict[str, str] = field(default_factory=lambda: {})
    stars: List[ast.ImportFrom] = field(default_factory=lambda: [])
    instance_attrs: Dict[str, List[Binding]] = field(default_factory=lambda: {})
    exit: Dict[str, Reach] = field(default_factory=lambda: {})

    def is_local(self, name: str) -> bool:
        return name not in self.declared and (name in self.bindings or name in self.extra)

    @property
    def module(self) -> "Scope":
        s = self
        while s.parent is not None:
            s = s.parent
        return s

    @property
    def line(self) -> int:
        """The line the scope's definition starts on; 1 for a module."""
        return 1 if isinstance(self.node, ast.Module) else self.node.lineno

    @property
    def decorators(self) -> List[ast.expr]:
        return self.node.decorator_list if isinstance(self.node, DECORATED) else []

    @property
    def enclosing_class(self) -> Optional["Scope"]:
        """The class a function scope is a method of."""
        return self.parent if self.kind == "function" and self.parent and self.parent.kind == "class" else None

    @property
    def method_role(self) -> str:
        """What a method's first parameter is: ``instance``, ``class`` or ``''``."""
        if self.enclosing_class is None:
            return ""
        names = {_dotted_tail(d) for d in self.decorators}
        if "staticmethod" in names:
            return ""
        if "classmethod" in names or self.name in IMPLICIT_CLASSMETHODS:
            return "class"
        return "instance"

    def first_param(self) -> Optional[ast.arg]:
        if not isinstance(self.node, FUNCTION_LIKE):
            return None
        args = self.node.args
        positional = args.posonlyargs + args.args
        return positional[0] if positional else None


def _dotted_tail(node: ast.AST) -> str:
    while isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


@dataclass(frozen=True)
class Use:
    scope: Scope
    reaching: Optional[Reach]  # None: resolve against the namespace as it stands at the end


@dataclass(eq=False)
class ModuleInfo:
    source: Source
    scope: Scope
    uses: Dict[int, Use]
    scope_of: Dict[int, Scope]
    binding_of: Dict[int, Binding]


@dataclass(frozen=True)
class Sight:
    """What one namespace shows for a name: bindings that reach the use and
    those that do not. ``scope`` None is the builtins namespace."""

    scope: Optional[Scope]
    live: Tuple[Binding, ...]
    shadowed: Tuple[Binding, ...]


def analyse(source: Source) -> ModuleInfo:
    assert source.tree is not None
    collector = _Collector(source)
    module = collector.run(source.tree)
    info = ModuleInfo(source, module, {}, collector.scope_of, collector.binding_of)
    _run_flows(info, source.tree)
    return info


# --- lookup ----------------------------------------------------------------


def sights(scope: Scope, name: str, reaching: Optional[Reach] = None) -> List[Sight]:
    """Namespaces Python consults for ``name`` read in ``scope``, innermost first;
    a later one is consulted only where the earlier may leave the name unbound."""
    declared = scope.declared.get(name)
    if declared == "global":
        return _namespace(scope.module, name, None)
    if declared == "nonlocal":
        target = _nonlocal_target(scope, name)
        return _namespace(target, name, None) if target else [Sight(None, (), ())]
    if scope.is_local(name):
        return _namespace(scope, name, reaching)
    return _outer(scope, name)


def own(scope: Scope, name: str, reaching: Optional[Reach] = None) -> Tuple[Sight, bool]:
    """``scope``'s own bindings of ``name`` and whether it may be unbound there.
    Without ``reaching``, the bindings in force once the scope's code has run."""
    reach = reaching if reaching is not None else scope.exit.get(name, UNBOUND_ONLY)
    flow = scope.bindings.get(name, [])
    live = tuple(b for b in flow if b in reach) + tuple(scope.extra.get(name, []))
    shadowed = tuple(b for b in flow if b not in reach)
    return Sight(scope, live, shadowed), UNBOUND in reach


def _namespace(scope: Scope, name: str, reaching: Optional[Reach]) -> List[Sight]:
    sight, maybe_unbound = own(scope, name, reaching)
    if maybe_unbound and scope.kind in ("module", "class"):
        return [sight] + _outer(scope, name)
    return [sight]


def _outer(scope: Scope, name: str) -> List[Sight]:
    s = scope.parent
    while s is not None:
        if s.kind != "class" and (s.is_local(name) or name in s.declared):
            return sights(s, name)
        s = s.parent
    return [Sight(None, (), ())]


def _nonlocal_target(scope: Scope, name: str) -> Optional[Scope]:
    s = scope.parent
    while s is not None and s.kind != "module":
        if s.kind in ("function", "lambda") and s.is_local(name):
            return s
        s = s.parent
    return None


# --- pass 1: scopes and bindings ------------------------------------------


class _Collector:
    def __init__(self, source: Source) -> None:
        self.source = source
        self.scope_of: Dict[int, Scope] = {}
        self.binding_of: Dict[int, Binding] = {}
        self.pending: List[Binding] = []

    def run(self, tree: ast.Module) -> Scope:
        module = Scope("module", tree, "<module>", None, self.source)
        self.block(tree.body, module)
        for b in self.pending:
            self._place(b)
        return module

    def _place(self, b: Binding) -> None:
        declared = b.home.declared.get(b.name)
        if declared == "global":
            b.scope = b.home.module
        elif declared == "nonlocal":
            b.scope = _nonlocal_target(b.home, b.name) or b.home
        target = b.scope.extra if b.scope is not b.home else b.scope.bindings
        target.setdefault(b.name, []).append(b)

    def bind(self, key: ast.AST, name: str, kind: str, home: Scope, line: int, *,
             value: Optional[ast.expr] = None, annotation: Optional[ast.expr] = None,
             context: Optional[ast.expr] = None, module: str = "", level: int = 0, imported: str = "",
             inner: Optional[Scope] = None) -> Binding:
        b = Binding(name, kind, home, home, key, line, value, annotation, context, module, level, imported, inner)
        self.binding_of[id(key)] = b
        self.pending.append(b)
        return b

    def new_scope(self, kind: str, node: ScopeNode, name: str, parent: Scope) -> Scope:
        s = Scope(kind, node, name, parent, self.source)
        self.scope_of[id(node)] = s
        return s

    def block(self, stmts: Iterable[ast.stmt], scope: Scope) -> None:
        for s in stmts:
            self.stmt(s, scope)

    def stmt(self, node: ast.stmt, scope: Scope) -> None:
        handler = getattr(self, "st_" + type(node).__name__, None)
        if handler is not None:
            handler(node, scope)
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.stmt):
                self.stmt(child, scope)
            elif isinstance(child, ast.ExceptHandler):
                self.handler(child, scope)
            else:
                self.expr(child, scope)

    def handler(self, h: ast.ExceptHandler, scope: Scope) -> None:
        self.expr(h.type, scope)
        if h.name:
            self.bind(h, h.name, "except", scope, h.lineno, context=h.type)
        self.block(h.body, scope)

    def st_Match(self, node: ast.Match, scope: Scope) -> None:
        self.expr(node.subject, scope)
        for case in node.cases:
            self.pattern(case.pattern, scope)
            self.expr(case.guard, scope)
            self.block(case.body, scope)

    def pattern(self, p: ast.pattern, scope: Scope) -> None:
        if isinstance(p, ast.MatchMapping):
            name = p.rest
        elif isinstance(p, (ast.MatchAs, ast.MatchStar)):
            name = p.name
        else:
            name = None
        if name is not None:
            self.bind(p, name, "match", scope, p.lineno)
        for child in ast.iter_child_nodes(p):
            if isinstance(child, ast.pattern):
                self.pattern(child, scope)
            else:
                self.expr(child, scope)

    def st_FunctionDef(self, node: ast.FunctionDef, scope: Scope) -> None:
        for d in node.decorator_list:
            self.expr(d, scope)
        inner = self.new_scope("function", node, node.name, scope)
        self.arguments(node.args, scope, inner)
        self.expr(node.returns, scope)
        if sys.version_info >= (3, 12):
            for tp in node.type_params:
                assert isinstance(tp, (ast.TypeVar, ast.ParamSpec, ast.TypeVarTuple))
                self.bind(tp, tp.name, "typeparam", inner, node.lineno)
        self.bind(node, node.name, "def", scope, node.lineno, inner=inner)
        self.block(node.body, inner)

    st_AsyncFunctionDef = st_FunctionDef

    def arguments(self, args: ast.arguments, outer: Scope, inner: Scope) -> None:
        for d in list(args.defaults) + [d for d in args.kw_defaults if d is not None]:
            self.expr(d, outer)
        params = args.posonlyargs + args.args
        params += [a for a in (args.vararg,) if a] + args.kwonlyargs + [a for a in (args.kwarg,) if a]
        for a in params:
            self.expr(a.annotation, outer)
            self.bind(a, a.arg, "param", inner, a.lineno, annotation=a.annotation)

    def st_ClassDef(self, node: ast.ClassDef, scope: Scope) -> None:
        for e in list(node.decorator_list) + list(node.bases) + [k.value for k in node.keywords]:
            self.expr(e, scope)
        inner = self.new_scope("class", node, node.name, scope)
        self.block(node.body, inner)
        self.bind(node, node.name, "class", scope, node.lineno, inner=inner)

    def st_Import(self, node: ast.Import, scope: Scope) -> None:
        for a in node.names:
            name = a.asname or a.name.split(".")[0]
            self.bind(a, name, "import", scope, node.lineno, module=a.name if a.asname else name)

    def st_ImportFrom(self, node: ast.ImportFrom, scope: Scope) -> None:
        for a in node.names:
            if a.name == "*":
                scope.stars.append(node)
                continue
            self.bind(a, a.asname or a.name, "from", scope, node.lineno,
                      module=node.module or "", level=node.level or 0, imported=a.name)

    def st_Global(self, node: ast.Global, scope: Scope) -> None:
        for n in node.names:
            scope.declared[n] = "global"

    def st_Nonlocal(self, node: ast.Nonlocal, scope: Scope) -> None:
        for n in node.names:
            scope.declared[n] = "nonlocal"

    def st_Assign(self, node: ast.Assign, scope: Scope) -> None:
        self.expr(node.value, scope)
        for t in node.targets:
            self.target(t, scope, "assign", node.lineno, value=node.value)

    def st_AnnAssign(self, node: ast.AnnAssign, scope: Scope) -> None:
        self.expr(node.annotation, scope)
        self.expr(node.value, scope)
        if node.value is not None or not isinstance(node.target, ast.Name):
            self.target(node.target, scope, "assign", node.lineno, value=node.value, annotation=node.annotation)

    def st_AugAssign(self, node: ast.AugAssign, scope: Scope) -> None:
        self.expr(node.value, scope)
        if isinstance(node.target, ast.Name):
            self.bind(node.target, node.target.id, "augassign", scope, node.lineno)
        else:
            self.expr(node.target, scope)

    def st_For(self, node: ast.For, scope: Scope) -> None:
        self.expr(node.iter, scope)
        self.target(node.target, scope, "for", node.lineno, context=node.iter)
        self.block(node.body, scope)
        self.block(node.orelse, scope)

    st_AsyncFor = st_For

    def st_With(self, node: ast.With, scope: Scope) -> None:
        for item in node.items:
            self.expr(item.context_expr, scope)
            if item.optional_vars is not None:
                self.target(item.optional_vars, scope, "with", node.lineno, context=item.context_expr)
        self.block(node.body, scope)

    st_AsyncWith = st_With

    def st_TypeAlias(self, node: ast.TypeAlias, scope: Scope) -> None:
        self.bind(node.name, node.name.id, "assign", scope, node.lineno)

    def target(self, t: ast.expr, scope: Scope, kind: str, line: int, value: Optional[ast.expr] = None,
               annotation: Optional[ast.expr] = None, context: Optional[ast.expr] = None) -> None:
        if isinstance(t, ast.Name):
            self.bind(t, t.id, kind, scope, line, value=value, annotation=annotation, context=context)
        elif isinstance(t, (ast.Tuple, ast.List)):
            values: List[Optional[ast.expr]] = [None] * len(t.elts)
            if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(t.elts) and not any(
                    isinstance(e, ast.Starred) for e in t.elts + value.elts):
                values = list(value.elts)
            for e, v in zip(t.elts, values):
                self.target(e, scope, kind, line, v, None, context)
        elif isinstance(t, ast.Starred):
            self.target(t.value, scope, kind, line, None, None, context)
        else:
            self.expr(t, scope)
            self.instance_attr(t, scope, line, value, annotation)

    def instance_attr(self, t: ast.expr, scope: Scope, line: int, value: Optional[ast.expr],
                      annotation: Optional[ast.expr]) -> None:
        """``self.x = v`` in a method binds ``x`` on the instances of its class."""
        cls = scope.enclosing_class
        first = scope.first_param() if cls else None
        if (cls is None or first is None or scope.method_role != "instance" or not isinstance(t, ast.Attribute)
                or not isinstance(t.value, ast.Name) or t.value.id != first.arg):
            return
        b = Binding(t.attr, "attr", scope, cls, t, line, value=value, annotation=annotation)
        cls.instance_attrs.setdefault(t.attr, []).append(b)

    def expr(self, node: Optional[ast.AST], scope: Scope) -> None:
        if node is None:
            return
        if isinstance(node, ast.Lambda):
            inner = self.new_scope("lambda", node, "<lambda>", scope)
            self.arguments(node.args, scope, inner)
            self.expr(node.body, inner)
            return
        if isinstance(node, COMPREHENSIONS):
            self.comprehension(node, scope)
            return
        if isinstance(node, ast.NamedExpr):
            self.expr(node.value, scope)
            home = scope
            while home.kind == "comprehension" and home.parent is not None:
                home = home.parent
            self.bind(node.target, node.target.id, "walrus", home, node.lineno, value=node.value)
            return
        for child in ast.iter_child_nodes(node):
            self.expr(child, scope)

    def comprehension(self, node: Comprehension, scope: Scope) -> None:
        gens = node.generators
        self.expr(gens[0].iter, scope)
        inner = self.new_scope("comprehension", node, "<comprehension>", scope)
        for i, g in enumerate(gens):
            if i:
                self.expr(g.iter, inner)
            self.target(g.target, inner, "for", node.lineno, context=g.iter)
            for c in g.ifs:
                self.expr(c, inner)
        for e in results(node):
            self.expr(e, inner)


def results(node: Comprehension) -> List[ast.expr]:
    """The expressions a comprehension evaluates per item, after its generators."""
    if isinstance(node, ast.DictComp):
        return [e for e in (node.key, node.value) if e is not None]
    return [node.elt]


# --- pass 2: reaching bindings ---------------------------------------------

State = Optional[Dict[str, Reach]]  # None: this point is unreachable


def _join(*states: State) -> State:
    live = [s for s in states if s is not None]
    if not live:
        return None
    out: Dict[str, Reach] = {}
    for name in {k for s in live for k in s}:
        out[name] = frozenset().union(*(s.get(name, UNBOUND_ONLY) for s in live))
    return out


def _copy(state: State) -> State:
    return None if state is None else dict(state)


def _run_flows(info: ModuleInfo, tree: ast.Module) -> None:
    top = _Flow(info, info.scope, None)
    top.block(tree.body)
    info.scope.exit = top.state or {}
    done: Set[int] = set()
    queue = list(top.deferred)
    while queue:
        scope = queue.pop(0)
        if id(scope) in done:
            continue
        done.add(id(scope))
        flow = _Flow(info, scope, None)
        params = {name: frozenset(b for b in bs if b.kind in ("param", "typeparam"))
                  for name, bs in scope.bindings.items()}
        flow.state = {name: reach for name, reach in params.items() if reach}
        node = scope.node
        if isinstance(node, ast.Lambda):
            flow.expr(node.body)
        elif isinstance(node, FUNCTIONS):
            flow.block(node.body)
        scope.exit = _join(flow.state, *flow.returns) or {}
        queue += flow.deferred


class _Flow:
    """Walks one scope's code in evaluation order, carrying the reaching state.

    Class bodies and comprehensions run inline, inside the flow of the code
    that runs them, so a name they do not bind is read from that flow's
    current state; function and lambda bodies run later and are deferred.
    """

    def __init__(self, info: ModuleInfo, scope: Scope, outer: Optional["_Flow"]) -> None:
        self.info = info
        self.scope = scope
        self.outer = outer
        self.state: State = {}
        self.loops: List[Tuple[List[State], List[State]]] = []
        self.returns: List[State] = []
        self.deferred: List[Scope] = outer.deferred if outer else []

    def record(self, node: ast.Name, use: Use) -> None:
        old = self.info.uses.get(id(node))
        if old is not None and old.reaching is not None and use.reaching is not None:
            use = Use(use.scope, old.reaching | use.reaching)
        self.info.uses[id(node)] = use

    def load(self, node: ast.Name) -> None:
        flow: Optional[_Flow] = self
        from_comprehension = False
        while flow is not None:
            s = flow.scope
            skip = from_comprehension and s.kind == "class"
            if not skip and s.is_local(node.id):
                reach = None if flow.state is None else flow.state.get(node.id, UNBOUND_ONLY)
                self.record(node, Use(s, reach))
                return
            if s.kind not in ("class", "comprehension") or node.id in s.declared:
                break
            from_comprehension = from_comprehension or s.kind == "comprehension"
            flow = flow.outer
        self.record(node, Use(self.scope, None))

    def bind_key(self, key: ast.AST) -> None:
        b = self.info.binding_of.get(id(key))
        flow: Optional[_Flow] = self
        while b is not None and flow is not None:
            if flow.scope is b.scope:
                if flow.state is not None:
                    flow.state[b.name] = frozenset((b,))
                return
            flow = flow.outer

    def kill(self, name: str) -> None:
        if self.state is not None and self.scope.is_local(name):
            self.state[name] = UNBOUND_ONLY

    # expressions

    def expr(self, node: Optional[ast.AST]) -> None:
        if node is None:
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                self.load(node)
            return
        if isinstance(node, ast.NamedExpr):
            self.expr(node.value)
            self.bind_key(node.target)
            return
        if isinstance(node, ast.Lambda):
            for d in list(node.args.defaults) + list(node.args.kw_defaults):
                self.expr(d)
            self.deferred.append(self.info.scope_of[id(node)])
            return
        if isinstance(node, COMPREHENSIONS):
            self.comprehension(node)
            return
        for child in ast.iter_child_nodes(node):
            self.expr(child)

    def comprehension(self, node: Comprehension) -> None:
        gens = node.generators
        self.expr(gens[0].iter)
        inner = _Flow(self.info, self.info.scope_of[id(node)], self)
        for i, g in enumerate(gens):
            if i:
                inner.expr(g.iter)
            inner.target(g.target)
            for c in g.ifs:
                inner.expr(c)
        for e in results(node):
            inner.expr(e)

    def target(self, t: ast.expr) -> None:
        if isinstance(t, ast.Name):
            self.bind_key(t)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for e in t.elts:
                self.target(e)
        elif isinstance(t, ast.Starred):
            self.target(t.value)
        else:
            self.expr(t)

    # statements

    def block(self, stmts: Iterable[ast.stmt], trace: Optional[List[State]] = None) -> None:
        for s in stmts:
            getattr(self, "st_" + type(s).__name__, self.st_other)(s)
            if trace is not None:
                trace.append(_copy(self.state))

    def st_other(self, node: ast.stmt) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.stmt):
                self.block([child])
            else:
                self.expr(child)

    def st_FunctionDef(self, node: ast.FunctionDef) -> None:
        args = node.args
        params = args.posonlyargs + args.args + args.kwonlyargs
        params += [a for a in (args.vararg, args.kwarg) if a]
        for e in list(node.decorator_list) + list(args.defaults) + list(args.kw_defaults):
            self.expr(e)
        for a in params:
            self.expr(a.annotation)
        self.expr(node.returns)
        self.deferred.append(self.info.scope_of[id(node)])
        self.bind_key(node)

    st_AsyncFunctionDef = st_FunctionDef

    def st_ClassDef(self, node: ast.ClassDef) -> None:
        for e in list(node.decorator_list) + list(node.bases) + [k.value for k in node.keywords]:
            self.expr(e)
        scope = self.info.scope_of[id(node)]
        body = _Flow(self.info, scope, self)
        body.state = {} if self.state is not None else None
        body.block(node.body)
        scope.exit = body.state or {}
        self.bind_key(node)

    def st_Return(self, node: ast.Return) -> None:
        self.expr(node.value)
        self.returns.append(self.state)
        self.state = None

    def st_Raise(self, node: ast.Raise) -> None:
        self.expr(node.exc)
        self.expr(node.cause)
        self.state = None

    def st_Break(self, _: ast.Break) -> None:
        if self.loops:
            self.loops[-1][0].append(self.state)
        self.state = None

    def st_Continue(self, _: ast.Continue) -> None:
        if self.loops:
            self.loops[-1][1].append(self.state)
        self.state = None

    def st_Delete(self, node: ast.Delete) -> None:
        for t in node.targets:
            if isinstance(t, ast.Name):
                self.kill(t.id)
            else:
                self.expr(t)

    def st_Assign(self, node: ast.Assign) -> None:
        self.expr(node.value)
        for t in node.targets:
            self.target(t)

    def st_AugAssign(self, node: ast.AugAssign) -> None:
        if isinstance(node.target, ast.Name):
            self.load(node.target)
        else:
            self.expr(node.target)
        self.expr(node.value)
        self.target(node.target)

    def st_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.expr(node.annotation)
        self.expr(node.value)
        if node.value is not None or not isinstance(node.target, ast.Name):
            self.target(node.target)

    def st_Import(self, node: Union[ast.Import, ast.ImportFrom]) -> None:
        for a in node.names:
            self.bind_key(a)

    st_ImportFrom = st_Import

    def st_If(self, node: ast.If) -> None:
        self.expr(node.test)
        before = _copy(self.state)
        self.block(node.body)
        after_body = self.state
        self.state = before
        self.block(node.orelse)
        self.state = _join(after_body, self.state)

    def st_With(self, node: ast.With) -> None:
        for item in node.items:
            self.expr(item.context_expr)
            if item.optional_vars is not None:
                self.target(item.optional_vars)
        self.block(node.body)

    st_AsyncWith = st_With

    def st_For(self, node: ast.For) -> None:
        self.expr(node.iter)
        self.loop(node, lambda: self.target(node.target))

    st_AsyncFor = st_For

    def st_While(self, node: ast.While) -> None:
        self.loop(node, lambda: self.expr(node.test))

    def loop(self, node: Union[ast.For, ast.AsyncFor, ast.While], enter: Callable[[], None]) -> None:
        breaks: List[State] = []
        continues: List[State] = []
        self.loops.append((breaks, continues))
        head = _copy(self.state)
        while True:
            self.state = _copy(head)
            enter()
            self.block(node.body)
            new_head = _join(head, self.state, *continues)
            if new_head == head:
                break
            head = new_head
        self.loops.pop()
        self.state = _copy(head)
        self.block(node.orelse)
        self.state = _join(self.state, *breaks)

    def st_Try(self, node: Union[ast.Try, ast.TryStar]) -> None:
        trace: List[State] = [_copy(self.state)]
        self.block(node.body, trace)
        body_end = self.state
        raised = _join(*trace)
        ends: List[State] = []
        for h in node.handlers:
            self.state = _copy(raised)
            self.expr(h.type)
            if h.name:
                self.bind_key(h)
            self.block(h.body)
            ends.append(self.state)
        self.state = body_end
        self.block(node.orelse)
        ends.append(self.state)
        if node.finalbody:
            self.state = _join(*ends, raised)
            self.block(node.finalbody)
            self.state = _join(*ends)
            self.block(node.finalbody)
        else:
            self.state = _join(*ends)

    st_TryStar = st_Try

    def st_Match(self, node: ast.Match) -> None:
        self.expr(node.subject)
        before = _copy(self.state)
        ends: List[State] = [before]
        for case in node.cases:
            self.state = _copy(before)
            self.pattern(case.pattern)
            self.expr(case.guard)
            self.block(case.body)
            ends.append(self.state)
        self.state = _join(*ends)

    def pattern(self, p: ast.pattern) -> None:
        for child in ast.iter_child_nodes(p):
            if isinstance(child, ast.pattern):
                self.pattern(child)
            else:
                self.expr(child)
        self.bind_key(p)

    def st_TypeAlias(self, node: ast.TypeAlias) -> None:
        self.bind_key(node.name)
