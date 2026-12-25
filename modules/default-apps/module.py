"""Applies the default apps declared by the enabled modules (``default_apps:``).

    default_apps:                       # in the app's own module
      browser: brave-browser.desktop    # category (see CATEGORIES below) -> .desktop id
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

import shutil

import infrastructure as infra

from .utils import APPLICATIONS, desktop_command, merge_ini

MIMEAPPS = "~/.config/mimeapps.list"
HELPERS_DIR = "~/.local/share/xfce4/helpers"
HELPERS_RC = "~/.config/xfce4/helpers.rc"

CATEGORIES: dict[str, list[str]] = {
    "browser": ["x-scheme-handler/http", "x-scheme-handler/https", "x-scheme-handler/about",
                "x-scheme-handler/unknown", "text/html", "application/xhtml+xml"],
    "file_manager": ["inode/directory"],
    "video": ["video/mp4", "video/x-matroska", "video/webm", "video/x-msvideo", "video/quicktime",
              "video/mpeg", "video/ogg", "video/x-flv", "video/3gpp"],
    "audio": ["audio/mpeg", "audio/flac", "audio/ogg", "audio/x-vorbis+ogg", "audio/opus", "audio/wav",
              "audio/x-wav", "audio/mp4", "audio/aac", "audio/x-m4a"],
    "image": ["image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/tiff",
              "image/avif", "image/svg+xml"],
    "pdf": ["application/pdf"],
    "archive": ["application/zip", "application/x-7z-compressed", "application/x-tar", "application/gzip",
                "application/x-compressed-tar", "application/x-xz-compressed-tar",
                "application/x-bzip2-compressed-tar", "application/zstd", "application/vnd.rar"],
    "text": ["text/plain", "text/markdown", "text/x-log", "text/csv", "application/json", "application/xml",
             "application/x-yaml", "application/toml", "application/x-shellscript", "text/x-python",
             "text/x-csrc", "text/x-chdr", "text/x-c++src", "text/javascript", "application/javascript",
             "text/x-lua", "text/x-go", "text/rust", "text/css"],
}

# XFCE helper category -> apps key that provides the command.
HELPER_CATEGORIES = {"WebBrowser": "browser", "FileManager": "file_manager", "TerminalEmulator": None}


class Module(infra.Module):
    requires = ("xdg-utils",)

    def apply(self):
        apps = dict(self.ctx.config.default_apps)
        self.terminal = apps.pop("terminal", None)
        unknown = set(apps) - set(CATEGORIES)
        if unknown:
            raise infra.SetupError(f"default-apps: unknown categories {', '.join(sorted(unknown))} "
                                   f"(known: terminal, {', '.join(CATEGORIES)})")
        apps = self.write_launchers(apps)
        self.write_mimeapps(apps)
        self.write_xfce_helpers(apps)
        self.set_nemo_terminal()

    # -- launchers ---------------------------------------------------------------
    def write_launchers(self, apps: dict) -> dict[str, str]:
        """Create launchers for terminal programs; return category -> .desktop id."""
        resolved = {}
        for category, entry in apps.items():
            if isinstance(entry, str):
                resolved[category] = entry
                continue
            if not self.terminal:
                self.log.warning("no default app for '%s': %s needs a default terminal", category, entry["name"])
                continue
            content = "\n".join([
                "[Desktop Entry]",
                "Type=Application",
                f"Name={entry['name']}",
                f"Exec={self.terminal} -e {entry['exec']}",
                f"Icon={entry.get('icon', 'utilities-terminal')}",
                "Terminal=false",
                "NoDisplay=true",
                "# Managed by arch-setup (modules/default-apps)",
            ]) + "\n"
            infra.write_file(self.ctx, f"{APPLICATIONS}/{entry['id']}.desktop", content, mode=0o644)
            resolved[category] = f"{entry['id']}.desktop"
        return resolved

    # -- mimeapps.list -------------------------------------------------------------
    def write_mimeapps(self, apps: dict):
        defaults = {mime: desktop for category, desktop in apps.items()
                    for mime in CATEGORIES[category]}
        defaults.update(self.options.get("mime") or {})
        if not defaults:
            return
        path = infra.expand_path(MIMEAPPS)
        current = path.read_text(encoding="utf-8") if path.exists() else ""
        infra.write_file(self.ctx, path, merge_ini(current, "Default Applications", defaults), backup=True)

    # -- XFCE preferred applications ---------------------------------------------
    def write_xfce_helpers(self, apps: dict):
        commands = {"TerminalEmulator": self.terminal}
        for category, key in HELPER_CATEGORIES.items():
            if key and apps.get(key):
                commands[category] = desktop_command(apps[key]) or apps[key].removesuffix(".desktop")
        rc = {}
        for category, command in commands.items():
            if not command:
                continue
            name = f"arch-setup-{category.lower()}"
            with_param = f'{command} "%s"'
            if category == "TerminalEmulator":
                with_param = f"{command} -e %s"   # works for alacritty, kitty, xterm, ...
            content = "\n".join([
                "[Desktop Entry]",
                "NoDisplay=true",
                "Version=1.0",
                "Type=X-XFCE-Helper",
                f"X-XFCE-Category={category}",
                f"Name={command.split()[0]}",
                f"X-XFCE-Commands={command}",
                f"X-XFCE-CommandsWithParameter={with_param}",
                "# Managed by arch-setup (modules/default-apps)",
            ]) + "\n"
            infra.write_file(self.ctx, f"{HELPERS_DIR}/{name}.desktop", content, mode=0o644)
            rc[category] = name
        if rc:
            path = infra.expand_path(HELPERS_RC)
            current = path.read_text(encoding="utf-8") if path.exists() else ""
            infra.write_file(self.ctx, path, merge_ini(current, None, rc))

    # -- Nemo "Open in Terminal" ---------------------------------------------------
    def set_nemo_terminal(self):
        terminal = self.terminal
        if not terminal or not shutil.which("gsettings"):
            return
        if not infra.has_desktop_session():
            self.log.info("  Nemo terminal not set: needs a desktop session (rerun inside XFCE)")
            return
        schema = "org.cinnamon.desktop.default-applications.terminal"
        current = self.ctx.query(["gsettings", "get", schema, "exec"])
        if current.returncode != 0:
            return  # schema not installed (no nemo / cinnamon-desktop yet)
        if current.stdout.strip().strip("'") != terminal:
            self.ctx.run(["gsettings", "set", schema, "exec", terminal], describe=f"Nemo terminal = {terminal}")
            self.ctx.run(["gsettings", "set", schema, "exec-arg", "-e"], track=False)
