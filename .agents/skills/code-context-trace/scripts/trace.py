"""Trace where the names and calls in a range of Python or Rust code lead.

Usage: python trace.py <file> <range> [--lang python|rust] [--json] [--project-root DIR]

Exit status: 0 report printed; 1 the file does not parse (the report says
where); 2 bad input, explained on one line; 3 the environment failed (Rust
toolchain missing, build or backend failure).
"""
from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, NoReturn, Optional, Sequence, Tuple

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

from ctt.lines import split_lines  # noqa: E402
from ctt.model import Analysis, ContractError, Report, analysis_from_json, to_json  # noqa: E402
from ctt.render import render  # noqa: E402

RANGE = re.compile(r"^[Ll]?(\d+)(?:[-:][Ll]?(\d+))?$")
RANGE_FORMS = "L10, 10, 10-25, L10-L25 or 10:25 (1-based line numbers)"
EXTENSIONS = {".py": "python", ".pyi": "python", ".pyw": "python", ".rs": "rust"}
PYTHON_MARKERS = ("pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "requirements.txt", ".git", ".hg")
USAGE = "trace.py <file> <range> [--lang python|rust] [--json] [--project-root DIR]"
CRATE = SCRIPTS / "rust_tracer"
BINARY = CRATE / "target" / "release" / ("rust_tracer.exe" if os.name == "nt" else "rust_tracer")


class Failure(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise Failure(2, f"{message}; usage: {USAGE}")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    p = Parser(prog="trace.py", description="Trace origins, callees and implicit context of a line range.")
    p.add_argument("file", help="a Python (.py .pyi .pyw) or Rust (.rs) file")
    p.add_argument("range", help=f"lines to trace: {RANGE_FORMS}")
    p.add_argument("--lang", choices=("python", "rust"), help="language, overriding detection")
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    p.add_argument("--project-root", metavar="DIR", help="resolve within DIR instead of the detected root")
    return p.parse_args(argv)


def parse_range(text: str) -> Tuple[int, int, List[str]]:
    m = RANGE.match(text.strip())
    if not m:
        raise Failure(2, f"malformed range {text!r}; accepted: {RANGE_FORMS}")
    start = int(m.group(1))
    end = int(m.group(2) or start)
    if start < 1 or end < 1:
        raise Failure(2, f"line 0 in range {text!r}; line numbers start at 1; accepted: {RANGE_FORMS}")
    notes: List[str] = []
    if end < start:
        notes.append(f"range {text} is reversed; traced as L{end}-L{start}")
        start, end = end, start
    return start, end, notes


def detect_language(path: Path, override: Optional[str]) -> str:
    if override:
        return override
    if path.suffix.lower() in EXTENSIONS:
        return EXTENSIONS[path.suffix.lower()]
    with path.open("rb") as f:
        first = f.readline(200)
    if first.startswith(b"#!") and b"python" in first:
        return "python"
    raise Failure(2, f"cannot tell the language of {path.name}; accepted: .py .pyi .pyw .rs, a python shebang, "
                  "or --lang python|rust")


def detect_root(path: Path, language: str, override: Optional[str]) -> Path:
    if override:
        root = Path(os.path.abspath(override))
        if not root.is_dir():
            raise Failure(2, f"--project-root {override} is not a directory; accepted: a directory holding the file")
        if root not in path.parents:
            raise Failure(2, f"--project-root {root} does not contain {path}; accepted: a directory holding the file")
        return root
    if language == "rust":
        found = [d for d in path.parents if (d / "Cargo.toml").is_file()]
        return found[-1] if found else path.parent
    return next((d for d in path.parents if any((d / m).exists() for m in PYTHON_MARKERS)), path.parent)


def clamp(start: int, end: int, count: int, path: Path) -> Tuple[int, List[str]]:
    if start > count:
        raise Failure(2, f"range starts at L{start} but {path.name} has {count} lines; accepted: lines 1-{count}")
    if end > count:
        return count, [f"range end L{end} is past the end of the file; clamped to L{count}"]
    return end, []


def analyse(language: str, path: Path, root: Path, start: int, end: int) -> Analysis:
    if language == "python":
        from ctt.pyback.analyze import analyse_range

        return analyse_range(path, root, start, end)
    return run_rust(path, root, start, end)


# --- Rust backend --------------------------------------------------------


def stale() -> bool:
    if not BINARY.is_file():
        return True
    built = BINARY.stat().st_mtime
    sources = [CRATE / "Cargo.toml", CRATE / "Cargo.lock", *(CRATE / "src").rglob("*")]
    return any(p.is_file() and p.stat().st_mtime > built for p in sources)


def build_rust() -> None:
    if not (CRATE / "Cargo.toml").is_file():
        raise Failure(3, f"the Rust tracer crate is missing: no Cargo.toml in {CRATE}")
    cargo = shutil.which("cargo")
    if cargo is None:
        if BINARY.is_file():
            print(f"trace.py: cargo not found; using the existing, older build at {BINARY}", file=sys.stderr)
            return
        raise Failure(3, "the Rust tracer needs building and cargo is not on PATH; install Rust 1.70 or newer "
                      "from https://rustup.rs, then run again")
    print(f"trace.py: building the Rust tracer (one-time: cargo build --release in {CRATE})...", file=sys.stderr)
    sys.stderr.flush()
    done = subprocess.run([cargo, "build", "--release"], cwd=str(CRATE), stdout=sys.stderr, stderr=sys.stderr)
    if done.returncode != 0:
        raise Failure(3, f"cargo build failed (exit {done.returncode}); its output is above")


def run_rust(path: Path, root: Path, start: int, end: int) -> Analysis:
    """The Rust backend's analysis, under the contract stated in ``ctt/model.py``."""
    if stale():
        build_rust()
    done = subprocess.run([str(BINARY), str(path), str(start), str(end), str(root)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    stderr = done.stderr.decode("utf-8", "replace").strip()
    if done.returncode != 0:
        raise Failure(3, f"the Rust tracer failed (exit {done.returncode}): {stderr or 'no message'}")
    try:
        return analysis_from_json(done.stdout.decode("utf-8", "replace"))
    except ContractError as exc:
        raise Failure(3, f"the Rust tracer's output breaks the contract in ctt/model.py at {exc}") from exc


# --- entry ---------------------------------------------------------------


def run(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    path = Path(args.file)
    if not path.is_file():
        raise Failure(2, f"no such file: {args.file}; accepted: a path to a .py, .pyi, .pyw or .rs file")
    path = Path(os.path.abspath(path))
    start, end, notes = parse_range(args.range)
    language = detect_language(path, args.lang)
    root = detect_root(path, language, args.project_root)
    count = len(split_lines(path.read_bytes().decode("utf-8", "replace"), language))
    end, clamped = clamp(start, end, count, path)
    analysis = analyse(language, path, root, start, end)
    report = Report(language, path.relative_to(root).as_posix(), str(root), start, end, analysis, tuple(notes + clamped))
    print(to_json(report) if args.json else render(report), end="" if not args.json else "\n")
    return 1 if analysis.parse_error is not None else 0


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 10000))
    try:
        return run(sys.argv[1:])
    except Failure as exc:
        print(f"trace.py: {exc}", file=sys.stderr)
        return exc.status


if __name__ == "__main__":
    sys.exit(main())
