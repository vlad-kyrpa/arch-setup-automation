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


class Module(infra.Module):
    requires = ("alacritty",)

    def apply(self):
        available = {p.stem: p for p in sorted((self.dir / "themes").glob("*.toml"))}
        for src in available.values():
            infra.copy_file(self.ctx, src, f"{THEMES}/{src.name}", mode=0o644)

        self.render("templates/colors.toml", f"{THEMES}/{self.theme['palette']}.toml")

        theme = self.options.get("theme", self.theme["palette"])
        if theme and theme not in available and not self.dry_run \
                and not infra.expand_path(f"{THEMES}/{theme}.toml").is_file():
            self.log.warning("alacritty theme '%s' not found in %s (bundled: %s)", theme, THEMES, ", ".join(available))
        font = self.options.get("font") or {}
        padding = self.options.get("padding") or {"x": 8, "y": 8}

        lines = ["# Managed by arch-setup (modules/alacritty); edit its config.yaml instead.", ""]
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
