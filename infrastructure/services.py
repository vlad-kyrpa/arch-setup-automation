"""systemd units and user group membership."""

import getpass
import grp
import pwd

from .config import Group
from .context import Context
from .logger import log

ENABLED_STATES = {"enabled", "enabled-runtime", "static", "indirect", "generated", "alias", "linked", "linked-runtime"}
DISABLED_STATES = {"disabled", "masked", "masked-runtime", ""}


def _systemctl(user: bool) -> list[str]:
    return ["systemctl", "--user"] if user else ["systemctl"]


def unit_state(ctx: Context, unit: str, *, user: bool = False) -> str:
    """Output of ``systemctl is-enabled`` ('' when the unit does not exist yet)."""
    return ctx.query([*_systemctl(user), "is-enabled", unit]).stdout.strip()


def is_active(ctx: Context, unit: str, *, user: bool = False) -> bool:
    return ctx.query([*_systemctl(user), "is-active", unit]).stdout.strip() == "active"


def enable_service(ctx: Context, unit: str, *, user: bool = False, now: bool = False) -> None:
    if unit_state(ctx, unit, user=user) not in ENABLED_STATES:
        ctx.run([*_systemctl(user), "enable", *(["--now"] if now else []), unit], sudo=not user,
                describe=f"enable {'user ' if user else ''}{unit}{' (and start)' if now else ''}")
    elif now and not is_active(ctx, unit, user=user):
        ctx.run([*_systemctl(user), "start", unit], sudo=not user, describe=f"start {unit}")


def disable_service(ctx: Context, unit: str, *, user: bool = False, now: bool = False) -> None:
    if unit_state(ctx, unit, user=user) not in DISABLED_STATES:
        ctx.run([*_systemctl(user), "disable", *(["--now"] if now else []), unit], sudo=not user,
                describe=f"disable {'user ' if user else ''}{unit}")


def ensure_user_in_group(ctx: Context, group: str) -> None:
    user = getpass.getuser()
    try:
        info = grp.getgrnam(group)
    except KeyError:
        info = None  # usually created by the package that owns it
    if info and (user in info.gr_mem or pwd.getpwnam(user).pw_gid == info.gr_gid):
        return
    ctx.run(["usermod", "-aG", group, user], sudo=True, describe=f"add {user} to group '{group}'")
    log.warning("group '%s' membership takes effect after you log out and back in", group)


def apply_group_services(ctx: Context, group: Group) -> None:
    """Apply a group's ``services:`` and ``user_groups:`` sections."""
    actions = {
        "enable": (enable_service, False),
        "disable": (disable_service, False),
        "user_enable": (enable_service, True),
        "user_disable": (disable_service, True),
    }
    for key, specs in group.services.items():
        action, user = actions[key]
        for spec in specs:
            action(ctx, spec.name, user=user, now=spec.now)
    for name in group.user_groups:
        ensure_user_in_group(ctx, name)
