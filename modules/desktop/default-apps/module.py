"""Applies the default apps declared by the enabled modules (``default_apps:``).

    default_apps:                       # in the app's own module
      browser: brave-browser.desktop    # category (see mime_types.py) -> .desktop id
      terminal: alacritty               # the terminal's command, not a .desktop id
      text: {id: nvim-terminal, name: Neovim, exec: nvim %F, icon: nvim}
                                        # a terminal program: gets a launcher that
                                        # runs it in the default terminal

A category nobody declares is left alone. ``options.mime`` sets single types.

What it writes (all in your home, nothing system-wide):
  ~/.config/mimeapps.list                 [Default Applications], other entries kept
  ~/.local/share/applications/<id>.desktop  one per launcher
  ~/.local/share/xfce4/helpers/arch-setup-*.desktop + ~/.config/xfce4/helpers.rc
                                          XFCE "preferred applications" (exo-open)
  gsettings org.cinnamon.desktop.default-applications.terminal exec
                                          Nemo's terminal (only inside a desktop session)

Why the launcher: nvim.desktop has Terminal=true, and file managers (gio)
only know a few terminals, so opening a text file from Nemo would fail or pick
xterm. A Terminal=false launcher that runs `<terminal> -e nvim` always works.
"""

import infrastructure as infra

from .mime_types import MIME_TYPES_BY_CATEGORY

MIMEAPPS = "~/.config/mimeapps.list"
XFCE_HELPERS_DIR = "~/.local/share/xfce4/helpers"
XFCE_HELPERS_RC = "~/.config/xfce4/helpers.rc"
NEMO_TERMINAL_SCHEMA = "org.cinnamon.desktop.default-applications.terminal"
FOOTER = "# Managed by arch-setup (module default-apps)\n"


class Module(infra.Module):
    requires = ("xdg-utils",)

    def apply(self):
        apps = dict(self.ctx.config.default_apps)
        self.terminal = apps.pop("terminal", None)
        raise_on_unknown_categories(apps)

        desktop_ids = self.create_launchers_for_terminal_programs(apps)
        self.write_mimeapps_list(desktop_ids)
        self.write_xfce_preferred_applications(desktop_ids)
        self.set_nemo_terminal()

    # -- launchers -----------------------------------------------------------------
    def create_launchers_for_terminal_programs(self, apps: dict) -> dict[str, str]:
        """Returns category -> .desktop id, including the launchers created here."""
        desktop_ids = {}
        for category, app in apps.items():
            if isinstance(app, str):
                desktop_ids[category] = app
            elif self.terminal:
                desktop_ids[category] = self.write_terminal_launcher(app)
            else:
                self.log.warning("no default app for '%s': %s needs a default terminal",
                                 category, app["name"])
        return desktop_ids

    def write_terminal_launcher(self, program: dict) -> str:
        desktop_id = f"{program['id']}.desktop"
        launcher = infra.format_desktop_entry({
            "Type": "Application",
            "Name": program["name"],
            "Exec": f"{self.terminal} -e {program['exec']}",
            "Icon": program.get("icon", "utilities-terminal"),
            "Terminal": "false",
            "NoDisplay": "true",
        })
        infra.write_file_if_changed(self.ctx, f"{infra.USER_APPLICATIONS_DIR}/{desktop_id}",
                                    launcher + FOOTER, mode=0o644)
        return desktop_id

    # -- mimeapps.list -------------------------------------------------------------
    def write_mimeapps_list(self, desktop_ids: dict[str, str]):
        defaults = {mime_type: desktop_id
                    for category, desktop_id in desktop_ids.items()
                    for mime_type in MIME_TYPES_BY_CATEGORY[category]}
        defaults.update(self.options.get("mime") or {})
        if not defaults:
            return
        content = infra.set_ini_values(infra.read_text_or_empty(MIMEAPPS),
                                       "Default Applications", defaults)
        infra.write_file_if_changed(self.ctx, MIMEAPPS, content, backup=True)

    # -- XFCE preferred applications -----------------------------------------------
    def write_xfce_preferred_applications(self, desktop_ids: dict[str, str]):
        commands = {
            "TerminalEmulator": self.terminal,
            "WebBrowser": find_command(desktop_ids.get("browser")),
            "FileManager": find_command(desktop_ids.get("file_manager")),
        }
        helpers = {category: self.write_xfce_helper(category, command)
                   for category, command in commands.items() if command}
        if helpers:
            content = infra.set_ini_values(infra.read_text_or_empty(XFCE_HELPERS_RC), None, helpers)
            infra.write_file_if_changed(self.ctx, XFCE_HELPERS_RC, content)

    def write_xfce_helper(self, category: str, command: str) -> str:
        """Returns the helper's name, as used in helpers.rc."""
        if category == "TerminalEmulator":
            with_parameter = f"{command} -e %s"  # works for alacritty, kitty, xterm, ...
        else:
            with_parameter = f'{command} "%s"'
        helper = infra.format_desktop_entry({
            "NoDisplay": "true",
            "Version": "1.0",
            "Type": "X-XFCE-Helper",
            "X-XFCE-Category": category,
            "Name": command.split()[0],
            "X-XFCE-Commands": command,
            "X-XFCE-CommandsWithParameter": with_parameter,
        })
        name = f"arch-setup-{category.lower()}"
        infra.write_file_if_changed(self.ctx, f"{XFCE_HELPERS_DIR}/{name}.desktop",
                                    helper + FOOTER, mode=0o644)
        return name

    # -- Nemo "Open in Terminal" ---------------------------------------------------
    def set_nemo_terminal(self):
        if not self.terminal:
            return
        if not infra.is_gsettings_available():
            self.log.info("  Nemo terminal not set: needs a desktop session (rerun inside XFCE)")
            return
        changed = infra.set_gsettings_value(self.ctx, NEMO_TERMINAL_SCHEMA, "exec", self.terminal,
                                            describe=f"Nemo terminal = {self.terminal}")
        if changed:
            self.ctx.run(["gsettings", "set", NEMO_TERMINAL_SCHEMA, "exec-arg", "-e"], track=False)


def raise_on_unknown_categories(apps: dict) -> None:
    unknown = set(apps) - set(MIME_TYPES_BY_CATEGORY)
    if unknown:
        raise infra.SetupError(f"default-apps: unknown categories {', '.join(sorted(unknown))} "
                               f"(known: terminal, {', '.join(MIME_TYPES_BY_CATEGORY)})")


def find_command(desktop_id: str | None) -> str | None:
    """The app's command; guessed from its id while it is not installed."""
    if not desktop_id:
        return None
    return infra.find_command_of_desktop_entry(desktop_id) or desktop_id.removesuffix(".desktop")
