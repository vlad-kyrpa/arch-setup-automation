"""Checks that run before anything is changed."""

import os
import shutil
from pathlib import Path

from .context import Context, acquire_sudo
from .errors import SetupError
from .handlers import handler_status
from .logger import log


def preflight(ctx: Context) -> None:
    if os.geteuid() == 0:
        raise SetupError("run as your regular user (sudo is used where needed), not as root")
    if not Path("/etc/arch-release").exists():
        raise SetupError("this setup only supports Arch Linux")
    missing = [cmd for cmd in ("pacman", "sudo", "systemctl") if not shutil.which(cmd)]
    if missing:
        raise SetupError(f"required command(s) not found: {', '.join(missing)}")

    todo = [spec.ref for g in ctx.config.enabled_groups() for spec in g.handlers if handler_status(spec) != "implemented"]
    if todo:
        log.warning("%d handler(s) referenced in config are not implemented yet: %s", len(todo), ", ".join(todo))

    if not ctx.dry_run:
        acquire_sudo()
