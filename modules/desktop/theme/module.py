"""Desktop theme: GTK, window borders, icons, cursor and dark/light preference.

The names come from the global config (config.yaml -> theme).
  files  downloads and builds them if they are Colloid / Bibata (installer.py)
  apply  selects them on the desktop

What `apply` sets:
  xfconf xsettings /Net/ThemeName, /Net/IconThemeName, /Gtk/CursorThemeName,
         /Gtk/CursorSize; xfwm4 /general/theme      (needs a running XFCE session)
  gsettings org.gnome.desktop.interface gtk-theme, icon-theme, cursor-theme,
         color-scheme                               (GTK4 apps, portals, Brave)
  ~/.icons/default/index.theme                      cursor for non-XFCE windows
  ~/.config/gtk-4.0/{gtk.css,gtk-dark.css,assets}   libadwaita apps follow the theme
  /etc/environment QT_QPA_PLATFORMTHEME=gtk3        Qt apps (VLC, OBS, Telegram) follow it too

Switching themes = change the global names.
"""

from pathlib import Path

import infrastructure as infra

from .installer import ThemeInstaller

THEME_DIRS = ("/usr/share/themes", "~/.themes", "~/.local/share/themes")
GTK4_FILES = ("gtk.css", "gtk-dark.css", "assets")
INTERFACE_SCHEMA = "org.gnome.desktop.interface"


def find_installed_theme(name: str) -> Path | None:
    for base in THEME_DIRS:
        path = infra.expand_path(base) / name
        if path.is_dir():
            return path
    return None


def has_window_button_images(name: str) -> bool:
    """Some packages ship an xfwm4 folder without the button images; windows
    then have no title bar controls at all."""
    theme = find_installed_theme(name)
    return theme is not None and any((theme / "xfwm4").glob("close-active.*"))


class Module(infra.Module):
    steps = ("files", "apply")

    def files(self):
        self.skip_step_unless_packages_installed("git", "sassc")
        ThemeInstaller(self.ctx, self.theme, self.options.get("sources") or {}).run()

    def apply(self):
        self.read_theme_names()
        self.raise_if_gtk_theme_is_missing()
        self.set_default_cursor()
        self.link_gtk4_theme()
        self.set_gsettings()
        self.set_qt_platform_theme()
        self.set_xfce_theme()

    def read_theme_names(self):
        self.gtk = self.theme.get("gtk")
        self.window_borders = self.theme.get("xfwm4", self.gtk)
        self.icons = self.theme.get("icons")
        cursor = self.theme.get("cursor") or {}
        self.cursor = cursor.get("name")
        self.cursor_size = int(cursor.get("size", 24)) if self.cursor else None

    def raise_if_gtk_theme_is_missing(self):
        if self.gtk and not self.dry_run and find_installed_theme(self.gtk) is None:
            raise infra.SetupError(f"GTK theme '{self.gtk}' not found in {', '.join(THEME_DIRS)}; "
                                   "keeping the current theme")

    def set_default_cursor(self):
        if self.cursor:
            infra.write_file_if_changed(
                self.ctx, "~/.icons/default/index.theme",
                f"[Icon Theme]\nName=Default\nInherits={self.cursor}\n", mode=0o644)

    def link_gtk4_theme(self):
        """libadwaita apps ignore the GTK theme setting, but load these files."""
        if not self.gtk or not self.options.get("gtk4", True):
            return
        theme = find_installed_theme(self.gtk)
        if theme is None or not (theme / "gtk-4.0").is_dir():
            if not self.dry_run:
                self.log.info("  %s has no gtk-4.0 folder; libadwaita apps keep "
                              "their default look", self.gtk)
            return
        for name in GTK4_FILES:
            if (theme / "gtk-4.0" / name).exists():
                infra.create_symlink(self.ctx, theme / "gtk-4.0" / name,
                                     f"~/.config/gtk-4.0/{name}")

    def set_gsettings(self):
        if not infra.is_gsettings_available():
            return
        prefers_dark = self.theme.get("dark", True)
        settings = {
            "gtk-theme": self.gtk,
            "icon-theme": self.icons,
            "cursor-theme": self.cursor,
            "cursor-size": self.cursor_size,
            "color-scheme": "prefer-dark" if prefers_dark else "default",
        }
        for key, value in settings.items():
            if value:
                infra.set_gsettings_value(self.ctx, INTERFACE_SCHEMA, key, value)

    def set_qt_platform_theme(self):
        platform_theme = self.options.get("qt", "gtk3")
        if platform_theme and infra.set_login_environment_variable(
                self.ctx, "QT_QPA_PLATFORMTHEME", platform_theme):
            self.ctx.notice(f"QT_QPA_PLATFORMTHEME={platform_theme} set in /etc/environment; "
                            "log out and back in for Qt apps to follow it.")

    def set_xfce_theme(self):
        window_borders = self.choose_usable_window_borders()
        if not infra.is_xfconf_available():
            self.ctx.notice("Theme: xfconf part skipped (no XFCE session). "
                            "Rerun ./setup.sh from a terminal inside XFCE.")
            return
        settings = [
            ("xsettings", "/Net/ThemeName", self.gtk),
            ("xsettings", "/Net/IconThemeName", self.icons),
            ("xsettings", "/Gtk/CursorThemeName", self.cursor),
            ("xsettings", "/Gtk/CursorSize", self.cursor_size),
            ("xfwm4", "/general/theme", window_borders),
        ]
        for channel, prop, value in settings:
            if value:
                infra.set_xfconf_property(self.ctx, channel, prop, value)

    def choose_usable_window_borders(self) -> str | None:
        name = self.window_borders
        if not name or self.dry_run or has_window_button_images(name):
            return name
        self.log.warning("xfwm4 theme '%s' has no window button images, "
                         "using 'Default' borders", name)
        return "Default"
