"""Files of a Python project: their text, syntax trees and module names."""
from __future__ import annotations

import ast
import io
import os
import sys
import sysconfig
import tokenize
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

from ..lines import split_lines
from ..model import ParseError

CODE_WIDTH = 120


@dataclass(eq=False)
class Source:
    path: Path
    rel: str
    text: str
    lines: Tuple[str, ...]
    tree: Optional[ast.Module]
    error: Optional[ParseError]

    def code(self, line: int) -> str:
        text = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        return text if len(text) <= CODE_WIDTH else text[: CODE_WIDTH - 3] + "..."

    def segment(self, node: ast.AST) -> str:
        """Source text of ``node`` on one line."""
        seg = ast.get_source_segment(self.text, node) or ""
        return " ".join(seg.split())


@dataclass(frozen=True)
class ModuleRef:
    """A module found under the root. ``file`` is None for a namespace package."""

    name: str
    file: Optional[Path]
    is_package: bool
    beside_importer: bool = False


def read_source(path: Path, rel: str) -> Source:
    data = path.read_bytes()
    try:
        encoding = tokenize.detect_encoding(io.BytesIO(data).readline)[0]
    except SyntaxError:
        encoding = "utf-8"
    text = data.decode(encoding, "replace")
    lines = split_lines(text, "python")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text, str(path))
    except SyntaxError as exc:
        message = f"{exc.msg} (parsed by Python {sys.version_info[0]}.{sys.version_info[1]})"
        return Source(path, rel, text, lines, None, ParseError(exc.lineno or 0, exc.offset or 0, message))
    return Source(path, rel, text, lines, tree, None)


class Project:
    """The root, its import bases, and a cache of the sources read so far.

    Every path it handles is spelled under the root, as joined from it, and is
    never resolved: a module reached through a symlink or junction inside the
    root keeps that in-root path, wherever its real file lies.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        src = root / "src"
        self.bases: Tuple[Path, ...] = (root, src) if src.is_dir() else (root,)
        self._sources: Dict[Path, Source] = {}

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def source(self, path: Path) -> Source:
        path = Path(os.path.abspath(path))
        if path not in self._sources:
            self._sources[path] = read_source(path, self.rel(path))
        return self._sources[path]

    def module_name(self, path: Path) -> str:
        base = max((b for b in self.bases if _within(path, b)), key=lambda b: len(b.parts))
        parts = list(path.relative_to(base).with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts.pop()
        return ".".join(parts)

    def package_of(self, source: Source) -> str:
        name = self.module_name(source.path)
        return name if source.path.stem == "__init__" else name.rpartition(".")[0]

    def absolute(self, module: str, level: int, importer: Source) -> str:
        if not level:
            return module
        parts = self.package_of(importer).split(".") if self.package_of(importer) else []
        parts = parts[: len(parts) - (level - 1)] if level > 1 else parts
        return ".".join(p for p in (*parts, *module.split(".")) if p)

    def find(self, module: str, importer: Optional[Source] = None) -> Optional[ModuleRef]:
        """Locate ``module`` as Python's path finder would under the root's bases.

        A module beside the importer is found last: it resolves that way only
        when the importer runs as a script, its directory then being sys.path[0].
        """
        parts = module.split(".")
        namespace = None
        for base in self.bases:
            found = _probe(base, parts, module)
            if found and found.file:
                return found
            namespace = namespace or found
        if namespace:
            return namespace
        if importer is not None and importer.path.parent not in self.bases:
            found = _probe(importer.path.parent, parts, module)
            if found and found.file:
                return ModuleRef(found.name, found.file, found.is_package, beside_importer=True)
        return None


def _within(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
    except ValueError:
        return False
    return True


def _probe(base: Path, parts: Sequence[str], module: str) -> Optional[ModuleRef]:
    directory = base.joinpath(*parts)
    for init in ("__init__.py", "__init__.pyi"):
        if (directory / init).is_file():
            return ModuleRef(module, directory / init, True)
    for suffix in (".py", ".pyi"):
        f = directory.with_name(directory.name + suffix)
        if f.is_file():
            return ModuleRef(module, f, False)
    return ModuleRef(module, None, True) if directory.is_dir() else None


def describe_external(module: str) -> Tuple[str, str]:
    """What ``module`` is to this interpreter, and the move to read it.

    Locating the top-level package with ``find_spec`` executes none of its code.
    """
    top = module.split(".")[0]
    if top in sys.builtin_module_names:
        return "built into Python", ""
    try:
        import importlib.util

        spec = importlib.util.find_spec(top)
    except (ImportError, ValueError):
        spec = None
    if spec is None:
        return (
            "not under the root and not importable by this Python",
            "if it is project code, run again with --project-root set to a directory holding both files",
        )
    origin = spec.origin or (list(spec.submodule_search_locations or [""])[0])
    paths = sysconfig.get_paths()
    stdlib = {os.path.normcase(paths[k]) for k in ("stdlib", "platstdlib") if k in paths}
    normal = os.path.normcase(origin or "")
    if origin in ("built-in", "frozen") or (
        any(normal.startswith(s) for s in stdlib) and "site-packages" not in normal
    ):
        return "standard library", ""
    return "installed third-party package", f"read {origin}"
