"""Desktop theme: GTK, window borders, icons, cursor and dark/light preference.

    handlers:
      - ref: appearance/theme
        requires: [catppuccin-gtk-theme-mocha]     # whatever package provides the theme
        options:
          gtk: catppuccin-mocha-blue-standard+default   # dir in /usr/share/themes or ~/.themes
          xfwm4: catppuccin-mocha-blue-standard+default # window borders; default = same as gtk
          icons: Papirus-Dark
          cursor: catppuccin-mocha-dark-cursors
          cursor_size: 24
          dark: true                                    # GTK4/libadwaita + apps that ask the portal
          gtk4: true                                    # link the theme's gtk-4.0 into ~/.config/gtk-4.0

What it sets:
  xfconf xsettings /Net/ThemeName, /Net/IconThemeName, /Gtk/CursorThemeName,
         /Gtk/CursorSize; xfwm4 /general/theme      (needs a running XFCE session)
  gsettings org.gnome.desktop.interface gtk-theme, icon-theme, cursor-theme,
         color-scheme                               (GTK4 apps, portals, Brave)
  ~/.icons/default/index.theme                      cursor for non-XFCE windows
  ~/.config/gtk-4.0/{gtk.css,gtk-dark.css,assets}   libadwaita apps follow the theme

Switching themes = change these names (and the package in the group).
"""

import shutil

import infrastructure as infra

THEME_DIRS = ("/usr/share/themes", "~/.themes", "~/.local/share/themes")


def find_theme(name: str):
    for base in THEME_DIRS:
        path = infra.expand_path(base) / name
        if path.is_dir():
            return path
    return None


class Handler(infra.Handler):
    description = "desktop theme: GTK, xfwm4, icons, cursor, dark mode"

    def apply(self):
        o = self.options
        gtk, icons, cursor = o.get("gtk"), o.get("icons"), o.get("cursor")
        xfwm4 = o.get("xfwm4", gtk)
        dark = bool(o.get("dark", True))
        size = int(o.get("cursor_size", 24))

        if gtk and not self.dry_run and find_theme(gtk) is None:
            self.log.warning("GTK theme '%s' not found in %s", gtk, ", ".join(THEME_DIRS))

        if cursor:
            infra.write_file(self.ctx, "~/.icons/default/index.theme",
                             f"[Icon Theme]\nName=Default\nInherits={cursor}\n", mode=0o644)
        if gtk and o.get("gtk4", True):
            self.link_gtk4(gtk)

        self.gsettings(gtk, icons, cursor, size, dark)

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
