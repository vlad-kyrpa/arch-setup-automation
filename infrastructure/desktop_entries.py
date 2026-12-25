""".desktop files: app launchers and session autostart entries."""

import shlex

from .context import Context
from .files import remove_file_if_exists, write_file_if_changed
from .module_config import ModuleConfig
from .paths import expand_path

USER_APPLICATIONS_DIR = "~/.local/share/applications"
SYSTEM_APPLICATIONS_DIR = "/usr/share/applications"
AUTOSTART_DIR = "~/.config/autostart"


def format_desktop_entry(fields: dict[str, str]) -> str:
    lines = [f"{key}={value}" for key, value in fields.items()]
    return "\n".join(["[Desktop Entry]", *lines]) + "\n"


def find_command_of_desktop_entry(desktop_id: str) -> str | None:
    """The Exec= command (without field codes like %F) of an installed app."""
    for directory in (USER_APPLICATIONS_DIR, SYSTEM_APPLICATIONS_DIR):
        path = expand_path(directory) / desktop_id
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Exec="):
                words = shlex.split(line.removeprefix("Exec="))
                return " ".join(word for word in words if not word.startswith("%"))
    return None


# -- autostart -----------------------------------------------------------------
def apply_autostart_entries(ctx: Context, module: ModuleConfig) -> None:
    """Apply a module's ``autostart:`` section: entry id -> {name, exec} starts
    a program at login, false disables the system's entry of that name (like
    unticking it in Session and Startup), true drops such an override again."""
    changed = False
    for entry_id, entry in module.autostart.items():
        if entry is True:
            changed |= _remove_disabling_override(ctx, entry_id)
        elif entry is False:
            fields = {"Type": "Application", "Name": entry_id, "Hidden": "true"}
            changed |= _write_autostart_entry(ctx, module, entry_id, fields)
        else:
            fields = {"Type": "Application", "Name": entry.get("name", entry_id),
                      "Exec": entry["exec"],
                      "TryExec": entry["exec"].split()[0]}  # ignored while not installed
            changed |= _write_autostart_entry(ctx, module, entry_id, fields)
    if changed:
        ctx.notice("Autostart entries changed; log out and back in to apply.")


def _write_autostart_entry(ctx: Context, module: ModuleConfig, entry_id: str,
                           fields: dict[str, str]) -> bool:
    header = f"# Managed by arch-setup (module {module.name}).\n"
    return write_file_if_changed(ctx, f"{AUTOSTART_DIR}/{entry_id}.desktop",
                                 header + format_desktop_entry(fields))


def _remove_disabling_override(ctx: Context, entry_id: str) -> bool:
    """Only an override that hides the entry; customised ones are kept."""
    path = expand_path(f"{AUTOSTART_DIR}/{entry_id}.desktop")
    if path.is_file() and "Hidden=true" in path.read_text().splitlines():
        return remove_file_if_exists(ctx, path)
    return False
