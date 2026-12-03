"""Chains from a Python expression to the definitions it reaches.

A chain is built as a ``Lead``: the steps taken so far and the value they
reached. ``refer`` follows what an expression names (ending at the binding of
a variable), ``value`` what it evaluates to (continuing from a variable's
binding to the class of its value), and ``member`` an attribute of a value.
Every function returns all leads the code admits; a lead marked ``shadowed``
is admitted but superseded at the use.
"""
from __future__ import annotations

import ast
import builtins
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, FrozenSet, Iterator, List, Optional, Sequence, Set, Tuple, Type, Union

from ..model import Candidate, End, Step
from .project import ModuleRef, Project, Source, describe_external
from .scopes import FUNCTION_LIKE, FUNCTIONS, Binding, ModuleInfo, Scope, analyse, own, sights

MAX_STEPS = 24
# Attributes the import system sets on a module, with the classes their value
# may have; an empty tuple when the class depends on how the module was loaded.
MODULE_ATTRIBUTES: Dict[str, Tuple[str, ...]] = {
    "__name__": ("str",),
    "__file__": ("str",),
    "__doc__": ("str", "None"),
    "__package__": ("str", "None"),
    "__cached__": ("str", "None"),
    "__path__": ("list",),
    "__dict__": ("dict",),
    "__annotations__": ("dict",),
    "__spec__": ("importlib.machinery.ModuleSpec", "None"),
    "__loader__": (),
    "__builtins__": (),
}
TRANSPARENT_DECORATORS = ("staticmethod", "classmethod", "property", "cached_property", "abstractmethod",
                          "override", "wraps", "cache", "lru_cache", "setter", "getter", "deleter",
                          "overload", "final", "contextmanager", "asynccontextmanager", "dataclass")
UNION_FORMS = ("Optional", "Union")
WRAPPER_FORMS = ("Annotated", "ClassVar", "Final", "Required", "NotRequired", "ReadOnly", "InitVar")
TYPE_FORMS = ("Type", "type")
IGNORED_BASES = ("typing.Generic", "typing.Protocol", "typing_extensions.Protocol")
REFLECTION = ("getattr", "setattr", "globals", "locals", "vars", "exec", "eval", "__import__")


@dataclass(frozen=True)
class ModuleV:
    ref: ModuleRef


@dataclass(frozen=True)
class ClassV:
    scope: Scope


@dataclass(frozen=True)
class FuncV:
    scope: Scope


@dataclass(frozen=True)
class VarV:
    binding: Binding


@dataclass(frozen=True)
class BuiltinV:
    name: str


@dataclass(frozen=True)
class ModAttrV:
    """An attribute the import system sets on a module (see ``MODULE_ATTRIBUTES``)."""

    name: str


@dataclass(frozen=True)
class ExternalV:
    name: str
    what: str = ""
    next: str = ""


@dataclass(frozen=True)
class StopV:
    cause: str
    name: str
    why: str
    next: str = ""


@dataclass(frozen=True)
class InstV:
    """An instance of ``of``; ``after`` starts attribute lookup past that class
    in the MRO, as ``super()`` does."""

    of: Union[ClassV, BuiltinV, ExternalV]
    after: Optional[Scope] = None


Value = Union[ModuleV, ClassV, FuncV, VarV, BuiltinV, ModAttrV, ExternalV, StopV, InstV]


@dataclass(frozen=True)
class Lead:
    steps: Tuple[Step, ...]
    val: Value
    shadowed: str = ""
    seen: FrozenSet[object] = frozenset()

    def to(self, val: Value) -> "Lead":
        return replace(self, val=val)

    def noted(self, note: str) -> "Lead":
        """The lead with ``note`` added to its last step."""
        if not self.steps:
            return self
        last = self.steps[-1]
        merged = f"{last.note}; {note}" if last.note and note not in last.note else note
        return replace(self, steps=self.steps[:-1] + (replace(last, note=merged),))


START = Lead((), StopV("unbound", "", "nothing resolved yet"))


def fresh(lead: Lead) -> Lead:
    """``lead`` about to resolve a new name: reaching a definition already on the
    chain is then progress (a method returning its own class), not a cycle;
    ``MAX_STEPS`` still bounds the chain."""
    return replace(lead, seen=frozenset())


def stop(lead: Lead, cause: str, name: str, why: str, next_move: str = "") -> List[Lead]:
    return [lead.to(StopV(cause, name, why, next_move))]


def loc(step: Step) -> str:
    return f"{step.path}:L{step.line}"


