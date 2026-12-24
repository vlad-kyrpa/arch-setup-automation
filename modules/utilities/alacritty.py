"""Alacritty: generated alacritty.toml + bundled color themes.

    handlers:
      - ref: utilities/alacritty
        options:
          theme: catppuccin-mocha           # modules/utilities/alacritty/themes/<theme>.toml; "" = alacritty defaults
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


class Handler(infra.Handler):
    description = "alacritty: alacritty.toml + bundled themes"
    requires = ("alacritty",)

    def apply(self):
        available = {p.stem: p for p in sorted((self.dir / "alacritty" / "themes").glob("*.toml"))}
        for src in available.values():
            infra.copy_file(self.ctx, src, f"{THEMES}/{src.name}", mode=0o644)

        theme = self.options.get("theme", "catppuccin-mocha")
        if theme and theme not in available:
            raise infra.SetupError(f"alacritty theme '{theme}' not found (bundled: {', '.join(available)})")
        font = self.options.get("font") or {}
        padding = self.options.get("padding") or {"x": 8, "y": 8}

        lines = ["# Managed by arch-setup (modules/utilities/alacritty.py); edit config.yaml instead.", ""]
        if theme:
            lines += ["[general]", f'import = ["{THEMES}/{theme}.toml"]', ""]
        lines += [
            "[window]",
            f"opacity = {float(self.options.get('opacity', 1.0))}",
            f"padding = {{ x = {int(padding.get('x', 8))}, y = {int(padding.get('y', 8))} }}",
            "dynamic_padding = true",
            "",
            "[font]",
            f"size = {float(font.get('size', 11))}",
            f'normal = {{ family = "{font.get("family", "JetBrainsMono Nerd Font")}" }}',
            "",
        ]
        extra = (self.options.get("extra") or "").strip()
        if extra:
            lines += [extra, ""]
        infra.write_file(self.ctx, CONFIG, "\n".join(lines), mode=0o644, backup=True)
