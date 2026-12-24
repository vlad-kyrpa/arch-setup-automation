"""Render app color configs from one shared Base16 palette.

    handlers:
      - ref: appearance/palette
        options:
          palette: themes/colloid-dark.yaml     # relative to the repo
          outputs:                              # template (themes/templates/<name>) -> target
            alacritty.toml: ~/.config/alacritty/themes/colloid-dark.toml
            rofi.rasi: ~/.local/share/rofi/themes/colloid-dark.rasi
            gtk-panel.css: ~/.config/gtk-3.0/gtk.css

Templates use Python string.Template syntax: $base00 ... $base0F give
"#2C2C2C", $base00_hex ... give "2C2C2C", $name is the palette name; write
a literal dollar as $$. Output is deterministic, and only the target files
are written (each is fully owned by its template). To theme a new app: add a
template, add it to `outputs`, and point the app's config at the target.

List the handler more than once to render a template later in the run (e.g.
Neovim after LazyVim has created ~/.config/nvim).
"""

import re
from string import Template

import yaml

import infrastructure as infra

TEMPLATES = infra.REPO_DIR / "themes" / "templates"
KEYS = [f"base0{c}" for c in "0123456789ABCDEF"]
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def load_palette(path) -> dict[str, str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    palette = data.get("palette") or {}
    missing = [k for k in KEYS if k not in palette]
    bad = [f"{k}={palette[k]}" for k in KEYS if k in palette and not HEX.match(str(palette[k]))]
    if missing or bad:
        raise infra.ConfigError(f"{path}: " + "; ".join(
            filter(None, [missing and f"missing {', '.join(missing)}", bad and f"not #RRGGBB: {', '.join(bad)}"])))
    values = {"name": str(data.get("name", path.stem)), "variant": str(data.get("variant", "dark"))}
    for key in KEYS:
        color = str(palette[key]).upper()
        values[key] = color
        values[f"{key}_hex"] = color[1:]
    return values


class Handler(infra.Handler):
    description = "render app color configs from the shared palette"

    def apply(self):
        path = infra.REPO_DIR / self.options.get("palette", "themes/colloid-dark.yaml")
        if not path.is_file():
            raise infra.ConfigError(f"palette {path} not found")
        values = load_palette(path)
        # e.g. ~/.config/nvim/lua/config/lazy.lua: don't create a half config
        # that would make the LazyVim handler refuse the folder later.
        needs = self.options.get("only_if_exists")
        if needs and not self.dry_run and not infra.expand_path(needs).exists():
            raise infra.Skip(f"{needs} does not exist yet")
        for template_name, target in (self.options.get("outputs") or {}).items():
            template = TEMPLATES / template_name
            if not template.is_file():
                raise infra.ConfigError(f"theme template {template} not found")
            try:
                content = Template(template.read_text(encoding="utf-8")).substitute(values)
            except (KeyError, ValueError) as exc:
                raise infra.ConfigError(f"{template}: bad placeholder {exc}") from exc
            infra.write_file(self.ctx, target, content, mode=0o644)
