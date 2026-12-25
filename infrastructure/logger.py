"""Logging: concise console output plus a detailed per-run log file."""

import logging
import sys
from datetime import datetime
from pathlib import Path

from .live_status_line import enable_live_status_line, format_duration
from .paths import LOG_DIR

KEEP_LOGS = 30

log = logging.getLogger("arch-setup")


class _ConsoleFormatter(logging.Formatter):
    COLORS = {logging.DEBUG: "\033[2m", logging.WARNING: "\033[33m", logging.ERROR: "\033[31m"}

    def __init__(self, color: bool):
        super().__init__("%(message)s")
        self.color = color

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        if record.levelno >= logging.WARNING:
            text = f"{record.levelname}: {text}"
        color = self.COLORS.get(record.levelno) if self.color else None
        return f"{color}{text}\033[0m" if color else text


def setup_logging(verbose: bool = False) -> Path:
    """Log INFO (DEBUG with --verbose) to the console and everything, including
    full command output, to ``~/.local/state/arch-setup/logs/<timestamp>.log``.
    ``latest.log`` always points at the newest run."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / f"{datetime.now():%Y-%m-%d_%H-%M-%S}.log"

    log.setLevel(logging.DEBUG)
    log.propagate = False
    log.handlers.clear()

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(_ConsoleFormatter(color=sys.stdout.isatty()))
    log.addHandler(console)
    enable_live_status_line(sys.stdout.isatty() and not verbose)

    file_handler = logging.FileHandler(path, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)-7s [%(name)s] %(message)s", "%H:%M:%S"))
    log.addHandler(file_handler)

    latest = LOG_DIR / "latest.log"
    try:
        latest.unlink(missing_ok=True)
        latest.symlink_to(path.name)
    except OSError:
        pass
    for old in sorted(LOG_DIR.glob("20*.log"))[:-KEEP_LOGS]:
        old.unlink(missing_ok=True)
    return path


def print_summary(results, dry_run: bool, log_path: Path) -> None:
    """Print one line per step and the totals."""
    if not results:
        return
    width = max(len(r.name) for r in results)
    log.info("")
    log.info("==> Summary%s", " (dry run, nothing was changed)" if dry_run else "")
    for r in results:
        note = f"  {r.note}" if r.note else ""
        log.info("  %-*s  %-12s %7s%s", width, r.name, r.status, format_duration(r.duration), note)
    counts: dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    log.info("  %s", ", ".join(f"{n} {status}" for status, n in counts.items()))
    log.info("  Full log: %s", log_path)


def print_notices(notices: list[str], results, dry_run: bool, log_path: Path) -> None:
    """After the summary: everything that still needs the user's attention.
    Queued notices come first, then steps that were skipped or failed."""
    items = list(notices)
    for r in results:
        if r.status == "failed":
            items.append(f"Fix '{r.name}': {r.note} (details in {log_path})")
        elif r.status == "skipped":
            items.append(f"'{r.name}' was skipped: {r.note}")
    if not items:
        return
    log.info("")
    log.info("==> Next steps%s", " (after a real run)" if dry_run else "")
    for i, item in enumerate(items, 1):
        log.info("  %d. %s", i, item)
