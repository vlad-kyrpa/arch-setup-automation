"""The hotkeys stage: writes all modules' keyboard shortcuts.

They are applied through a backend chosen by ``settings.hotkeys_backend`` in
the global config. Only ``xfce`` exists today; add another by writing a
function with the same signature and registering it in HOTKEY_BACKENDS.
"""

import time
from typing import Callable

from .context import Context
from .errors import SetupError
from .xfconf import (remove_xfconf_property, set_xfconf_property,
                     skip_step_unless_xfconf_available)

SHORTCUTS_CHANNEL = "xfce4-keyboard-shortcuts"


def _apply_xfce_hotkeys(ctx: Context, hotkeys: dict[str, dict]) -> None:
    skip_step_unless_xfconf_available()
    # Window manager keys go first: xfsettingsd grabs a command's key as soon as
    # the property is set, and that fails silently while xfwm4 still holds it.
    window_manager_changed = _write_xfce_shortcuts(ctx, "xfwm4", hotkeys["window_manager"])
    if window_manager_changed and not ctx.dry_run:
        time.sleep(1)  # xfwm4 releases the key asynchronously
    _write_xfce_shortcuts(ctx, "commands", hotkeys["commands"])


def _write_xfce_shortcuts(ctx: Context, section: str, bindings: dict) -> bool:
    """A null/false action unbinds the key, e.g. to free xfwm4's default
    <Alt>space (window menu) for a command."""
    changed = False
    for key, action in bindings.items():
        prop = f"/{section}/custom/{key}"
        if action is None or action is False:
            changed |= remove_xfconf_property(ctx, SHORTCUTS_CHANNEL, prop)
        else:
            changed |= set_xfconf_property(ctx, SHORTCUTS_CHANNEL, prop, action)
    return changed


HOTKEY_BACKENDS: dict[str, Callable[[Context, dict], None]] = {
    "xfce": _apply_xfce_hotkeys,
}


def apply_hotkeys(ctx: Context) -> None:
    hotkeys = ctx.config.hotkeys
    if not any(hotkeys.values()):
        return
    name = ctx.config.settings["hotkeys_backend"]
    backend = HOTKEY_BACKENDS.get(name)
    if backend is None:
        raise SetupError(f"unknown settings.hotkeys_backend '{name}' "
                         f"(known: {', '.join(HOTKEY_BACKENDS)})")
    backend(ctx, hotkeys)
