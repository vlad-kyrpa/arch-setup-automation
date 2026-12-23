"""Desktop settings (xfconf) and the hotkeys stage.

Hotkeys are applied through a backend chosen by ``hotkeys.backend`` in
config.yaml. Only ``xfce`` exists today; add another by writing a function
with the same signature and registering it in HOTKEY_BACKENDS.
"""

import os
import shutil
from typing import Callable

from .context import Context
from .errors import SetupError, Skip


def has_desktop_session() -> bool:
    return bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS")) and bool(
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def require_xfconf() -> None:
    """Skip the current step unless xfconf settings can be changed here."""
    if not shutil.which("xfconf-query"):
        raise Skip("xfconf-query is not installed yet")
    if not has_desktop_session():
        raise Skip("needs a running desktop session; rerun from a terminal inside XFCE")


def _xfconf_value(value) -> tuple[str, str]:
    if isinstance(value, bool):
        return "bool", "true" if value else "false"
    if isinstance(value, int):
        return "int", str(value)
    if isinstance(value, float):
        return "double", str(value)
    return "string", str(value)


def xfconf_get(ctx: Context, channel: str, prop: str) -> str | None:
    result = ctx.query(["xfconf-query", "-c", channel, "-p", prop])
    return result.stdout.rstrip("\n") if result.returncode == 0 else None


def xfconf_set(ctx: Context, channel: str, prop: str, value, type_: str | None = None) -> bool:
    """Set an xfconf property, creating it if needed. Type is derived from the
    Python value unless given ('string', 'int', 'bool', 'double', ...)."""
    derived_type, text = _xfconf_value(value)
    if xfconf_get(ctx, channel, prop) == text:
        return False
    ctx.run(["xfconf-query", "-c", channel, "-p", prop, "-n", "-t", type_ or derived_type, "-s", text],
            describe=f"xfconf {channel} {prop} = {text}")
    return True


# -- hotkeys -------------------------------------------------------------------
def _xfce_hotkeys(ctx: Context, spec: dict) -> None:
    require_xfconf()
    for key, command in (spec.get("commands") or {}).items():
        xfconf_set(ctx, "xfce4-keyboard-shortcuts", f"/commands/custom/{key}", command)
    for key, action in (spec.get("window_manager") or {}).items():
        xfconf_set(ctx, "xfce4-keyboard-shortcuts", f"/xfwm4/custom/{key}", action)


HOTKEY_BACKENDS: dict[str, Callable[[Context, dict], None]] = {
    "xfce": _xfce_hotkeys,
}


def apply_hotkeys(ctx: Context) -> None:
    spec = ctx.config.hotkeys
    if not (spec.get("commands") or spec.get("window_manager")):
        return
    backend = HOTKEY_BACKENDS.get(spec.get("backend", ""))
    if backend is None:
        raise SetupError(f"unknown hotkeys.backend '{spec.get('backend')}' (known: {', '.join(HOTKEY_BACKENDS)})")
    backend(ctx, spec)
