"""What calls outside the project do beyond the program's own memory.

The side-effect group asks this of every call that ends outside the project.
A module whose every callable touches the outside world is classified whole;
a module that mixes such callables with pure ones is classified callable by
callable, and a callable it does not list stays unclassified, so the caller
falls back to judging it by name with a "may".
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, Optional

from ..model import End

NETWORK = "performs network I/O"
FILE_SYSTEM = "touches the file system"
FILE_OBJECT = "reads or writes through the file object passed to it"
PROCESS = "runs or signals another process"
IN_MEMORY = ""
THREAD_SYNC = "thread synchronisation, not I/O"
PROCESS_SYNC = "synchronisation between processes, not file or network I/O"
LOG = "emits a log record, which the configured handlers write out"

WHOLE: Dict[str, str] = {
    "shutil": FILE_SYSTEM,
    "glob": "reads the file system (lists matching paths)",
    "fileinput": "reads files",
    "subprocess": "runs a child process",
    "socket": NETWORK,
    "select": "waits on file descriptors",
    "selectors": "waits on file descriptors",
    "http.client": NETWORK,
    "urllib.request": NETWORK,
    "smtplib": NETWORK,
    "ftplib": NETWORK,
    "poplib": NETWORK,
    "imaplib": NETWORK,
    "requests": NETWORK,
    "httpx": NETWORK,
    "urllib3": NETWORK,
    "aiohttp": NETWORK,
}


def _same(effect: str, names: Iterable[str]) -> Dict[str, str]:
    return {n: effect for n in names}


SERIALISERS = {**_same(FILE_OBJECT, ("dump", "load")), **_same(IN_MEMORY, ("dumps", "loads"))}

BY_NAME: Dict[str, Dict[str, str]] = {
    "os": {
        **_same(FILE_SYSTEM, (
            "remove", "unlink", "rename", "renames", "replace", "mkdir", "makedirs", "rmdir", "removedirs",
            "listdir", "scandir", "walk", "stat", "lstat", "chmod", "chown", "open", "read", "write", "close",
            "fsync", "truncate", "symlink", "link", "readlink", "utime", "access", "chdir",
            "exists", "lexists", "isfile", "isdir", "islink", "ismount", "getsize", "getmtime", "getatime",
            "getctime", "samefile", "realpath")),
        **_same(PROCESS, ("system", "popen", "startfile", "kill", "killpg", "fork", "execv", "execve", "execvp",
                          "execvpe", "execl", "execle", "execlp", "execlpe", "spawnv", "spawnl", "waitpid")),
        "getcwd": "reads the process's working directory",
        "getenv": "reads the process environment",
        "putenv": "changes the process environment",
        "urandom": "reads the operating system's random source",
        **_same(IN_MEMORY, ("join", "basename", "dirname", "split", "splitext", "splitdrive", "normpath",
                            "normcase", "isabs", "commonpath", "commonprefix", "fspath", "fsencode", "fsdecode",
                            "getpid", "cpu_count")),
    },
    "pathlib": {
        **_same(FILE_SYSTEM, (
            "open", "read_text", "read_bytes", "write_text", "write_bytes", "exists", "is_file", "is_dir",
            "is_symlink", "mkdir", "rmdir", "unlink", "rename", "replace", "touch", "iterdir", "glob", "rglob",
            "stat", "lstat", "chmod", "resolve", "samefile", "symlink_to", "readlink", "owner", "group",
            "cwd", "home", "expanduser")),
        **_same(IN_MEMORY, ("Path", "PurePath", "PurePosixPath", "PureWindowsPath", "PosixPath", "WindowsPath",
                            "joinpath", "with_name", "with_suffix", "with_stem", "relative_to", "as_posix",
                            "as_uri", "is_absolute", "match", "is_relative_to")),
    },
    "io": {
        **_same("opens a file", ("open", "open_code", "FileIO")),
        **_same(IN_MEMORY, ("StringIO", "BytesIO")),
    },
    "tempfile": {
        **_same("creates a temporary file or directory on disk",
                ("NamedTemporaryFile", "TemporaryFile", "TemporaryDirectory", "mkstemp", "mkdtemp")),
        "SpooledTemporaryFile": "keeps data in memory until it grows past max_size, then writes it to disk",
    },
    "json": SERIALISERS,
    "pickle": SERIALISERS,
    "marshal": SERIALISERS,
    "csv": _same(FILE_OBJECT, ("reader", "writer", "DictReader", "DictWriter")),
    "sys": {
        "stdout": "writes to standard output",
        "stderr": "writes to standard error",
        "stdin": "reads standard input",
        **_same(IN_MEMORY, ("getsizeof", "getrecursionlimit", "getrefcount", "intern", "exc_info")),
    },
    "sqlite3": {"connect": "opens a database file"},
    "threading": {
        **_same(THREAD_SYNC, ("Lock", "RLock", "Semaphore", "BoundedSemaphore", "Event", "Condition", "Barrier",
                              "release", "notify", "notify_all", "set", "clear", "is_set", "locked")),
        **_same("may block until another thread releases or signals it; " + THREAD_SYNC,
                ("acquire", "wait", "wait_for")),
        "Thread": "creates a thread, which runs nothing until start(); not I/O",
        "start": "starts running the thread's target concurrently; not I/O",
        "join": "waits for the thread to finish; " + THREAD_SYNC,
        "Timer": "runs a function on another thread after a delay; not I/O",
        **_same(IN_MEMORY, ("current_thread", "get_ident", "main_thread", "active_count", "local")),
    },
    "multiprocessing": {
        **_same(PROCESS_SYNC, ("Lock", "RLock", "Semaphore", "BoundedSemaphore", "Event", "Condition", "Barrier",
                               "acquire", "release", "wait")),
        **_same("passes data to another process through a pipe", ("Queue", "SimpleQueue", "JoinableQueue", "Pipe")),
        **_same("runs child processes", ("Process", "Pool")),
        "cpu_count": IN_MEMORY,
    },
    "logging": {
        **_same(LOG, ("debug", "info", "warning", "warn", "error", "exception", "critical", "log")),
        "basicConfig": "configures the root logger's handlers (may open a log file)",
        **_same(IN_MEMORY, ("getLogger", "Formatter")),
        "FileHandler": "opens a log file",
    },
    "time": {
        "sleep": "blocks the thread for a time; not I/O",
        **_same(IN_MEMORY, ("time", "monotonic", "perf_counter", "process_time", "time_ns", "monotonic_ns",
                            "perf_counter_ns", "gmtime", "localtime", "strftime", "strptime", "mktime")),
    },
    "asyncio": {
        "sleep": "suspends the coroutine for a time; not I/O",
        "open_connection": NETWORK,
        "start_server": NETWORK,
        **_same(PROCESS, ("create_subprocess_exec", "create_subprocess_shell")),
        **_same("synchronises coroutines; not I/O", ("Lock", "Event", "Semaphore", "BoundedSemaphore",
                                                    "Condition", "Queue")),
    },
}

BUILTINS: Dict[str, str] = {
    "print": "writes to standard output, or to the file passed as file=",
    "input": "reads standard input",
    "open": "opens a file",
    "breakpoint": "enters the debugger",
}


@dataclass(frozen=True)
class Known:
    """What a call does outside the program, as the tables state it.
    ``effect`` is empty when the tables know the call has no such effect."""

    effect: str
    basis: str


def known_effect(end: End) -> Optional[Known]:
    """What the tables say of the builtin or external callable ``end`` names;
    None when they do not cover it."""
    if end.kind == "builtin":
        name = end.name.split(" ")[0]
        return Known(BUILTINS.get(name, ""), f"builtin `{name}`")
    if end.kind != "external":
        return None
    parts = end.name.replace("(...)", "").split(".")
    for n in range(len(parts), 0, -1):
        module = ".".join(parts[:n])
        if module in WHOLE:
            return Known(WHOLE[module], f"table entry for module {module}: every callable of it does this")
        table = BY_NAME.get(module)
        if table is not None:
            # The innermost listed part decides: `Lock(...).acquire` blocks, `StringIO(...).write` stays in memory.
            part = next((p for p in reversed(parts[n:]) if p in table), None)
            return Known(table[part], f"table entry for `{part}` in module {module}") if part is not None else None
    return None
