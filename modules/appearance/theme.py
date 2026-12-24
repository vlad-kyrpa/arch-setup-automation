"""Desktop theme: GTK, window borders, icons, cursor and dark/light preference.

    handlers:
      - ref: appearance/theme
        options:
          gtk: Colloid-Orange-Dark                     # dir in /usr/share/themes or ~/.themes
          xfwm4: Colloid-Orange-Dark                   # window borders; default = same as gtk
          icons: Colloid-Orange-Dark
          cursor: Bibata-Modern-Classic
          cursor_size: 24
          dark: true                                    # GTK4/libadwaita + apps that ask the portal
          gtk4: true                                    # link the theme's gtk-4.0 into ~/.config/gtk-4.0
          qt: gtk3                                      # Qt apps copy the GTK theme; "" leaves Qt alone

What it sets:
  xfconf xsettings /Net/ThemeName, /Net/IconThemeName, /Gtk/CursorThemeName,
         /Gtk/CursorSize; xfwm4 /general/theme      (needs a running XFCE session)
  gsettings org.gnome.desktop.interface gtk-theme, icon-theme, cursor-theme,
         color-scheme                               (GTK4 apps, portals, Brave)
  ~/.icons/default/index.theme                      cursor for non-XFCE windows
  ~/.config/gtk-4.0/{gtk.css,gtk-dark.css,assets}   libadwaita apps follow the theme
  /etc/environment QT_QPA_PLATFORMTHEME=gtk3        Qt apps (VLC, OBS, Telegram) follow it too

Switching themes = change these names (and what appearance/theme-files installs).
"""

import shutil

import infrastructure as infra

THEME_DIRS = ("/usr/share/themes", "~/.themes", "~/.local/share/themes")
ENVIRONMENT = "/etc/environment"


def find_theme(name: str):
    for base in THEME_DIRS:
        path = infra.expand_path(base) / name
        if path.is_dir():
            return path
    return None


def has_window_buttons(name: str) -> bool:
    """Some packages ship an xfwm4 folder without the button images; windows
    then have no title bar controls at all."""
    theme = find_theme(name)
    return theme is not None and any((theme / "xfwm4").glob("close-active.*"))


class Handler(infra.Handler):
    description = "desktop theme: GTK, xfwm4, icons, cursor, dark mode"

    def apply(self):
        o = self.options
        gtk, icons, cursor = o.get("gtk"), o.get("icons"), o.get("cursor")
        xfwm4 = o.get("xfwm4", gtk)
        dark = bool(o.get("dark", True))
        size = int(o.get("cursor_size", 24))

        if gtk and not self.dry_run and find_theme(gtk) is None:
            raise infra.SetupError(f"GTK theme '{gtk}' not found in {', '.join(THEME_DIRS)}; keeping the current theme")
        if xfwm4 and not self.dry_run and not has_window_buttons(xfwm4):
            self.log.warning("xfwm4 theme '%s' has no window button images, using 'Default' borders", xfwm4)
            xfwm4 = "Default"

        if cursor:
            infra.write_file(self.ctx, "~/.icons/default/index.theme",
                             f"[Icon Theme]\nName=Default\nInherits={cursor}\n", mode=0o644)
        if gtk and o.get("gtk4", True):
            self.link_gtk4(gtk)

        self.gsettings(gtk, icons, cursor, size, dark)
        qt = o.get("qt", "gtk3")
        if qt:
            self.set_environment("QT_QPA_PLATFORMTHEME", qt)

        if not (shutil.which("xfconf-query") and infra.has_desktop_session()):
            self.ctx.notice("Theme: xfconf part skipped (no XFCE session). Rerun ./setup.sh from a terminal inside XFCE.")
            return
        settings = [
            ("xsettings", "/Net/ThemeName", gtk),
            ("xsettings", "/Net/IconThemeName", icons),
            ("xsettings", "/Gtk/CursorThemeName", cursor),
            ("xsettings", "/Gtk/CursorSize", size if cursor else None),
            ("xfwm4", "/general/theme", xfwm4),
        ]
        for channel, prop, value in settings:
            if value is not None and value != "":
                infra.xfconf_set(self.ctx, channel, prop, value)

    def set_environment(self, key: str, value: str):
        """Set KEY=value in /etc/environment (read by PAM for every login),
        replacing an existing KEY= line."""
        path = infra.expand_path(ENVIRONMENT)
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        wanted = f"{key}={value}"
        if wanted in lines:
            return
        lines = [line for line in lines if not line.strip().startswith(f"{key}=")] + [wanted]
        if infra.write_file(self.ctx, path, "\n".join(lines) + "\n", sudo=True, mode=0o644, backup=True):
            self.ctx.notice(f"{key}={value} set in {ENVIRONMENT}; log out and back in for Qt apps to follow it.")

    def link_gtk4(self, gtk: str):
        source = find_theme(gtk)
        if source is None or not (source / "gtk-4.0").is_dir():
            if not self.dry_run:
                self.log.info("  %s has no gtk-4.0 folder; libadwaita apps keep their default look", gtk)
            return
        for name in ("gtk.css", "gtk-dark.css", "assets"):
            if (source / "gtk-4.0" / name).exists():
                infra.symlink(self.ctx, source / "gtk-4.0" / name, f"~/.config/gtk-4.0/{name}")

    def gsettings(self, gtk, icons, cursor, size, dark):
        if not shutil.which("gsettings") or not infra.has_desktop_session():
            return
        schema = "org.gnome.desktop.interface"
        wanted = {"gtk-theme": gtk, "icon-theme": icons, "cursor-theme": cursor,
                  "cursor-size": size if cursor else None,
                  "color-scheme": "prefer-dark" if dark else "default"}
        for key, value in wanted.items():
            if value is None or value == "":
                continue
            current = self.ctx.query(["gsettings", "get", schema, key])
            if current.returncode != 0:
                return  # schema missing (gsettings-desktop-schemas not installed)
            if current.stdout.strip().strip("'") != str(value):
                self.ctx.run(["gsettings", "set", schema, key, str(value)], describe=f"gsettings {key} = {value}")
