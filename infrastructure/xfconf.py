"""XFCE settings (xfconf). Changing them needs a running XFCE session."""

import shutil

from .context import Context
from .desktop_session import is_desktop_session_running
from .errors import SkipStep


def is_xfconf_available() -> bool:
    return bool(shutil.which("xfconf-query")) and is_desktop_session_running()


def skip_step_unless_xfconf_available() -> None:
    if not shutil.which("xfconf-query"):
        raise SkipStep("xfconf-query is not installed yet")
    if not is_desktop_session_running():
        raise SkipStep("needs a running desktop session; rerun from a terminal inside XFCE")


def _property_command(channel: str, prop: str) -> list[str]:
    return ["xfconf-query", "-c", channel, "-p", prop]


# -- single values -----------------------------------------------------------------
def read_xfconf_property(ctx: Context, channel: str, prop: str) -> str | None:
    result = ctx.query(_property_command(channel, prop))
    return result.stdout.rstrip("\n") if result.returncode == 0 else None


def set_xfconf_property(ctx: Context, channel: str, prop: str, value,
                        type_name: str | None = None) -> bool:
    """Set a property if it differs, creating it if needed. The type is derived
    from the Python value unless given ('string', 'int', 'uint', 'bool', 'double', ...)."""
    derived_type, text = _to_xfconf_type_and_text(value)
    if read_xfconf_property(ctx, channel, prop) == text:
        return False
    ctx.run([*_property_command(channel, prop), "-n", "-t", type_name or derived_type, "-s", text],
            describe=f"xfconf {channel} {prop} = {text}")
    return True


def remove_xfconf_property(ctx: Context, channel: str, prop: str) -> bool:
    """Remove a property if it exists (e.g. to unbind a shortcut)."""
    if read_xfconf_property(ctx, channel, prop) is None:
        return False
    ctx.run([*_property_command(channel, prop), "-r"], describe=f"xfconf {channel} remove {prop}")
    return True


def _to_xfconf_type_and_text(value) -> tuple[str, str]:
    if isinstance(value, bool):
        return "bool", "true" if value else "false"
    if isinstance(value, int):
        return "int", str(value)
    if isinstance(value, float):
        return "double", str(value)
    return "string", str(value)


# -- lists and trees -----------------------------------------------------------------
def read_xfconf_int_list(ctx: Context, channel: str, prop: str) -> list[int]:
    output = read_xfconf_property(ctx, channel, prop) or ""
    # One value per line, after a "Value is an array with N items:" header.
    return [int(line) for line in output.splitlines() if line.strip().isdigit()]


def write_xfconf_int_list(ctx: Context, channel: str, prop: str, values: list[int],
                          describe: str) -> None:
    value_args = [arg for value in values for arg in ("-t", "int", "-s", str(value))]
    ctx.run([*_property_command(channel, prop), "-n", "--force-array", *value_args],
            describe=describe)


def read_xfconf_subtree(ctx: Context, channel: str, prop: str) -> dict[str, str]:
    """Every property below ``prop``: path -> value."""
    result = ctx.query([*_property_command(channel, prop), "-l", "-v"])
    pairs = (line.split(None, 1) for line in result.stdout.splitlines())
    return {pair[0]: pair[1].strip() for pair in pairs if len(pair) == 2}
