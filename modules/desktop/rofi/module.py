"""Rofi: generated config.rasi + bundled themes.

    options:
      theme: colloid-dark               # global palette (templates/colors.rasi), one from
                                        # themes/, or a rofi built-in
      font: "JetBrainsMono Nerd Font 12"
      icon_theme: Colloid-Orange-Dark
      modi: "drun,run,window"
      show_icons: true

Bundled themes are the *.rasi files in modules/desktop/rofi/themes/; they
are copied to ~/.local/share/rofi/themes/ (where `@theme "<name>"` finds
them). Drop another .rasi there to add one. Writes ~/.config/rofi/config.rasi.
"""

import infrastructure as infra

CONFIG = "~/.config/rofi/config.rasi"
THEMES = "~/.local/share/rofi/themes"


class Module(infra.Module):
    requires = ("rofi",)

    def apply(self):
        self.install_themes()
        self.write_config()

    def install_themes(self):
        for theme_file in sorted((self.dir / "themes").glob("*.rasi")):
            infra.copy_file_if_changed(self.ctx, theme_file, f"{THEMES}/{theme_file.name}",
                                       mode=0o644)
        self.write_file_from_palette_template("templates/colors.rasi",
                                              f"{THEMES}/{self.theme['palette']}.rasi")

    def write_config(self):
        content = infra.render_template(self.dir / "templates/config.rasi", {
            "modi": self.options.get("modi", "drun,run,window"),
            "show_icons": "true" if self.options.get("show_icons", True) else "false",
            "icon_theme": self.options.get("icon_theme", "Adwaita"),
            "font": self.options.get("font", "JetBrainsMono Nerd Font 12"),
            "theme": self.options.get("theme", self.theme["palette"]),
        })
        infra.write_file_if_changed(self.ctx, CONFIG, content, mode=0o644, backup=True)