class Resolver:
    def __init__(self, project: Project) -> None:
        self.project = project
        self._infos: Dict[Path, ModuleInfo] = {}
        self._mro: Dict[int, Tuple[object, ...]] = {}

    # --- files ---------------------------------------------------------

    def info(self, source: Source) -> ModuleInfo:
        if source.path not in self._infos:
            self._infos[source.path] = analyse(source)
        return self._infos[source.path]

    def step(self, source: Source, line: int, note: str = "") -> Step:
        return Step(source.rel, line, source.code(line), note)

    def bstep(self, b: Binding, note: str = "") -> Step:
        return self.step(b.source, b.line, note)

    def extend(self, lead: Lead, step: Step, key: object = None) -> Tuple[Lead, bool]:
        """``lead`` with ``step`` appended, or a lead that stops it: ``key`` already
        seen while resolving the current name closes a cycle, and a chain past
        ``MAX_STEPS`` stops at its depth."""
        if key is not None and key in lead.seen:
            first = next((s for s in lead.steps if (s.path, s.line) == (step.path, step.line)), step)
            return lead.to(StopV("cycle", step.code, f"{loc(step)} is already on this chain at {loc(first)}",
                                 "no step of this cycle defines the name; look for a star import or a "
                                 "binding outside the modules on the chain")), False
        if len(lead.steps) >= MAX_STEPS:
            last = lead.steps[-1]
            return lead.to(StopV("depth", step.code, f"the chain is {MAX_STEPS} steps long",
                                 f"trace again at {loc(last)}")), False
        seen = lead.seen | {key} if key is not None else lead.seen
        return replace(lead, steps=lead.steps + (step,), seen=seen), True

    # --- names ---------------------------------------------------------

    def refer(self, expr: ast.expr, scope: Scope, lead: Lead) -> List[Lead]:
        """What ``expr`` names, read in ``scope`` where its uses were not recorded."""
        if isinstance(expr, ast.Name):
            return self.refer_name(expr.id, expr, scope, lead)
        if isinstance(expr, ast.Attribute):
            out: List[Lead] = []
            for base in self.value(expr.value, scope, lead):
                out += self.member(base, expr.attr)
            return out
        return self.computed(expr, scope, lead)

    def refer_name(self, name: str, node: Optional[ast.Name], scope: Scope, lead: Lead) -> List[Lead]:
        use = self.info(scope.source).uses.get(id(node)) if node is not None else None
        where = use.scope if use else scope
        found = sights(where, name, use.reaching if use else None)
        out: List[Lead] = []
        live_lines = [b.line for s in found for b in s.live]
        unreached = sorted({b.line for s in found for b in s.shadowed})
        for sight in found:
            if sight.scope is None:
                out += self.unscoped(name, where, lead, bool(live_lines), unreached)
                continue
            for b in sight.live:
                out += self.follow(b, lead)
            for b in sight.shadowed:
                step, _ = self.extend(lead, self.bstep(b))
                out.append(replace(step.to(VarV(b)), shadowed=self.shadow_reason(live_lines, use is not None, sight.scope)))
            if not sight.live and sight.scope.kind in ("function", "lambda") and len(found) == 1:
                lines = ", ".join(f"L{b.line}" for b in sight.shadowed)
                out += stop(lead, "unbound", name, f"`{name}` is local to {sight.scope.name} (bound at {lines}) "
                            "but no binding reaches this line", "read those bindings: this line raises "
                            "UnboundLocalError when reached first")
        return out

    @staticmethod
    def shadow_reason(live_lines: Sequence[int], positional: bool, scope: Scope) -> str:
        lines = ", ".join(f"L{n}" for n in live_lines) or "none"
        if positional:
            return f"does not reach this line; the binding(s) reaching it: {lines}"
        return f"replaced by the binding(s) in force once {scope.name} has run: {lines}"

    def unscoped(self, name: str, scope: Scope, lead: Lead, others: bool, unreached: Sequence[int] = ()) -> List[Lead]:
        """``name`` seen past every scope: a builtin, or a stop saying who may bind it.
        ``others``: some binding does reach the use; ``unreached``: lines of the
        bindings that do not."""
        if name in MODULE_ATTRIBUTES:
            return [lead.to(ModAttrV(name))]
        if hasattr(builtins, name):
            return [lead.to(BuiltinV(name))]
        module = scope.module
        rel = module.source.rel
        maybe = "may be unbound here: not every path to this line binds it" if others else ""
        nowhere = f"`{name}` is bound in no scope of {rel} nor in builtins"
        if unreached:
            lines = ", ".join(f"L{n}" for n in unreached)
            nowhere = f"`{name}` is not a builtin, and its bindings in {rel} ({lines}) do not reach this line"
        if module.stars:
            starred = self.through_stars(module, name, lead)
            if starred:
                return starred
            if not maybe and self.stars_checked(module):
                return stop(lead, "unbound", name, f"{nowhere}; its star imports "
                            f"({self.star_targets(module)}) do not export it",
                            "unless code outside this file injects it (exec, builtins), this line raises NameError")
            return stop(lead, "star-import", name,
                        maybe or f"{nowhere}; a star import there may supply it",
                        "trace or read " + self.star_targets(module))
        hidden = self.class_binding(scope, name)
        if hidden and not others:
            return stop(lead, "unbound", name, f"`{name}` is bound only in the body of {hidden}, and a class body "
                        "is not visible from the functions and comprehensions inside it",
                        f"this line raises NameError; read it through the class or an instance (`{name}` as an attribute)")
        reflective = self.reflection_lines(module)
        if reflective and not others:
            return stop(lead, "reflection", name, nowhere,
                        f"read the reflective code that may bind it: {reflective}")
        return stop(lead, "unbound", name, maybe or nowhere,
                    "unless code outside this file injects it (exec, builtins), this line raises NameError")

    @staticmethod
    def class_binding(scope: Scope, name: str) -> str:
        s = scope.parent
        while s is not None:
            if s.kind == "class" and name in s.bindings:
                lines = ", ".join(f"L{b.line}" for b in s.bindings[name])
                return f"class {s.name} ({s.source.rel}:{lines})"
            s = s.parent
        return ""

    def through_stars(self, module: Scope, name: str, lead: Lead) -> List[Lead]:
        """``name`` followed through each star import of ``module`` whose project
        module exports it; empty when none can be shown to."""
        out: List[Lead] = []
        for node in module.stars:
            target, ref, scope = self.star_target(module, node)
            if ref is None or scope is None or name not in self.exports(scope).names:
                continue
            step = self.step(module.source, node.lineno, f"star import: {target} exports `{name}`")
            l, ok = self.extend(lead, step, ("star", id(node), name))
            out += self.module_member(ref, name, l) if ok else [l]
        return out

    def stars_checked(self, module: Scope) -> bool:
        """Whether the star imports of ``module`` are known to bind no name beyond
        those ``exports`` lists."""
        for node in module.stars:
            _, _, scope = self.star_target(module, node)
            if scope is None or not self.exports(scope, frozenset({module.source.path})).complete:
                return False
        return True

    def star_target(self, module: Scope, node: ast.ImportFrom) -> Tuple[str, Optional[ModuleRef], Optional[Scope]]:
        """The module a star import of ``module`` reads: its name, its file in the
        project (None when external or a namespace package), and its top-level
        scope (None unless that file parses)."""
        target = self.project.absolute(node.module or "", node.level or 0, module.source)
        ref = self.project.find(target, module.source)
        if ref is None or ref.file is None:
            return target, None, None
        source = self.project.source(ref.file)
        return target, ref, self.info(source).scope if source.tree is not None else None

    def exports(self, module: Scope, seen: FrozenSet[Path] = frozenset()) -> "Exports":
        """The names ``from module import *`` binds: those of ``__all__``, or without
        it the public top-level names, including what its own star imports bind."""
        declared = declared_exports(module)
        if declared is not None:
            return declared
        names = {n for n in {*module.bindings, *module.extra} if not n.startswith("_") and own(module, n)[0].live}
        complete = True
        seen = seen | {module.source.path}
        for node in module.stars:
            _, _, scope = self.star_target(module, node)
            if scope is None or scope.source.path in seen:
                complete = False
                continue
            inner = self.exports(scope, seen)
            names |= inner.names
            complete = complete and inner.complete
        return Exports(frozenset(names), complete)

    def star_targets(self, module: Scope) -> str:
        parts: List[str] = []
        for node in module.stars:
            mod = self.project.absolute(node.module or "", node.level or 0, module.source)
            ref = self.project.find(mod, module.source)
            target = self.project.rel(ref.file) if ref and ref.file else f"`{mod}` (external)"
            parts.append(f"{target}, star-imported at {module.source.rel}:L{node.lineno}")
        return "; ".join(parts)

    def reflection_lines(self, module: Scope) -> str:
        hits: List[str] = []
        for node in ast.walk(module.node):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("setattr", "globals", "exec", "vars"):
                hits.append(f"{module.source.rel}:L{node.lineno} `{module.source.code(node.lineno)}`")
        return ", ".join(hits[:3])

    # --- bindings ------------------------------------------------------

    def follow(self, b: Binding, lead: Lead, note: str = "") -> List[Lead]:
        lead, ok = self.extend(lead, self.bstep(b, note or self.binding_note(b)), id(b))
        if not ok:
            return [lead]
        if b.inner is not None:
            return [lead.to(ClassV(b.inner) if b.inner.kind == "class" else FuncV(b.inner))]
        if b.kind == "import":
            return self.module_leads(b.module, b.source, lead)
        if b.kind == "from":
            module = self.project.absolute(b.module, b.level, b.source)
            ref = self.project.find(module, b.source)
            if ref is None:
                return [lead.to(self.external(f"{module}.{b.imported}"))]
            return self.module_member(ref, b.imported, self.beside(lead, ref), exclude=b)
        if b.kind in ("assign", "walrus") and b.annotation is None and isinstance(b.value, (ast.Name, ast.Attribute)):
            return self.refer(b.value, b.home, lead)
        return [lead.to(VarV(b))]

    @staticmethod
    def binding_note(b: Binding) -> str:
        return f"parameter of {b.home.name}" if b.kind == "param" else ""

    def external(self, name: str) -> ExternalV:
        what, next_move = describe_external(name)
        return ExternalV(name, what, next_move)

    @staticmethod
    def beside(lead: Lead, ref: ModuleRef) -> Lead:
        if not ref.beside_importer:
            return lead
        return lead.noted("found beside the importing file, as when it runs as a script")

    def module_leads(self, module: str, importer: Source, lead: Lead) -> List[Lead]:
        ref = self.project.find(module, importer)
        if ref is None:
            return [lead.to(self.external(module))]
        return [self.module_lead(ref, self.beside(lead, ref))]

    def module_lead(self, ref: ModuleRef, lead: Lead) -> Lead:
        """``lead`` reaching module ``ref``: a step at its first line, or for a
        namespace package, which has no file to step to, a note on the last step."""
        key = ("module", ref.name)
        if ref.file is None:
            path = self.project.rel(self.project.bases[0].joinpath(*ref.name.split(".")))
            noted = lead.noted(f"namespace package {ref.name} ({path}/)")
            return replace(noted, seen=lead.seen | {key}).to(ModuleV(ref))
        source = self.project.source(ref.file)
        extended, ok = self.extend(lead, self.step(source, 1, f"module {ref.name}"), key)
        return extended.to(ModuleV(ref)) if ok else extended

    def module_member(self, ref: ModuleRef, attr: str, lead: Lead, exclude: Optional[Binding] = None) -> List[Lead]:
        """``attr`` of a module as seen once it has run; ``exclude`` is the import
        binding asking, which a package importing from itself does not see."""
        key = ("member", ref.name, attr)
        if key in lead.seen:
            last = lead.steps[-1] if lead.steps else None
            return stop(lead, "cycle", attr, f"`{attr}` of {ref.name} leads back to itself"
                        + (f" at {loc(last)}" if last else ""),
                        "no module on this import cycle defines it; look for a star import or a typo")
        lead = replace(lead, seen=lead.seen | {key})
        submodule = self.project.find(f"{ref.name}.{attr}") if ref.is_package else None
        if ref.file is None:
            if submodule:
                return [self.module_lead(submodule, lead)]
            return stop(lead, "missing", attr, f"namespace package {ref.name} has no submodule `{attr}`")
        source = self.project.source(ref.file)
        if source.tree is None:
            return self.unparsed(source, lead, attr)
        scope = self.info(source).scope
        sight, maybe_unbound = own(scope, attr)
        if exclude is not None and exclude in sight.live:
            sight = replace(sight, live=tuple(b for b in sight.live if b is not exclude))
            maybe_unbound = maybe_unbound or not sight.live
        out: List[Lead] = []
        for b in sight.live:
            out += self.follow(b, lead)
        for b in sight.shadowed:
            step, _ = self.extend(lead, self.bstep(b))
            out.append(replace(step.to(VarV(b)), shadowed=self.shadow_reason([x.line for x in sight.live], False, scope)))
        if sight.live and not maybe_unbound:
            return out
        if not out and attr in MODULE_ATTRIBUTES:
            return [lead.to(ModAttrV(attr))]
        if submodule:
            return out + [self.module_lead(submodule, lead)]
        if out:
            return out
        rel = source.rel
        starred = self.through_stars(scope, attr, lead) if scope.stars else []
        if starred:
            return starred
        if scope.stars:
            return stop(lead, "star-import", attr, f"{rel} binds no top-level `{attr}`; a star import there may supply it",
                        "trace or read " + self.star_targets(scope))
        getattr_def = own(scope, "__getattr__")[0].live
        if getattr_def:
            return stop(lead, "reflection", attr, f"{rel} binds no top-level `{attr}`; its module-level __getattr__ computes missing attributes",
                        f"read {rel}:L{getattr_def[0].line}")
        return stop(lead, "missing", attr, f"{rel} binds no top-level `{attr}`",
                    "it is set from outside the module (setattr or an assignment to the module attribute), or does not exist")

    @staticmethod
    def unparsed(source: Source, lead: Lead, name: str) -> List[Lead]:
        err = source.error
        where = f"L{err.line}: {err.message}" if err else "unknown error"
        return stop(lead, "unparsed", name, f"{source.rel} does not parse ({where})", f"read {source.rel} directly")

    # --- values --------------------------------------------------------

    def value(self, expr: ast.expr, scope: Scope, lead: Lead) -> List[Lead]:
        """What ``expr`` evaluates to; shadowed leads carry no value and are dropped."""
        if isinstance(expr, (ast.Name, ast.Attribute)):
            out: List[Lead] = []
            for l in self.refer(expr, scope, lead):
                if not l.shadowed:
                    out += self.as_value(l)
            return out
        if isinstance(expr, ast.Call):
            return self.call_value(expr, scope, lead)
        literal = literal_type(expr)
        if literal:
            return [lead.to(InstV(BuiltinV(literal)))]
        return self.computed(expr, scope, lead)

    def as_value(self, lead: Lead) -> List[Lead]:
        lead = fresh(lead)
        v = lead.val
        if isinstance(v, VarV):
            return self.binding_value(v.binding, lead)
        if isinstance(v, ModAttrV):
            return self.module_attribute_value(v.name, lead)
        if isinstance(v, FuncV) and decorated_with(v.scope, ("property", "cached_property")):
            return self.returns_value(v.scope, lead)
        return [lead]

    def module_attribute_value(self, name: str, lead: Lead) -> List[Lead]:
        """Instances of the classes ``MODULE_ATTRIBUTES`` gives ``name``; None is
        dropped, as from an Optional annotation."""
        classes = [c for c in MODULE_ATTRIBUTES[name] if c != "None"]
        if not classes:
            return stop(lead, "unknown-type", name, f"the class of module attribute `{name}` depends on how the "
                        "module was loaded", f"read what `{name}` holds at run time")
        return [lead.to(InstV(BuiltinV(c) if hasattr(builtins, c) else self.external(c))) for c in classes]

    def binding_value(self, b: Binding, lead: Lead) -> List[Lead]:
        if b.annotation is not None:
            scope = b.home.parent if b.kind == "param" else b.home
            return self.annotation_value(b.annotation, scope or b.home, lead)
        if b.kind == "param":
            return self.param_value(b, lead)
        if b.value is not None:
            return self.value(b.value, b.home, lead)
        if b.kind == "except" and b.context is not None:
            types = b.context.elts if isinstance(b.context, ast.Tuple) else [b.context]
            out: List[Lead] = []
            for t in types:
                out += [self.instance(l) for l in self.value(t, b.home, lead)]
            return out
        if b.kind == "with" and b.context is not None:
            return self.with_value(b, lead)
        source = b.source
        if b.kind == "for":
            iterable = source.segment(b.context) if b.context is not None else "the iterable"
            return stop(lead, "unknown-type", b.name, f"`{b.name}` takes each item of `{iterable}`; the item's class is not derived",
                        f"read what `{iterable}` holds")
        return stop(lead, "unknown-type", b.name,
                    f"`{b.name}` is bound at {source.rel}:L{b.line} by a construct whose value class is not derived",
                    f"read {source.rel}:L{b.line}")

    def param_value(self, b: Binding, lead: Lead) -> List[Lead]:
        func = b.home
        cls = func.enclosing_class
        first = func.first_param() if cls else None
        role = func.method_role
        if cls is not None and first is b.node and role:
            l, _ = self.extend(lead, self.step(cls.source, cls.line))
            if role == "class":
                return [l.noted(f"`{b.name}` is the class {cls.name} or a subclass").to(ClassV(cls))]
            return [l.noted(f"`{b.name}` is an instance of {cls.name} or a subclass").to(InstV(ClassV(cls)))]
        default = self.default_of(b)
        hint = f"; its default is `{b.source.segment(default)}`" if default is not None else ""
        return stop(lead, "unknown-type", b.name,
                    f"`{b.name}` is a parameter of {func.name} without an annotation, so its class is whatever callers pass{hint}",
                    f"read the calls of {func.name}, or annotate `{b.name}`")

    @staticmethod
    def default_of(b: Binding) -> Optional[ast.expr]:
        func = b.home.node
        if not isinstance(func, FUNCTION_LIKE) or not isinstance(b.node, ast.arg):
            return None
        args = func.args
        positional = args.posonlyargs + args.args
        if b.node in positional:
            offset = len(positional) - len(args.defaults)
            index = positional.index(b.node)
            return args.defaults[index - offset] if index >= offset else None
        if b.node in args.kwonlyargs:
            return args.kw_defaults[args.kwonlyargs.index(b.node)]
        return None

    def with_value(self, b: Binding, lead: Lead) -> List[Lead]:
        """A ``with ... as x`` target holds what ``__enter__`` returns."""
        assert b.context is not None
        text = b.source.segment(b.context)
        out: List[Lead] = []
        for l in self.value(b.context, b.home, lead):
            v = l.val
            if isinstance(v, InstV) and isinstance(v.of, ClassV):
                for m in self.member(l, "__enter__"):
                    if m.shadowed:
                        continue
                    if isinstance(m.val, FuncV):
                        if returns_self(m.val.scope):
                            out.append(m.noted(f"returns self: `{b.name}` is the {v.of.scope.name} instance").to(v))
                        else:
                            out += self.returns_value(m.val.scope, m)
                    else:
                        out.append(m)
            elif isinstance(v, (StopV, ExternalV)) or (isinstance(v, InstV) and not isinstance(v.of, ClassV)):
                out.append(l if isinstance(v, StopV) else l.to(StopV(
                    "unknown-type", b.name, f"`{b.name}` holds what `{text}`.__enter__() returns, outside the project",
                    f"read the __enter__ of `{text}`")))
            else:
                out += stop(l, "unknown-type", b.name, f"`{b.name}` holds what `{text}`.__enter__() returns",
                            f"read the __enter__ of `{text}`")
        return out

    def call_value(self, call: ast.Call, scope: Scope, lead: Lead) -> List[Lead]:
        if isinstance(call.func, ast.Name) and call.func.id == "super":
            special = self.super_value(call, scope, lead)
            if special is not None:
                return special
        out: List[Lead] = []
        for l in self.value(call.func, scope, lead):
            v = l.val
            if isinstance(v, ClassV):
                out.append(self.instance(l))
            elif isinstance(v, BuiltinV) and isinstance(getattr(builtins, v.name, None), type):
                out.append(l.to(InstV(v)))
            elif isinstance(v, BuiltinV):
                out += stop(l, "unknown-type", f"{v.name}(...)", f"the class of what builtin `{v.name}` returns is not derived",
                            f"read the documentation of `{v.name}` for its return type")
            elif isinstance(v, FuncV):
                out += self.returns_value(v.scope, l)
            elif isinstance(v, ExternalV):
                out.append(l.to(replace(v, name=f"{v.name}(...)")))
            elif isinstance(v, InstV) and isinstance(v.of, ClassV):
                out += self.calls_instance(l)
            else:
                out.append(l)
        return out

    def calls_instance(self, lead: Lead) -> List[Lead]:
        out: List[Lead] = []
        for m in self.member(lead, "__call__"):
            if not m.shadowed and isinstance(m.val, FuncV):
                out += self.returns_value(m.val.scope, m)
            elif not m.shadowed:
                out.append(m)
        return out

    def instance(self, lead: Lead) -> Lead:
        v = lead.val
        if isinstance(v, ClassV):
            return lead.noted(f"instance of {v.scope.name}").to(InstV(v))
        if isinstance(v, BuiltinV) and isinstance(getattr(builtins, v.name.split(".")[0], None), type):
            return lead.to(InstV(v))
        if isinstance(v, ExternalV):
            return lead.to(InstV(v))
        return lead

    def super_value(self, call: ast.Call, scope: Scope, lead: Lead) -> Optional[List[Lead]]:
        use = self.info(scope.source).uses.get(id(call.func))
        where = use.scope if use else scope
        if any(s.live for s in sights(where, "super")):
            return None
        cls: Optional[Scope] = None
        if call.args:
            classes = [l.val for l in self.value(call.args[0], where, START) if isinstance(l.val, ClassV)]
            cls = classes[0].scope if classes else None
        else:
            s: Optional[Scope] = where
            while s is not None and s.enclosing_class is None:
                s = s.parent
            cls = s.enclosing_class if s else None
        if cls is None:
            return stop(lead, "unknown-type", "super()", "the class `super()` starts from is not determined here",
                        "read the enclosing class")
        l, _ = self.extend(lead, self.step(cls.source, cls.line, f"super(): lookup continues after {cls.name} in its MRO"))
        return [l.to(InstV(ClassV(cls), after=cls))]

    def returns_value(self, func: Scope, lead: Lead) -> List[Lead]:
        lead = fresh(lead)
        node = func.node
        if isinstance(node, FUNCTIONS) and node.returns is not None:
            text = func.source.segment(node.returns)
            return self.annotation_value(node.returns, func.parent or func, lead.noted(f"returns {text}"))
        returns = [r for r in own_nodes(node) if isinstance(r, ast.Return) and r.value is not None]
        rel = func.source.rel
        listed = ", ".join(f"{rel}:L{r.lineno} `{func.source.code(r.lineno)}`" for r in returns[:3])
        return stop(lead, "unknown-type", f"{func.name}(...)", f"{func.name} has no return annotation",
                    f"read its return statements: {listed}" if listed else "it has no `return <value>`, so it returns None")

    def annotation_value(self, ann: ast.expr, scope: Scope, lead: Lead) -> List[Lead]:
        """Instances of the classes an annotation names; a union gives one lead per member."""
        if isinstance(ann, ast.Constant) and isinstance(ann.value, str):
            try:
                parsed = ast.parse(ann.value.strip(), mode="eval").body
            except SyntaxError:
                return stop(lead, "unknown-type", ann.value, f"the string annotation {ann.value!r} does not parse")
            return self.annotation_value(parsed, scope, lead)
        if isinstance(ann, ast.Constant) and ann.value is None:
            return []
        if isinstance(ann, ast.BinOp) and isinstance(ann.op, ast.BitOr):
            return self.annotation_value(ann.left, scope, lead) + self.annotation_value(ann.right, scope, lead)
        if isinstance(ann, ast.Subscript):
            form = tail_name(ann.value)
            args = subscript_args(ann)
            if form in UNION_FORMS:
                return [l for a in args for l in self.annotation_value(a, scope, lead)]
            if form in WRAPPER_FORMS and args:
                return self.annotation_value(args[0], scope, lead)
            if form in TYPE_FORMS and args:
                return [l for l in self.refer(args[0], scope, lead) if not l.shadowed]
            return self.annotation_value(ann.value, scope, lead)
        if tail_name(ann) == "Self":
            s: Optional[Scope] = scope
            while s is not None and s.kind != "class":
                s = s.parent
            if s is not None:
                l, _ = self.extend(lead, self.step(s.source, s.line))
                return [l.noted(f"Self: instance of {s.name}").to(InstV(ClassV(s)))]
        out: List[Lead] = []
        for l in self.refer(ann, scope, lead) if isinstance(ann, (ast.Name, ast.Attribute)) else self.computed(ann, scope, lead):
            if l.shadowed:
                continue
            b = l.val.binding if isinstance(l.val, VarV) else None
            if b is not None and b.value is not None:
                out += self.annotation_value(b.value, b.home, l.noted("type alias"))
            else:
                out.append(self.instance(l))
        return out

    def computed(self, expr: ast.expr, scope: Scope, lead: Lead) -> List[Lead]:
        source = scope.source
        text = source.segment(expr)
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id in REFLECTION:
            name = source.segment(expr.args[1]) if len(expr.args) > 1 else "its arguments"
            return stop(lead, "reflection", text, f"`{text}` is looked up reflectively by {expr.func.id} at run time",
                        f"the attribute name is {name}; read what it holds")
        root = next((n for n in ast.walk(expr) if isinstance(n, ast.Name)), None)
        hint = ""
        if root is not None:
            bound = [l.steps[-1] for l in self.refer_name(root.id, root, scope, START) if l.steps and not l.shadowed]
            if bound:
                hint = f"; `{root.id}` is bound at " + ", ".join(loc(s) for s in bound)
        kind = type(expr).__name__.lower()
        return stop(lead, "computed", text, f"`{text}` is a {kind} expression evaluated at run time",
                    f"read what `{text}` evaluates to{hint}")

    # --- members -------------------------------------------------------

    def member(self, lead: Lead, attr: str) -> List[Lead]:
        lead = fresh(lead)
        v = lead.val
        if isinstance(v, StopV):
            return [lead]
        if isinstance(v, (VarV, ModAttrV)):
            return [m for l in self.as_value(lead) for m in self.member(l, attr)]
        if isinstance(v, ModuleV):
            return self.module_member(v.ref, attr, lead)
        if isinstance(v, ClassV):
            return self.class_member(v.scope, attr, lead, instance=False, after=None)
        if isinstance(v, InstV) and isinstance(v.of, ClassV):
            return self.class_member(v.of.scope, attr, lead, instance=True, after=v.after)
        target = v.of if isinstance(v, InstV) else v
        if isinstance(target, ExternalV):
            return [lead.to(replace(target, name=f"{target.name}.{attr}"))]
        if isinstance(target, BuiltinV):
            obj = getattr(builtins, target.name, None)
            if obj is not None and hasattr(obj, attr):
                return [lead.to(BuiltinV(f"{target.name}.{attr}"))]
            return stop(lead, "missing", attr, f"builtin `{target.name}` has no attribute `{attr}`")
        assert isinstance(v, FuncV)
        return stop(lead, "missing", attr, f"function {v.scope.name} has no attribute `{attr}` bound in the project",
                    f"look for an assignment to `{v.scope.name}.{attr}`, or a decorator that replaces {v.scope.name}")

    def class_member(self, cls: Scope, attr: str, lead: Lead, instance: bool, after: Optional[Scope]) -> List[Lead]:
        mro = self.mro(cls)
        start = next((i + 1 for i, e in enumerate(mro) if isinstance(e, ClassV) and e.scope is after), 0)
        order = " -> ".join(entry_name(e) for e in mro)
        hits: List[Tuple[object, Sequence[Binding]]] = []
        for entry in mro[start:]:
            if isinstance(entry, ClassV):
                found = list(own(entry.scope, attr)[0].live)
                if instance:
                    found += entry.scope.instance_attrs.get(attr, [])
                if found:
                    hits.append((entry, found))
            elif isinstance(entry, BuiltinV):
                if hasattr(getattr(builtins, entry.name, object), attr):
                    hits.append((entry, ()))
                    break
            else:
                hits.append((entry, ()))
                break
        if not hits:
            return self.missing_member(cls, attr, lead, mro, order)
        out: List[Lead] = []
        first_entry, first = hits[0]
        for entry, found in hits:
            shadowed = ""
            if entry is not first_entry:
                where = f" at {first[0].source.rel}:L{first[0].line}" if first else ""
                shadowed = f"overridden by {entry_name(first_entry)}.{attr}{where}, earlier in the MRO of {cls.name}"
            for l in self.entry_member(entry, found, attr, cls, order, lead):
                out.append(replace(l, shadowed=shadowed) if shadowed else l)
        return out

    def entry_member(self, entry: object, found: Sequence[Binding], attr: str, cls: Scope, order: str, lead: Lead) -> List[Lead]:
        if isinstance(entry, BuiltinV):
            return [lead.to(BuiltinV(f"{entry.name}.{attr}"))]
        if isinstance(entry, ExternalV):
            return [lead.to(ExternalV(f"{entry.name}.{attr}", entry.what or f"not bound in the project classes of the MRO ({order})",
                                      entry.next))]
        if isinstance(entry, StopV):
            return [lead.to(entry)]
        assert isinstance(entry, ClassV)
        note = f"inherited from {entry.scope.name} (MRO: {order})" if entry.scope is not cls else ""
        out: List[Lead] = []
        for b in found:
            if b.kind == "attr":
                l, ok = self.extend(lead, self.bstep(b, note or f"set on {cls.name} instances in {b.home.name}"), id(b))
                out.append(l.to(VarV(b)) if ok else l)
            else:
                out += self.follow(b, lead, note)
        return out

    def missing_member(self, cls: Scope, attr: str, lead: Lead, mro: Sequence[object], order: str) -> List[Lead]:
        for entry in mro:
            if isinstance(entry, StopV):
                return stop(lead, entry.cause, attr, f"`{attr}` is not bound in the project classes of {cls.name}'s MRO, "
                            f"and a base could not be resolved: {entry.why}", entry.next)
        for entry in mro:
            if isinstance(entry, ClassV):
                for hook in ("__getattr__", "__getattribute__"):
                    found = own(entry.scope, hook)[0].live
                    if found:
                        return stop(lead, "reflection", attr, f"`{attr}` is not bound in {cls.name} or its bases (MRO: {order}); "
                                    f"{entry.scope.name}.{hook} supplies missing attributes",
                                    f"read {found[0].source.rel}:L{found[0].line}")
        return stop(lead, "missing", attr, f"`{attr}` is not bound in {cls.name} or its bases (MRO: {order})",
                    f"look for `.{attr} =` or setattr on these objects outside the class bodies and methods")

    # --- MRO -----------------------------------------------------------

    def mro(self, cls: Scope) -> Tuple[object, ...]:
        """C3 linearization over the project classes; a base outside the project
        ends the part of the order the tracer can see."""
        key = id(cls)
        if key in self._mro:
            return self._mro[key]
        self._mro[key] = (ClassV(cls),)
        bases: List[object] = []
        for expr in cls.node.bases if isinstance(cls.node, ast.ClassDef) else []:
            if isinstance(expr, ast.Subscript):
                expr = expr.value
            for l in self.value(expr, cls.parent or cls, START):
                v = l.val
                if l.shadowed:
                    continue
                if isinstance(v, ClassV):
                    bases.append(v)
                elif isinstance(v, ExternalV) and v.name not in IGNORED_BASES:
                    bases.append(v)
                elif isinstance(v, BuiltinV) and v.name != "object":
                    bases.append(v)
                elif isinstance(v, StopV):
                    bases.append(v)
                break
        chains = [list(self.mro(b.scope)) if isinstance(b, ClassV) else [b] for b in bases]
        merged = c3_merge(chains + [list(bases)])
        result = (ClassV(cls),) + tuple(merged if merged is not None else dfs_order(chains))
        self._mro[key] = result
        return result


