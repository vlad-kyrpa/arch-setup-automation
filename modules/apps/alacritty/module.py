"""Alacritty: generated alacritty.toml + bundled color themes.

    options:
      theme: colloid-dark               # ~/.config/alacritty/themes/<theme>.toml: bundled
                                        # (themes/ in this folder) or the global palette
                                        # (templates/colors.toml); "" = alacritty defaults
      font: {family: "JetBrainsMono Nerd Font", size: 11}
      opacity: 1.0
      padding: {x: 8, y: 8}
      extra: |                          # raw TOML appended as-is (optional)
        [cursor]
        style = { shape = "Beam", blinking = "On" }

Themes are copied to ~/.config/alacritty/themes/ and imported from
~/.config/alacritty/alacritty.toml. Drop another <name>.toml (e.g. from
https://github.com/alacritty/alacritty-theme) into the themes folder to add one.
"""

import infrastructure as infra

CONFIG = "~/.config/alacritty/alacritty.toml"
THEMES = "~/.config/alacritty/themes"


HEADER = "# Managed by arch-setup (module alacritty); edit its config.yaml instead."


class Module(infra.Module):
    requires = ("alacritty",)

    def apply(self):
        self.install_themes()
        self.write_config()

    def install_themes(self):
        for theme_file in sorted((self.dir / "themes").glob("*.toml")):
            infra.copy_file_if_changed(self.ctx, theme_file, f"{THEMES}/{theme_file.name}",
                                       mode=0o644)
        self.write_file_from_palette_template("templates/colors.toml",
                                              f"{THEMES}/{self.theme['palette']}.toml")

    def write_config(self):
        theme = self.options.get("theme", self.theme["palette"])
        self.warn_if_theme_is_missing(theme)
        sections = [
            HEADER,
            self.format_general_section(theme),
            self.format_window_section(),
            self.format_font_section(),
            (self.options.get("extra") or "").strip(),
        ]
        content = "\n\n".join(section for section in sections if section) + "\n"
        infra.write_file_if_changed(self.ctx, CONFIG, content, mode=0o644, backup=True)

    def warn_if_theme_is_missing(self, theme: str):
        is_installed = infra.expand_path(f"{THEMES}/{theme}.toml").is_file()
        if theme and not is_installed and not self.dry_run:
            self.log.warning("alacritty theme '%s' not found in %s", theme, THEMES)

    # -- sections of alacritty.toml ------------------------------------------------
    def format_general_section(self, theme: str) -> str:
        if not theme:
            return ""
        return f'[general]\nimport = ["{THEMES}/{theme}.toml"]'

    def format_window_section(self) -> str:
        opacity = float(self.options.get("opacity", 1.0))
        padding = self.options.get("padding") or {}
        x, y = int(padding.get("x", 8)), int(padding.get("y", 8))
        return "\n".join([
            "[window]",
            f"opacity = {opacity}",
            f"padding = {{ x = {x}, y = {y} }}",
            "dynamic_padding = true",
        ])

    def format_font_section(self) -> str:
        font = self.options.get("font") or {}
        size = float(font.get("size", 11))
        family = font.get("family", "JetBrainsMono Nerd Font")
        return "\n".join([
            "[font]",
            f"size = {size}",
            f'normal = {{ family = "{family}" }}',
        ])
