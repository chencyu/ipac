#!/usr/bin/env python3
"""Keep references/agentskills/ a current clone of the Agent Skills spec.

The agent starts this in the background when author-skill loads and never
reads its result, so it exits 0 whatever happens and never waits on a prompt.
It prints one line saying what it did, for a person who runs it by hand.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

# The scripts live inside a skill; compiled caches beside them would show up as the skill's files.
sys.dont_write_bytecode = True

import _dirs  # noqa: E402
from _home import CLONE, SCRATCH, SPEC_URL  # noqa: E402

# A clone takes seconds; this only stops a connection that hangs without failing.
GIT_TIMEOUT_S = 600


def sync(clone: Path, url: str, scratch: Path, git: str | None) -> str:
    """Bring `clone` to the current HEAD of `url`; return what was done, in one line.

    A sound clone is updated in place. Otherwise, or when the update fails, a
    fresh clone is built in `scratch` and replaces it; when that fails too,
    `clone` stays as it was.
    """
    if git is None:
        return f"git is not on PATH; {clone} left as it was"
    _dirs.purge_stale(scratch)
    if _is_sound(git, clone, url) and _update(git, clone).returncode == 0:
        return f"{clone} updated to {_head(git, clone)}"
    built = _dirs.build_dir(scratch, "clone")
    cloned = _run_git(git, "clone", "--quiet", "--depth", "1", url, str(built))
    if cloned.returncode != 0:
        _dirs.remove_tree(built)
        return f"could not clone {url} ({_last_line(cloned.stderr)}); {clone} left as it was"
    if not _dirs.replace(built, clone, scratch):
        return f"{clone} is in use by another process; left as it was"
    return f"{clone} cloned afresh at {_head(git, clone)}"


def _is_sound(git: str, clone: Path, url: str) -> bool:
    if not (clone / ".git").is_dir():
        return False
    head = _run_git(git, *_inside(clone), "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    origin = _run_git(git, *_inside(clone), "config", "--get", "remote.origin.url")
    return head.returncode == 0 and origin.stdout.strip() == url


def _update(git: str, clone: Path) -> subprocess.CompletedProcess[str]:
    fetched = _run_git(git, *_inside(clone), "fetch", "--quiet", "--depth", "1", "origin", "HEAD")
    if fetched.returncode != 0:
        return fetched
    return _run_git(git, *_inside(clone), "reset", "--quiet", "--hard", "FETCH_HEAD")


def _head(git: str, clone: Path) -> str:
    return _run_git(git, *_inside(clone), "rev-parse", "--short", "HEAD").stdout.strip()


def _inside(clone: Path) -> list[str]:
    # Naming the repository explicitly keeps git from walking up into the enclosing
    # ipac repository when `clone` has no .git of its own.
    return [f"--git-dir={clone / '.git'}", f"--work-tree={clone}"]


def _run_git(git: str, *args: str) -> subprocess.CompletedProcess[str]:
    command = [git, "-c", "credential.helper=", "-c", "core.askPass=", *args]
    try:
        return subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_quiet_git_env(),
            timeout=GIT_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(command, 1, "", f"timed out after {GIT_TIMEOUT_S} s")
    except OSError as error:
        return subprocess.CompletedProcess(command, 1, "", str(error))


def _quiet_git_env() -> dict[str, str]:
    env = {name: value for name, value in os.environ.items() if name not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GCM_INTERACTIVE="never",
        GIT_ASKPASS="",
        SSH_ASKPASS="",
        # An `insteadOf` rule may turn the https URL into ssh; BatchMode refuses host-key and passphrase prompts.
        GIT_SSH_COMMAND="ssh -o BatchMode=yes",
        GIT_HTTP_LOW_SPEED_LIMIT="1000",
        GIT_HTTP_LOW_SPEED_TIME="60",
    )
    return env


def _last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1].strip() if lines else "no message from git"


def main() -> int:
    try:
        outcome = sync(CLONE, SPEC_URL, SCRATCH, shutil.which("git"))
    except Exception as error:
        # Every change to the clone is a single rename, so it is never left half-replaced.
        outcome = f"sync stopped by {error!r}; {CLONE} holds its previous clone or a complete new one"
    try:
        print(outcome)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
