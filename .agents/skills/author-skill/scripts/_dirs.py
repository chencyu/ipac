"""Directories built aside in a scratch space and put in place by one rename.

A directory at its final name is therefore always complete: a run killed
mid-build leaves only a `tmp-*` directory behind, which `purge_stale` removes,
and two runs building the same directory at once publish one and discard the other.
"""

from __future__ import annotations

import os
import secrets
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

TEMP_PREFIX = "tmp-"
# Longer than any build may take, so a directory this old has no live builder.
STALE_AFTER_S = 3600


def remove_tree(path: Path) -> None:
    """Remove `path` and everything under it, skipping what cannot be removed."""

    # Git marks its object files read-only, and Windows refuses to delete read-only files.
    def retry_writable(func: Callable[[str], object], failed: str, _error: object) -> None:
        try:
            os.chmod(failed, stat.S_IWRITE)
            func(failed)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry_writable)
    else:
        shutil.rmtree(path, onerror=retry_writable)


def build_dir(scratch: Path, purpose: str) -> Path:
    """Create an empty directory in `scratch` to build something in before publishing it."""
    scratch.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{TEMP_PREFIX}{purpose}-", dir=scratch))


def publish(built: Path, final: Path) -> bool:
    """Rename `built` to `final` unless `final` is already there; return whether it was placed.

    When it was not, `built` is removed: another run placed `final` first.
    """
    try:
        os.rename(built, final)
        return True
    except OSError:
        remove_tree(built)
        return False


def replace(built: Path, final: Path, scratch: Path) -> bool:
    """Put `built` at `final`, discarding what was there; return whether it was placed.

    When it cannot be placed, `final` keeps whatever it held: its old content,
    or another run's build that was placed first.
    """
    aside = _aside_name(scratch)
    try:
        os.rename(final, aside)
    except FileNotFoundError:
        pass
    except OSError:
        # A process holds a file in `final` open (Windows refuses the rename then); it stays as it is.
        remove_tree(built)
        return False
    placed = publish(built, final)
    if aside.exists() and not placed and not os.path.lexists(final):
        os.rename(aside, final)
    elif aside.exists():
        remove_tree(aside)
    return placed


def discard(path: Path, scratch: Path) -> None:
    """Remove `path`, first renaming it aside so its name never denotes a half-removed directory."""
    aside = _aside_name(scratch)
    try:
        os.rename(path, aside)
    except OSError:
        return
    remove_tree(aside)


def purge_stale(scratch: Path) -> None:
    """Remove the builds and discards of runs that were killed before cleaning up."""
    cutoff = time.time() - STALE_AFTER_S
    for leftover in scratch.glob(TEMP_PREFIX + "*"):
        try:
            stale = leftover.stat().st_mtime < cutoff
        except OSError:
            continue
        if stale:
            remove_tree(leftover)


def _aside_name(scratch: Path) -> Path:
    scratch.mkdir(parents=True, exist_ok=True)
    return scratch / f"{TEMP_PREFIX}old-{secrets.token_hex(6)}"
