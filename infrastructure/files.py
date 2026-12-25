"""Idempotent, dry-run aware file operations.

Each helper compares the current state with the desired one, does nothing
when they match, and otherwise records a change through ``ctx.change``.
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


def _read(path: Path, sudo: bool) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except PermissionError:
        if not sudo:
            raise
        result = execute(["sudo", "cat", str(path)], check=False, log_output=False)
        return result.stdout.encode() if result.returncode == 0 else None


def _log_diff(path: Path, old: bytes | None, new: bytes) -> None:
    try:
        old_lines = (old or b"").decode().splitlines(keepends=True)
        new_lines = new.decode().splitlines(keepends=True)
    except UnicodeDecodeError:
        log.debug("  (binary content differs: %s)", path)
        return
    for line in difflib.unified_diff(old_lines, new_lines, f"{path} (current)", f"{path} (new)", n=2):
        log.debug("  %s", line.rstrip("\n"))


def backup_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")


def write_file(ctx: Context, path, content: str | bytes, *, mode: int | None = None,
               sudo: bool = False, backup: bool = False) -> bool:
    """Make ``path`` contain exactly ``content``. ``sudo`` writes files outside
    your home (e.g. /etc); ``backup`` keeps a timestamped copy of a file that
    is about to be overwritten. The diff is written to the log."""
    path = expand_path(path)
    data = content.encode() if isinstance(content, str) else content
    current = _read(path, sudo)

    if current == data:
        return ensure_mode(ctx, path, mode, sudo=sudo) if mode is not None else False

    _log_diff(path, current, data)
    ctx.change(f"{'update' if current is not None else 'create'} {path}")
    if ctx.dry_run:
        return True

    if backup and current is not None:
        target = backup_path(path)
        if sudo:
            execute(["sudo", "cp", "-a", str(path), str(target)])
        else:
            target.write_bytes(current)
        log.info("  backup: %s", target)

    if sudo:
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp.write(data)
        try:
            execute(["sudo", "install", "-D", "-m", format(mode if mode is not None else 0o644, "o"), tmp.name, str(path)])
        finally:
            os.unlink(tmp.name)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.arch-setup-tmp")
        tmp.write_bytes(data)
        if mode is not None:
            tmp.chmod(mode)
        elif current is not None:
            tmp.chmod(path.stat().st_mode & 0o7777)
        tmp.replace(path)
    return True


def ensure_mode(ctx: Context, path, mode: int, *, sudo: bool = False) -> bool:
    path = expand_path(path)
    if path.exists() and (path.stat().st_mode & 0o7777) == mode:
        return False
    ctx.run(["chmod", format(mode, "o"), path], sudo=sudo, describe=f"chmod {format(mode, 'o')} {path}")
    return True


def copy_file(ctx: Context, src, dest, *, mode: int | None = None, sudo: bool = False, backup: bool = False) -> bool:
    """Copy a file from the repository (e.g. modules/<group>/<name>/config.ini) to ``dest``."""
    src = Path(src)
    return write_file(ctx, dest, src.read_bytes(), mode=mode if mode is not None else src.stat().st_mode & 0o777,
                      sudo=sudo, backup=backup)


def symlink(ctx: Context, target, link) -> bool:
    """Make ``link`` a symlink to ``target`` (typically a config directory in
    this repo, so edits apply immediately). Anything else already at ``link``
    is moved to a timestamped backup first."""
    target, link = Path(target).resolve(), expand_path(link)
    if link.is_symlink() and link.resolve() == target:
        return False
    if link.exists() or link.is_symlink():
        backup = backup_path(link)
        ctx.change(f"move existing {link} to {backup.name}")
        if not ctx.dry_run:
            link.rename(backup)
    ctx.change(f"link {link} -> {target}")
    if not ctx.dry_run:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
    return True


def ensure_block(ctx: Context, path, block_id: str, content: str, *, comment: str = "#",
                 sudo: bool = False) -> bool:
    """Own one marked block inside a file that is otherwise left alone
    (e.g. ~/.bashrc). The block is replaced on every run, appended if absent."""
    path = expand_path(path)
    begin, end = f"{comment} >>> arch-setup: {block_id} >>>", f"{comment} <<< arch-setup: {block_id} <<<"
    block = f"{begin}\n{content.rstrip()}\n{end}\n"
    current = (_read(path, sudo) or b"").decode()
    pattern = re.compile(re.escape(begin) + r".*?" + re.escape(end) + r"\n?", re.DOTALL)
    if pattern.search(current):
        new = pattern.sub(lambda _: block, current, count=1)
    else:
        new = current + ("\n" if current and not current.endswith("\n") else "") + block
    return write_file(ctx, path, new, sudo=sudo)


def ensure_line(ctx: Context, path, line: str, *, sudo: bool = False) -> bool:
    """Append ``line`` to ``path`` unless it is already present."""
    path = expand_path(path)
    current = (_read(path, sudo) or b"").decode()
    if line in current.splitlines():
        return False
    return write_file(ctx, path, current + ("\n" if current and not current.endswith("\n") else "") + line + "\n",
                      sudo=sudo)


def remove_file(ctx: Context, path, *, sudo: bool = False) -> bool:
    path = expand_path(path)
    if not (path.exists() or path.is_symlink()):
        return False
    ctx.run(["rm", "-f", path], sudo=sudo, describe=f"remove {path}")
    return True
