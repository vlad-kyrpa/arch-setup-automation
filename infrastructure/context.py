"""Run context: command execution, dry-run, change tracking and step results.

Every action that changes the system goes through ``Context.run`` (or a helper
built on it) so that dry-run, logging and the per-step status work uniformly.
Read-only inspection goes through ``Context.query``, which also runs in
dry-run mode so that the plan reflects the real state of the machine.
"""

import os
import shlex
import subprocess
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from typing import Callable

from .config import Config
from .errors import CommandError, SetupError, SkipStep
from .live_status_line import LiveStatusLine, format_duration
from .logger import log


class Status:
    OK = "ok"                      # already in the desired state
    CHANGED = "changed"            # something was changed
    WOULD_CHANGE = "would change"  # dry run: something would be changed
    SKIPPED = "skipped"            # cannot run here yet; retried next time
    FAILED = "failed"


@dataclass
class StepResult:
    name: str
    status: str
    duration: float
    note: str = ""


def execute(argv: list[str], *, cwd=None, env=None, check: bool = True,
            log_output: bool = True, interactive: bool = False) -> subprocess.CompletedProcess:
    """Run a command, streaming its combined output into the log at DEBUG
    level (visible on the console with --verbose). While it runs, a live
    status line shows its latest output. On failure the last lines
    are included in the raised CommandError."""
    command = shlex.join(argv)
    log.debug("$ %s", command)
    if interactive:
        proc = subprocess.run(argv, cwd=cwd, env=env)
        if check and proc.returncode != 0:
            raise CommandError(command, proc.returncode, [])
        return subprocess.CompletedProcess(argv, proc.returncode, "", "")

    lines: list[str] = []
    tail: deque[str] = deque(maxlen=30)
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace")
    except FileNotFoundError:
        raise CommandError(command, 127, [f"{argv[0]}: command not found"]) from None
    assert proc.stdout is not None
    with LiveStatusLine(f"running {command}") as status_line:
        for line in proc.stdout:
            line = line.rstrip("\n")
            lines.append(line)
            tail.append(line)
            if log_output:
                log.debug("  | %s", line)
                status_line.set_text(line)
        returncode = proc.wait()
    log.debug("  exit %d", returncode)
    if check and returncode != 0:
        raise CommandError(command, returncode, list(tail))
    return subprocess.CompletedProcess(argv, returncode, "\n".join(lines), "")


def _with_sudo(argv: list[str], sudo: bool) -> list[str]:
    return ["sudo", *argv] if sudo and os.geteuid() != 0 else argv


class Context:
    """Shared state handed to every step and module."""

    def __init__(self, config: Config, dry_run: bool = False, update: bool = True):
        self.config = config
        self.dry_run = dry_run
        # False with --no-update or settings.update: false. Modules that
        # manage software outside pacman (npm, installers) honour it too.
        self.update = update
        self.results: list[StepResult] = []
        self.notices: list[str] = []
        self._changes: list[str] = []
        self._cache: dict[str, object] = {}

    # -- change tracking -------------------------------------------------
    def record_change(self, message: str) -> None:
        """Record (and log) one change made by the current step. In dry-run
        mode it is reported as a change that would be made."""
        self._changes.append(message)
        log.info("  %s %s", "would:" if self.dry_run else "->", message)

    def notice(self, message: str) -> None:
        """Queue something the user has to do after the run (log out, reboot,
        open a new shell, ...). Printed once, after the summary."""
        if message not in self.notices:
            self.notices.append(message)
        log.debug("notice: %s", message)

    # -- commands ----------------------------------------------------------
    def run(self, cmd, *, sudo: bool = False, describe: str | None = None, track: bool = True,
            cwd=None, env=None, check: bool = True,
            interactive: bool = False) -> subprocess.CompletedProcess | None:
        """Run a command that changes the system. Skipped in dry-run mode
        (returns None). ``describe`` replaces the command in the change log;
        ``track=False`` runs it without counting it as a change (e.g. a
        database sync)."""
        argv = _with_sudo([str(c) for c in cmd], sudo)
        if track:
            self.record_change(describe or shlex.join(argv))
        if self.dry_run:
            return None
        if describe or not track:
            log.debug("running: %s", shlex.join(argv))
        return execute(argv, cwd=cwd, env=env, check=check, interactive=interactive)

    def query(self, cmd, *, sudo: bool = False, check: bool = False,
              cwd=None) -> subprocess.CompletedProcess:
        """Run a read-only command. Runs in dry-run mode too. Output is not
        echoed into the log (queries like ``pacman -Qq`` are long)."""
        argv = _with_sudo([str(c) for c in cmd], sudo)
        return execute(argv, cwd=cwd, check=check, log_output=False)

    # -- caching of expensive queries --------------------------------------
    def cached(self, key: str, compute: Callable[[], object]):
        if key not in self._cache:
            self._cache[key] = compute()
        return self._cache[key]

    def invalidate(self, *keys: str) -> None:
        for key in keys:
            self._cache.pop(key, None)

    # -- steps ---------------------------------------------------------------
    def run_step(self, name: str, fn: Callable[[], str | None],
                 position: str = "") -> StepResult:
        """Run one step, catch its errors and derive its status from the
        changes it recorded. ``fn`` may return a short note for the summary.
        ``position`` is shown before the name, e.g. "[ 3/31] "."""
        log.info("==> %s%s", position, name)
        self._changes = []
        start = time.monotonic()
        status, note = None, ""
        try:
            note = fn() or ""
        except SkipStep as skip:
            status, note = skip.status, str(skip)
            log.warning("%s: %s", name, note)
        except SetupError as error:
            status, note = Status.FAILED, str(error).splitlines()[0]
            log.error("%s", error)
        except Exception as error:  # a bug in a step must not abort the run
            status, note = Status.FAILED, f"{type(error).__name__}: {error}"
            log.error("%s", note)
            log.debug("%s", traceback.format_exc())
        if status is None:
            if self._changes:
                status = Status.WOULD_CHANGE if self.dry_run else Status.CHANGED
                note = note or f"{len(self._changes)} change(s)"
            else:
                status = Status.OK
        result = StepResult(name, status, time.monotonic() - start, note)
        self.results.append(result)
        log.info("    %s, %s", status, format_duration(result.duration))
        return result


def acquire_sudo() -> None:
    """Ask for the sudo password once and keep the timestamp fresh for the
    rest of the run, so long installs never stop at a password prompt."""
    if os.geteuid() == 0:
        return
    if subprocess.run(["sudo", "-v"]).returncode != 0:
        raise SetupError("could not obtain sudo privileges")

    def refresh():
        while True:
            time.sleep(60)
            subprocess.run(["sudo", "-n", "-v"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    threading.Thread(target=refresh, daemon=True).start()