@dataclass(frozen=True)
class Exports:
    """The names ``from module import *`` binds; ``complete`` when it can bind no
    other name."""

    names: FrozenSet[str]
    complete: bool


def declared_exports(module: Scope) -> Optional[Exports]:
    """The names ``module``'s ``__all__`` lists, or None when it binds none.
    Only literal lists of strings, never changed after assignment, are complete;
    a changed ``__all__`` lists every name spelled in its assignments and changes."""
    bindings = module.bindings.get("__all__", []) + module.extra.get("__all__", [])
    if not bindings:
        return None
    live = own(module, "__all__")[0].live
    changes = list(all_changes(module))
    names = {n for b in (bindings if changes else live) for n in spelled_names(b.value)}
    names |= {n for added in changes for n in spelled_names(added)}
    complete = not changes and all(b.kind == "assign" and is_name_list(b.value) for b in live)
    return Exports(frozenset(names), complete)


def is_name_list(expr: Optional[ast.expr]) -> bool:
    return isinstance(expr, (ast.List, ast.Tuple)) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str) for e in expr.elts)


def all_changes(module: Scope) -> Iterator[Optional[ast.expr]]:
    """Each change to ``__all__`` in ``module`` past its assignments, with the
    expression of the names it adds (None when it adds none)."""
    def is_all(e: ast.AST) -> bool:
        return isinstance(e, ast.Name) and e.id == "__all__"

    for node in ast.walk(module.node):
        if isinstance(node, ast.AugAssign) and is_all(node.target):
            yield node.value
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and is_all(node.func.value):
            adds = node.func.attr in ("append", "extend", "insert")
            yield ast.Tuple(elts=list(node.args), ctx=ast.Load()) if adds else None
        elif isinstance(node, ast.Subscript) and not isinstance(node.ctx, ast.Load) and is_all(node.value):
            yield None


