"""Checks that run before anything is changed."""

import os
import shutil
from pathlib import Path

from .context import Context, acquire_sudo
from .errors import SetupError


def preflight(ctx: Context) -> None:
    if os.geteuid() == 0:
        raise SetupError("run as your regular user (sudo is used where needed), not as root")
    if not Path("/etc/arch-release").exists():
        raise SetupError("this setup only supports Arch Linux")
    missing = [cmd for cmd in ("pacman", "sudo", "systemctl") if not shutil.which(cmd)]
    if missing:
        raise SetupError(f"required command(s) not found: {', '.join(missing)}")

    if not ctx.dry_run:
        acquire_sudo()
