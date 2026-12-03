"""SKILL.md frontmatter checked against the spec by the clone's `skills-ref validate`.

skills-ref needs Python 3.11 or later with click and strictyaml, so it runs from
its own virtual environment in the scratch space, never from the interpreter
running this validator. That environment is named by a hash of skills-ref's
pyproject.toml: it is built once per version of its dependencies, and a
directory with that name is always a complete environment.
"""

from __future__ import annotations

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import _dirs
from _home import SYNC_SCRIPT
from _report import Finding, Kind

# Fields ipac sets on purpose that the spec does not list; references/frontmatter.md gives each one's use.
IPAC_FIELDS = ("user-invocable",)
MIN_PYTHON = (3, 11)
VENV_PREFIX = "skills-ref-"
VENV_PYTHON = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
INSTALL_TIMEOUT_S = 900
RUN_TIMEOUT_S = 120
_UNEXPECTED_FIELDS = re.compile(r"^Unexpected fields in frontmatter: (.+?)\. Only (.*)$", re.DOTALL)
_TOP_LEVEL_KEY = re.compile(r"^([A-Za-z0-9_-]+)\s*:")
_ERROR_ITEM = "  - "


@dataclass(frozen=True)
class Unavailable:
    """skills-ref cannot run here: why, and the one move that fixes it."""

    why: str
    fix: str



def check(skill_root: Path, clone: Path, scratch: Path) -> list[Finding]:
    skill_md = skill_root / "SKILL.md"
    python = prepare(clone, scratch)
    verdict = run(python, skill_root) if isinstance(python, Path) else python
    if isinstance(verdict, Unavailable):
        return [Finding(skill_md, 1, Kind.DEFECT, f"frontmatter not checked: {verdict.why}\nfix: {verdict.fix}")]
    return findings(skill_md, verdict)


def prepare(clone: Path, scratch: Path) -> Path | Unavailable:
    """Return the Python of a complete skills-ref environment, building it on first use."""
    project = clone / "skills-ref"
    try:
        manifest = (project / "pyproject.toml").read_bytes()
    except OSError:
        return Unavailable(
            f"{project} is absent: the spec clone is not synced",
            f"run `{_command([sys.executable, str(SYNC_SCRIPT)])}` (it prints why when it cannot clone), "
            "then run the validator again",
        )
    venv = scratch / (VENV_PREFIX + hashlib.sha256(manifest).hexdigest()[:12])
    python = venv.joinpath(*VENV_PYTHON)
    if python.is_file():
        return python
    built = _build(project, scratch)
    if isinstance(built, Unavailable):
        return built
    _dirs.publish(built, venv)
    for old in scratch.glob(VENV_PREFIX + "*"):
        if old != venv:
            _dirs.discard(old, scratch)
    return python


def run(python: Path, skill_root: Path) -> list[str] | Unavailable:
    """Return the errors skills-ref lists for the skill (none when valid), or why it gave no verdict."""
    command = [str(python), "-m", "skills_ref.cli", "validate", str(skill_root)]
    done = _run(command, RUN_TIMEOUT_S)
    if done.returncode == 0 and done.stdout.startswith("Valid skill"):
        return []
    lines = done.stderr.splitlines()
    if done.returncode != 1 or not lines or not lines[0].startswith("Validation failed for "):
        return Unavailable(
            f"`{_command(command)}` exited {done.returncode} without a verdict:\n{_tail(done)}",
            f"delete {python.parent.parent} so the next run rebuilds it, and run the validator again",
        )
    errors: list[str] = []
    for line in lines[1:]:
        if line.startswith(_ERROR_ITEM):
            errors.append(line[len(_ERROR_ITEM) :])
        elif errors:
            errors[-1] += "\n" + line
    return errors


def findings(skill_md: Path, errors: Sequence[str]) -> list[Finding]:
    """Place each skills-ref error at the frontmatter line it concerns, accepting ipac's own fields."""
    keys = _key_lines(skill_md)
    result = []
    for error in errors:
        unexpected = _UNEXPECTED_FIELDS.match(error)
        if not unexpected:
            result.append(Finding(skill_md, _line_of(error, keys), Kind.DEFECT, f"skills-ref: {error}"))
            continue
        allowed = ", ".join(re.findall(r"'([^']+)'", unexpected.group(2)))
        for field in unexpected.group(1).split(", "):
            if field in IPAC_FIELDS:
                message = f"`{field}` is not a spec field; ipac sets it on purpose, so it stands"
                result.append(Finding(skill_md, keys.get(field, 1), Kind.ACCEPTED, message))
            else:
                message = f"skills-ref: `{field}` is not a frontmatter field of the spec, which allows {allowed}"
                result.append(Finding(skill_md, keys.get(field, 1), Kind.DEFECT, message))
    return result


