"""Idempotent, dry-run aware file operations.

Each function compares the current state with the desired one, does nothing
when they match, and otherwise records a change through ``ctx.record_change``.
They return True when something was (or, in dry-run, would be) changed.
"""

import difflib
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from .context import Context, execute
from .logger import log
from .paths import expand_path


# -- reading ---------------------------------------------------------------------
def read_text_or_empty(path) -> str:
    """The content of ``path``, or "" when it does not exist."""
    path = expand_path(path)
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _read_bytes_or_none(path: Path, sudo: bool) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except PermissionError:
        if not sudo:
            raise
        result = execute(["sudo", "cat", str(path)], check=False, log_output=False)
        return result.stdout.encode() if result.returncode == 0 else None


# -- writing ---------------------------------------------------------------------
def write_file_if_changed(ctx: Context, path, content: str | bytes, *, mode: int | None = None,
                          sudo: bool = False, backup: bool = False) -> bool:
    """Make ``path`` contain exactly ``content``. ``sudo`` writes files outside
    your home (e.g. /etc); ``backup`` keeps a timestamped copy of a file that
    is about to be overwritten. The diff is written to the log."""
    path = expand_path(path)
    new = content.encode() if isinstance(content, str) else content
    current = _read_bytes_or_none(path, sudo)

    if current == new:
        return mode is not None and set_file_mode_if_different(ctx, path, mode, sudo=sudo)

    _log_diff(path, current, new)
    ctx.record_change(f"{'create' if current is None else 'update'} {path}")
    if ctx.dry_run:
        return True

    if backup and current is not None:
        _copy_to_timestamped_backup(path, current, sudo)
    if sudo:
        _replace_file_as_root(path, new, mode)
    else:
        _replace_file(path, new, mode)
    return True


def _replace_file_as_root(path: Path, data: bytes, mode: int | None) -> None:
    with tempfile.NamedTemporaryFile(delete=False) as temp:
        temp.write(data)
    octal_mode = format(0o644 if mode is None else mode, "o")
    try:
        execute(["sudo", "install", "-D", "-m", octal_mode, temp.name, str(path)])
    finally:
        os.unlink(temp.name)


def _replace_file(path: Path, data: bytes, mode: int | None) -> None:
    """Write next to ``path`` and rename, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.arch-setup-tmp")
    temp.write_bytes(data)
    if mode is not None:
        temp.chmod(mode)
    elif path.exists():
        temp.chmod(path.stat().st_mode & 0o7777)
    temp.replace(path)


def _log_diff(path: Path, old: bytes | None, new: bytes) -> None:
    try:
        old_lines = (old or b"").decode().splitlines(keepends=True)
        new_lines = new.decode().splitlines(keepends=True)
    except UnicodeDecodeError:
        log.debug("  (binary content differs: %s)", path)
        return
    diff = difflib.unified_diff(old_lines, new_lines, f"{path} (current)", f"{path} (new)", n=2)
    for line in diff:
        log.debug("  %s", line.rstrip("\n"))


def copy_file_if_changed(ctx: Context, source, target, *, mode: int | None = None,
                         sudo: bool = False, backup: bool = False) -> bool:
    """Copy a file from the repository to ``target``, by default with the same mode."""
    source = Path(source)
    if mode is None:
        mode = source.stat().st_mode & 0o777
    return write_file_if_changed(ctx, target, source.read_bytes(), mode=mode, sudo=sudo,
                                 backup=backup)


def set_file_mode_if_different(ctx: Context, path, mode: int, *, sudo: bool = False) -> bool:
    path = expand_path(path)
    if path.exists() and (path.stat().st_mode & 0o7777) == mode:
        return False
    octal_mode = format(mode, "o")
    ctx.run(["chmod", octal_mode, path], sudo=sudo, describe=f"chmod {octal_mode} {path}")
    return True


# -- parts of a file ---------------------------------------------------------------
def write_marked_block(ctx: Context, path, block_id: str, content: str, *, comment: str = "#",
                       sudo: bool = False) -> bool:
    """Own one marked block inside a file that is otherwise left alone
    (e.g. ~/.bashrc). The block is replaced on every run, appended if absent."""
    path = expand_path(path)
    begin = f"{comment} >>> arch-setup: {block_id} >>>"
    end = f"{comment} <<< arch-setup: {block_id} <<<"
    block = f"{begin}\n{content.rstrip()}\n{end}\n"
    current = (_read_bytes_or_none(path, sudo) or b"").decode()
    existing_block = re.compile(re.escape(begin) + r".*?" + re.escape(end) + r"\n?", re.DOTALL)
    if existing_block.search(current):
        new = existing_block.sub(lambda _: block, current, count=1)
    else:
        new = _with_trailing_newline(current) + block
    return write_file_if_changed(ctx, path, new, sudo=sudo)


def append_line_if_missing(ctx: Context, path, line: str, *, sudo: bool = False) -> bool:
    path = expand_path(path)
    current = (_read_bytes_or_none(path, sudo) or b"").decode()
    if line in current.splitlines():
        return False
    return write_file_if_changed(ctx, path, f"{_with_trailing_newline(current)}{line}\n", sudo=sudo)


def _with_trailing_newline(text: str) -> str:
    return text if not text or text.endswith("\n") else text + "\n"


# -- links, removal and backups ------------------------------------------------------
def create_symlink(ctx: Context, target, link) -> bool:
    """Make ``link`` a symlink to ``target``. Anything else already at ``link``
    is moved to a timestamped backup first."""
    target, link = Path(target).resolve(), expand_path(link)
    if link.is_symlink() and link.resolve() == target:
        return False
    if link.exists() or link.is_symlink():
        move_to_timestamped_backup(ctx, link)
    ctx.record_change(f"link {link} -> {target}")
    if not ctx.dry_run:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
    return True


def remove_file_if_exists(ctx: Context, path, *, sudo: bool = False) -> bool:
    path = expand_path(path)
    if not (path.exists() or path.is_symlink()):
        return False
    ctx.run(["rm", "-f", path], sudo=sudo, describe=f"remove {path}")
    return True


def move_to_timestamped_backup(ctx: Context, path: Path) -> Path:
    """Rename a file or folder out of the way; returns its new path."""
    backup = _timestamped_backup_path(path)
    ctx.record_change(f"move existing {path} to {backup.name}")
    if not ctx.dry_run:
        path.rename(backup)
    return backup


def _copy_to_timestamped_backup(path: Path, content: bytes, sudo: bool) -> None:
    backup = _timestamped_backup_path(path)
    if sudo:
        execute(["sudo", "cp", "-a", str(path), str(backup)])
    else:
        backup.write_bytes(content)
    log.info("  backup: %s", backup)


def _timestamped_backup_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
