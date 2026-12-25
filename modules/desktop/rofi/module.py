"""Rofi: generated config.rasi + bundled themes.

    options:
      theme: colloid-dark               # global palette (templates/colors.rasi), bundled, or any rofi built-in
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


def _rasi(value) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else f'"{value}"'


class Module(infra.Module):
    requires = ("rofi",)

    def apply(self):
        for src in sorted((self.dir / "themes").glob("*.rasi")):
            infra.copy_file(self.ctx, src, f"{THEMES}/{src.name}", mode=0o644)
        self.render("templates/colors.rasi", f"{THEMES}/{self.theme['palette']}.rasi")

        settings = {
            "modi": self.options.get("modi", "drun,run,window"),
            "show-icons": self.options.get("show_icons", True),
            "icon-theme": self.options.get("icon_theme", "Adwaita"),
            "font": self.options.get("font", "JetBrainsMono Nerd Font 12"),
            "drun-display-format": "{name}",
        }
        body = "\n".join(f"    {key}: {_rasi(value)};" for key, value in settings.items())
        theme = self.options.get("theme", self.theme["palette"])
        content = ("// Managed by arch-setup (module rofi); edit its config.yaml instead.\n"
                   f"configuration {{\n{body}\n}}\n\n@theme \"{theme}\"\n")
        infra.write_file(self.ctx, CONFIG, content, mode=0o644, backup=True)
