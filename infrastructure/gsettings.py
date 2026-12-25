"""GNOME-style settings (gsettings), also read by GTK4 apps, portals and Nemo."""

import shutil

from .context import Context
from .desktop_session import is_desktop_session_running


def is_gsettings_available() -> bool:
    return bool(shutil.which("gsettings")) and is_desktop_session_running()


def read_gsettings_value(ctx: Context, schema: str, key: str) -> str | None:
    """The value without quotes, or None when the schema is not installed."""
    result = ctx.query(["gsettings", "get", schema, key])
    return result.stdout.strip().strip("'") if result.returncode == 0 else None


def set_gsettings_value(ctx: Context, schema: str, key: str, value,
                        describe: str | None = None) -> bool:
    """Set a key if it differs. Does nothing when the schema is not installed."""
    current = read_gsettings_value(ctx, schema, key)
    if current is None or current == str(value):
        return False
    ctx.run(["gsettings", "set", schema, key, str(value)],
            describe=describe or f"gsettings {key} = {value}")
    return True
