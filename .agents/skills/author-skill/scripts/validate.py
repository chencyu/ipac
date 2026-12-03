#!/usr/bin/env python3
"""Validate a skill: its frontmatter against the spec, its links and paths, and its length.

Usage: python validate.py <skill directory>

Prints one line per finding, each naming the file and line it concerns, then a
verdict. Exits 1 when a defect must be fixed, 0 otherwise, 2 on a bad argument.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

# The scripts live inside a skill; compiled caches beside them would show up as the skill's files.
sys.dont_write_bytecode = True

import _frontmatter  # noqa: E402
import _length
import _links
from _home import CLONE, SCRATCH
from _report import Finding, render

PAGE_CHECKS = (_links.check, _length.check)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a skill's frontmatter, links and paths, and length.")
    parser.add_argument("skill", type=Path, help="the skill's directory")
    root = parser.parse_args(argv).skill.resolve()
    if root.name == "SKILL.md":
        root = root.parent
    if not root.is_dir():
        parser.error(f"{root} is not a directory")
    pages = authored_markdown(root)
    findings: list[Finding] = _frontmatter.check(root, CLONE, SCRATCH)
    for page in pages:
        text = page.read_text(encoding="utf-8", errors="replace")
        findings += [finding for page_check in PAGE_CHECKS for finding in page_check(page, text, root)]
    report, status = render(root, findings, len(pages))
    print(report)
    return status


def authored_markdown(root: Path) -> list[Path]:
    """The skill's Markdown files that are its own: neither git-ignored nor inside a nested repository."""
    return sorted(path for path in _authored_files(root) if path.suffix in _links.MARKDOWN_SUFFIXES and path.is_file())


def _authored_files(root: Path) -> list[Path]:
    git = shutil.which("git")
    listed = _git_listing(git, root) if git else None
    if listed is not None:
        return listed
    # A nested repository, such as a clone, holds another project's files.
    files = []
    for directory, subdirectories, names in os.walk(root):
        subdirectories[:] = [name for name in subdirectories if not (Path(directory, name) / ".git").exists() and name != ".git"]
        files += [Path(directory, name) for name in names]
    return files


def _git_listing(git: str, root: Path) -> list[Path] | None:
    """The files git tracks or would track under `root`; None when git cannot tell them apart.

    It cannot outside a work tree, nor when the whole skill is ignored, where every file would count as ignored.
    """
    whole_skill_ignored = _git(git, root, "check-ignore", "--quiet", "--", str(root))
    if whole_skill_ignored.returncode != 1:
        return None
    listed = _git(git, root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed.returncode != 0:
        return None
    return [root / name for name in listed.stdout.decode("utf-8", "replace").split("\0") if name]


def _git(git: str, root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([git, "-C", str(root), *args], stdin=subprocess.DEVNULL, capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
