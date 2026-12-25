"""The shared Base16 palette (``theme.palette`` -> themes/<name>.yaml) and the
templates modules render with it.

Templates use Python string.Template syntax: $base00 ... $base0F give
"#2C2C2C", $base00_hex ... give "2C2C2C", $name is the palette's display name
and $slug its file name; write a literal dollar as $$. Output is
deterministic, and the target file is fully owned by its template.
"""

import re
from pathlib import Path
from string import Template

import yaml

from .context import Context
from .errors import ConfigError
from .files import write_file
from .paths import THEMES_DIR

KEYS = [f"base0{c}" for c in "0123456789ABCDEF"]
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def load_palette(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise ConfigError(f"palette {path} not found")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    palette = data.get("palette") or {}
    missing = [k for k in KEYS if k not in palette]
    bad = [f"{k}={palette[k]}" for k in KEYS if k in palette and not HEX.match(str(palette[k]))]
    if missing or bad:
        raise ConfigError(f"{path}: " + "; ".join(
            filter(None, [missing and f"missing {', '.join(missing)}", bad and f"not #RRGGBB: {', '.join(bad)}"])))
    values = {"name": str(data.get("name", path.stem)), "slug": path.stem, "variant": str(data.get("variant", "dark"))}
    for key in KEYS:
        color = str(palette[key]).upper()
        values[key] = color
        values[f"{key}_hex"] = color[1:]
    return values


def render_template(ctx: Context, template: Path, target) -> bool:
    """Write ``target`` from ``template``, filled with the global palette."""
    name = ctx.config.theme.get("palette")
    if not name:
        raise ConfigError("theme.palette is not set in the global config")
    values = ctx.cached(f"palette:{name}", lambda: load_palette(THEMES_DIR / f"{name}.yaml"))
    if not template.is_file():
        raise ConfigError(f"template {template} not found")
    try:
        content = Template(template.read_text(encoding="utf-8")).substitute(values)
    except (KeyError, ValueError) as error:
        raise ConfigError(f"{template}: bad placeholder {error}") from error
    return write_file(ctx, target, content, mode=0o644)