def _key_lines(skill_md: Path) -> dict[str, int]:
    try:
        lines = skill_md.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    if not lines or lines[0].strip() != "---":
        return {}
    keys: dict[str, int] = {}
    for number, line in enumerate(lines[1:], start=2):
        if line.strip() == "---":
            break
        key = _TOP_LEVEL_KEY.match(line)
        if key:
            keys.setdefault(key.group(1), number)
    return keys


def _line_of(error: str, keys: dict[str, int]) -> int:
    """The line of the field the error names first, or the frontmatter's opening line."""
    mentioned = []
    for key, line in keys.items():
        match = re.search(rf"(?<![\w-]){re.escape(key)}(?![\w-])", error, re.IGNORECASE)
        if match:
            mentioned.append((match.start(), line))
    return min(mentioned)[1] if mentioned else 1


def _build(project: Path, scratch: Path) -> Path | Unavailable:
    base = _find_python()
    if isinstance(base, Unavailable):
        return base
    _dirs.purge_stale(scratch)
    built = _dirs.build_dir(scratch, "venv")
    steps = (
        ([base, "-m", "venv", str(built)], f"make `{base} -m venv` work (on Debian and Ubuntu, install python3-venv)"),
        (
            [str(built.joinpath(*VENV_PYTHON)), "-m", "pip", "install", "--disable-pip-version-check", "--quiet", "-e", str(project)],
            "pip fetches click, strictyaml and hatchling from PyPI: restore access to it, then run the validator again",
        ),
    )
    for command, fix in steps:
        done = _run(command, INSTALL_TIMEOUT_S)
        if done.returncode != 0:
            _dirs.remove_tree(built)
            return Unavailable(f"building the skills-ref environment failed at `{_command(command)}`:\n{_tail(done)}", fix)
    return built


def _find_python() -> str | Unavailable:
    """Return the path of a Python new enough for skills-ref, trying this one first."""
    if sys.version_info >= MIN_PYTHON:
        return sys.executable
    launchers = [[name] for name in ("python3", "python") if shutil.which(name)]
    launchers += [["py", "-3"]] if shutil.which("py") else []
    seen = [f"{sys.executable} ({sys.version_info[0]}.{sys.version_info[1]})"]
    for launcher in launchers:
        done = _run(launcher + ["-c", "import sys; print(sys.version_info[0], sys.version_info[1], sys.executable)"], 30)
        fields = done.stdout.split(maxsplit=2) if done.returncode == 0 else []
        if len(fields) == 3 and (int(fields[0]), int(fields[1])) >= MIN_PYTHON:
            return fields[2].strip()
        seen.append(f"{' '.join(launcher)} ({'.'.join(fields[:2]) or 'did not run'})")
    return Unavailable(
        f"skills-ref needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or later; found {', '.join(seen)}",
        f"install Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or later as `python3` or `python` on PATH, then run the validator again",
    )


def _run(command: Sequence[str], timeout: int) -> subprocess.CompletedProcess[str]:
    # skills-ref reads SKILL.md in the locale's encoding unless UTF-8 mode is on.
    env = {name: value for name, value in os.environ.items() if name not in ("PYTHONHOME", "PYTHONPATH")}
    env["PYTHONUTF8"] = "1"
    try:
        return subprocess.run(
            list(command),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(list(command), -1, "", f"timed out after {timeout} s")
    except OSError as error:
        return subprocess.CompletedProcess(list(command), -1, "", str(error))


def _tail(done: subprocess.CompletedProcess[str], count: int = 8) -> str:
    lines = (done.stderr.strip() or done.stdout.strip() or "(no output)").splitlines()
    return "\n".join(lines[-count:])


def _command(parts: Sequence[str]) -> str:
    return subprocess.list2cmdline(list(parts)) if os.name == "nt" else shlex.join(parts)
