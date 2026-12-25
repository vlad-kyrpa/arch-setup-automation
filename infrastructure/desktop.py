"""Desktop settings (xfconf), session autostart and the hotkeys stage.

Hotkeys are applied through a backend chosen by ``settings.hotkeys_backend``
in the global config. Only ``xfce`` exists today; add another by writing a function
with the same signature and registering it in HOTKEY_BACKENDS.
"""

import os
import shutil
import time
from typing import Callable

from .config import ModuleConfig
from .context import Context
from .errors import SetupError, Skip
from .files import remove_file, write_file
from .paths import expand_path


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


def xfconf_reset(ctx: Context, channel: str, prop: str) -> bool:
    """Remove an xfconf property if it exists (e.g. to unbind a shortcut)."""
    if xfconf_get(ctx, channel, prop) is None:
        return False
    ctx.run(["xfconf-query", "-c", channel, "-p", prop, "-r"], describe=f"xfconf {channel} remove {prop}")
    return True


def apply_xfconf(ctx: Context, module: ModuleConfig) -> None:
    """Apply a module's ``xfconf:`` section."""
    require_xfconf()
    for entry in module.xfconf:
        xfconf_set(ctx, entry["channel"], entry["property"], entry["value"], entry.get("type"))


# -- autostart -----------------------------------------------------------------
AUTOSTART_DIR = "~/.config/autostart"


def apply_autostart(ctx: Context, module: ModuleConfig) -> None:
    """Apply a module's ``autostart:`` section: entry id -> {name, exec} adds a
    program (ignored while not installed), false disables the system entry of
    that name (what unticking it in Session and Startup does), true drops
    such an override again."""
    changed = False
    for name, entry in module.autostart.items():
        path = expand_path(f"{AUTOSTART_DIR}/{name}.desktop")
        if entry is True:
            # Only an override that hides the entry; keep customised ones.
            if path.is_file() and "Hidden=true" in path.read_text().splitlines():
                changed |= remove_file(ctx, path)
            continue
        lines = [f"# Managed by arch-setup (modules/{module.name}/config.yaml).", "[Desktop Entry]", "Type=Application"]
        if entry is False:
            lines += [f"Name={name}", "Hidden=true"]
        else:
            lines += [f"Name={entry.get('name', name)}", f"Exec={entry['exec']}", f"TryExec={entry['exec'].split()[0]}"]
        changed |= write_file(ctx, path, "\n".join(lines) + "\n")
    if changed:
        ctx.notice("Autostart entries changed; log out and back in to apply.")


# -- hotkeys -------------------------------------------------------------------
def _xfce_hotkeys(ctx: Context, spec: dict) -> None:
    require_xfconf()
    # A null/false value unbinds the key (removes the property), e.g. to free
    # xfwm4's default <Alt>space (window menu) for a command.
    # Window manager keys go first: xfsettingsd grabs a command's key as soon as
    # the property is set, and that fails silently while xfwm4 still holds it.
    for section, bindings in (("xfwm4", spec.get("window_manager")), ("commands", spec.get("commands"))):
        changed = False
        for key, value in (bindings or {}).items():
            prop = f"/{section}/custom/{key}"
            if value is None or value is False:
                changed |= xfconf_reset(ctx, "xfce4-keyboard-shortcuts", prop)
            else:
                changed |= xfconf_set(ctx, "xfce4-keyboard-shortcuts", prop, value)
        if section == "xfwm4" and changed and not ctx.dry_run:
            time.sleep(1)  # xfwm4 releases the key asynchronously


HOTKEY_BACKENDS: dict[str, Callable[[Context, dict], None]] = {
    "xfce": _xfce_hotkeys,
}


def apply_hotkeys(ctx: Context) -> None:
    spec = ctx.config.hotkeys
    if not (spec.get("commands") or spec.get("window_manager")):
        return
    name = ctx.config.settings["hotkeys_backend"]
    backend = HOTKEY_BACKENDS.get(name)
    if backend is None:
        raise SetupError(f"unknown settings.hotkeys_backend '{name}' (known: {', '.join(HOTKEY_BACKENDS)})")
    backend(ctx, spec)