def spelled_names(expr: Optional[ast.expr]) -> Set[str]:
    """String constants of ``expr`` taken as names: itself, the items of a list,
    tuple or set, and both sides of ``+``."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return {expr.value}
    if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
        return {n for e in expr.elts for n in spelled_names(e)}
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return spelled_names(expr.left) | spelled_names(expr.right)
    return set()


def c3_merge(seqs: List[List[object]]) -> Optional[List[object]]:
    seqs = [list(s) for s in seqs if s]
    out: List[object] = []
    while seqs:
        head = next((s[0] for s in seqs if not any(s[0] in t[1:] for t in seqs)), None)
        if head is None:
            return None
        out.append(head)
        seqs = [[x for x in s if x != head] for s in seqs]
        seqs = [s for s in seqs if s]
    return out


def dfs_order(chains: List[List[object]]) -> List[object]:
    out: List[object] = []
    for chain in chains:
        out += [e for e in chain if e not in out]
    return out


def entry_name(entry: object) -> str:
    if isinstance(entry, ClassV):
        return entry.scope.name
    if isinstance(entry, (BuiltinV, ExternalV)):
        return entry.name
    return "<unresolved base>"


def tail_name(node: ast.AST) -> str:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def subscript_args(node: ast.Subscript) -> List[ast.expr]:
    # Python 3.8 wraps a plain subscript in ast.Index, the one 3.8 slice kind with `value`.
    inner: ast.expr = getattr(node.slice, "value", node.slice) if sys.version_info < (3, 9) else node.slice
    return list(inner.elts) if isinstance(inner, ast.Tuple) else [inner]


def literal_type(expr: ast.expr) -> str:
    if isinstance(expr, ast.Constant):
        return "None" if expr.value is None else type(expr.value).__name__
    names: Dict[Type[ast.expr], str] = {ast.JoinedStr: "str", ast.List: "list", ast.ListComp: "list", ast.Dict: "dict",
             ast.DictComp: "dict", ast.Set: "set", ast.SetComp: "set", ast.Tuple: "tuple"}
    return names.get(type(expr), "")


def own_nodes(func: ast.AST) -> Iterator[ast.AST]:
    """Nodes of a function body outside nested functions, classes and lambdas."""
    stack = list(ast.iter_child_nodes(func))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))


def returns_self(func: Scope) -> bool:
    first = func.first_param()
    if first is None:
        return False
    returns = [r for r in own_nodes(func.node) if isinstance(r, ast.Return)]
    return bool(returns) and all(isinstance(r.value, ast.Name) and r.value.id == first.arg for r in returns)


def decorated_with(func: Scope, names: Sequence[str]) -> bool:
    return any(tail_name(d.func if isinstance(d, ast.Call) else d) in names
               for d in func.decorators)


def qualname(scope: Scope, project: Project) -> str:
    parts: List[str] = []
    s: Optional[Scope] = scope
    while s is not None and s.kind != "module":
        parts.append(s.name)
        s = s.parent
    module = project.module_name(scope.source.path)
    return ".".join([module] + parts[::-1]) if module else ".".join(parts[::-1])


def to_candidate(lead: Lead, project: Project) -> Candidate:
    v = lead.val
    if isinstance(v, InstV):
        v = v.of
    if isinstance(v, StopV):
        return Candidate(lead.steps, End("stopped", v.name, v.cause, v.why, v.next), lead.shadowed)
    if isinstance(v, BuiltinV):
        return Candidate(lead.steps, End("builtin", v.name), lead.shadowed)
    if isinstance(v, ModAttrV):
        return Candidate(lead.steps, End("builtin", f"{v.name} (module attribute set by the import system)"),
                         lead.shadowed)
    if isinstance(v, ExternalV):
        return Candidate(lead.steps, End("external", v.name, "", v.what, v.next), lead.shadowed)
    if isinstance(v, ModuleV):
        name = v.ref.name
    elif isinstance(v, (ClassV, FuncV)):
        name = qualname(v.scope, project)
    else:
        b = v.binding
        name = f"{qualname(b.scope, project)}.{b.name}" if b.scope.kind != "module" else f"{project.module_name(b.source.path)}.{b.name}"
    return Candidate(lead.steps, End("defined", name), lead.shadowed)
