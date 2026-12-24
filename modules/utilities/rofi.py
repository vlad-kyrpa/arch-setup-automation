"""Rofi: generated config.rasi + bundled themes.

    handlers:
      - ref: utilities/rofi
        options:
          theme: colloid-dark               # generated (appearance/palette), bundled, or any rofi built-in (rofi-theme-selector)
          font: "JetBrainsMono Nerd Font 12"
          icon_theme: Colloid-Orange-Dark
          modi: "drun,run,window"
          show_icons: true

Bundled themes are the *.rasi files in modules/utilities/rofi/themes/; they
are copied to ~/.local/share/rofi/themes/ (where `@theme "<name>"` finds
them). Drop another .rasi there to add one. Writes ~/.config/rofi/config.rasi.
"""

import infrastructure as infra

CONFIG = "~/.config/rofi/config.rasi"
THEMES = "~/.local/share/rofi/themes"


def _rasi(value) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else f'"{value}"'


class Handler(infra.Handler):
    description = "rofi: config.rasi + bundled themes"
    requires = ("rofi",)

    def apply(self):
        for src in sorted((self.dir / "rofi" / "themes").glob("*.rasi")):
            infra.copy_file(self.ctx, src, f"{THEMES}/{src.name}", mode=0o644)

        settings = {
            "modi": self.options.get("modi", "drun,run,window"),
            "show-icons": self.options.get("show_icons", True),
            "icon-theme": self.options.get("icon_theme", "Colloid-Orange-Dark"),
            "font": self.options.get("font", "JetBrainsMono Nerd Font 12"),
            "drun-display-format": "{name}",
        }
        body = "\n".join(f"    {key}: {_rasi(value)};" for key, value in settings.items())
        theme = self.options.get("theme", "colloid-dark")
        content = (f"// Managed by arch-setup (modules/utilities/rofi.py); edit config.yaml instead.\n"
                   f"configuration {{\n{body}\n}}\n\n@theme \"{theme}\"\n")
        infra.write_file(self.ctx, CONFIG, content, mode=0o644, backup=True)
