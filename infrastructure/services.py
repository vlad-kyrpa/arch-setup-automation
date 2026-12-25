"""systemd units, udev rules and user group membership."""

import getpass
import grp
import pwd

from .context import Context
from .files import copy_file_if_changed
from .module_config import ModuleConfig

ENABLED_STATES = {"enabled", "enabled-runtime", "static", "indirect", "generated", "alias",
                  "linked", "linked-runtime"}
DISABLED_STATES = {"disabled", "masked", "masked-runtime", ""}


def _systemctl(user: bool) -> list[str]:
    return ["systemctl", "--user"] if user else ["systemctl"]


def read_unit_state(ctx: Context, unit: str, *, user: bool = False) -> str:
    """Output of ``systemctl is-enabled`` ('' when the unit does not exist yet)."""
    return ctx.query([*_systemctl(user), "is-enabled", unit]).stdout.strip()


def is_unit_active(ctx: Context, unit: str, *, user: bool = False) -> bool:
    return ctx.query([*_systemctl(user), "is-active", unit]).stdout.strip() == "active"


def enable_service(ctx: Context, unit: str, *, user: bool = False, now: bool = False) -> None:
    if read_unit_state(ctx, unit, user=user) not in ENABLED_STATES:
        ctx.run([*_systemctl(user), "enable", *(["--now"] if now else []), unit], sudo=not user,
                describe=f"enable {'user ' if user else ''}{unit}{' (and start)' if now else ''}")
        if not now:
            ctx.notice(f"Reboot to start {unit} (enabled, but not started now).")
    elif now and not is_unit_active(ctx, unit, user=user):
        ctx.run([*_systemctl(user), "start", unit], sudo=not user, describe=f"start {unit}")


def disable_service(ctx: Context, unit: str, *, user: bool = False, now: bool = False) -> None:
    if read_unit_state(ctx, unit, user=user) not in DISABLED_STATES:
        ctx.run([*_systemctl(user), "disable", *(["--now"] if now else []), unit], sudo=not user,
                describe=f"disable {'user ' if user else ''}{unit}")


# -- unit files and udev rules -------------------------------------------------------
def install_systemd_unit_file(ctx: Context, source, target) -> None:
    if copy_file_if_changed(ctx, source, target, sudo=True, mode=0o644):
        reload_systemd_unit_files(ctx)


def reload_systemd_unit_files(ctx: Context) -> None:
    ctx.run(["systemctl", "daemon-reload"], sudo=True)


def install_udev_rule_file(ctx: Context, source, target) -> None:
    if copy_file_if_changed(ctx, source, target, sudo=True, mode=0o644):
        reload_udev_rules(ctx)


def reload_udev_rules(ctx: Context) -> None:
    ctx.run(["udevadm", "control", "--reload"], sudo=True)


# -- groups --------------------------------------------------------------------------
def add_user_to_group(ctx: Context, group: str) -> None:
    user = getpass.getuser()
    try:
        info = grp.getgrnam(group)
    except KeyError:
        info = None  # usually created by the package that owns it
    if info and (user in info.gr_mem or pwd.getpwnam(user).pw_gid == info.gr_gid):
        return
    ctx.run(["usermod", "-aG", group, user], sudo=True, describe=f"add {user} to group '{group}'")
    ctx.notice(f"Log out and back in: membership in group '{group}' only applies to new sessions.")


# -- module config -------------------------------------------------------------------
def apply_module_services(ctx: Context, module: ModuleConfig) -> None:
    """Apply a module's ``services:`` and ``user_groups:`` sections."""
    actions = {
        "enable": (enable_service, False),
        "disable": (disable_service, False),
        "user_enable": (enable_service, True),
        "user_disable": (disable_service, True),
    }
    for key, specs in module.services.items():
        action, user = actions[key]
        for spec in specs:
            action(ctx, spec.name, user=user, now=spec.now)
    for name in module.user_groups:
        add_user_to_group(ctx, name)
