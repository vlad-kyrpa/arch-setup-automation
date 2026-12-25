"""One console line, updated in place, that shows what a slow command is doing:

        1m 12s  downloading linux-firmware-20261201-1-any...

It appears once a command takes longer than a second and is erased when the
command ends. Only on a terminal, and not with --verbose, which prints the
full output anyway. It is never written to the log file.
"""

import re
import shutil
import sys
import threading
import time

SHOW_AFTER_SECONDS = 1.0
REDRAW_EVERY_SECONDS = 0.5
TERMINAL_CODES = re.compile(r"\033\[[0-9;?]*[A-Za-z]|[\x00-\x1f\x7f]")
ERASE_LINE = "\r\033[K"

_enabled = False


def enable_live_status_line(enabled: bool) -> None:
    global _enabled
    _enabled = enabled


def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}m {rest:02d}s"


class LiveStatusLine:
    """Use as a context manager around a slow command."""

    def __init__(self, text: str):
        self._text = text
        self._start = time.monotonic()
        self._finished = threading.Event()
        self._thread = threading.Thread(target=self._redraw_until_finished, daemon=True)

    def __enter__(self) -> "LiveStatusLine":
        if _enabled:
            self._thread.start()
        return self

    def __exit__(self, *_exception) -> None:
        self._finished.set()
        if self._thread.is_alive():
            self._thread.join()

    def set_text(self, text: str) -> None:
        """Blank lines are ignored, so the last useful output stays visible."""
        text = TERMINAL_CODES.sub("", text).strip()
        if text:
            self._text = text

    def _redraw_until_finished(self) -> None:
        if self._finished.wait(SHOW_AFTER_SECONDS):
            return
        while True:
            self._draw()
            if self._finished.wait(REDRAW_EVERY_SECONDS):
                break
        sys.stdout.write(ERASE_LINE)
        sys.stdout.flush()

    def _draw(self) -> None:
        elapsed = format_duration(int(time.monotonic() - self._start)).replace(".0s", "s")
        line = f"        {elapsed}  {self._text}"
        width = shutil.get_terminal_size().columns - 1  # a full line would wrap
        sys.stdout.write(ERASE_LINE + line[:width])
        sys.stdout.flush()
