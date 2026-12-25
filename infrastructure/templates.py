"""Config files rendered from templates, optionally with the shared color palette.

Templates use Python string.Template syntax: $key inserts a value, $$ is a
literal dollar. The palette (``theme.palette`` -> themes/<name>.yaml) provides
$base00 ... $base0F ("#2C2C2C"), $base00_hex ... ("2C2C2C"), $name (its display
name) and $slug (its file name).
"""

import re
from pathlib import Path
from string import Template

import yaml

from .context import Context
from .errors import ConfigError
from .paths import THEMES_DIR

COLOR_KEYS = [f"base0{digit}" for digit in "0123456789ABCDEF"]
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def render_template(template: Path, values: dict[str, object]) -> str:
    """The text of ``template`` with every $key replaced. Unknown keys are an error."""
    if not template.is_file():
        raise ConfigError(f"template {template} not found")
    try:
        return Template(template.read_text(encoding="utf-8")).substitute(values)
    except (KeyError, ValueError) as error:
        raise ConfigError(f"{template}: bad placeholder {error}") from error


def load_global_palette(ctx: Context) -> dict[str, str]:
    """The template values of the palette named by ``theme.palette``."""
    name = ctx.config.theme.get("palette")
    if not name:
        raise ConfigError("theme.palette is not set in the global config")
    return ctx.cached(f"palette:{name}", lambda: _load_palette(THEMES_DIR / f"{name}.yaml"))


def _load_palette(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise ConfigError(f"palette {path} not found")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    colors = data.get("palette") or {}
    _raise_on_bad_colors(colors, path)
    values = {"name": str(data.get("name", path.stem)), "slug": path.stem,
              "variant": str(data.get("variant", "dark"))}
    for key in COLOR_KEYS:
        color = str(colors[key]).upper()
        values[key] = color
        values[f"{key}_hex"] = color.removeprefix("#")
    return values


def _raise_on_bad_colors(colors: dict, path: Path) -> None:
    problems = []
    missing = [key for key in COLOR_KEYS if key not in colors]
    if missing:
        problems.append(f"missing {', '.join(missing)}")
    malformed = [f"{key}={colors[key]}" for key in COLOR_KEYS
                 if key in colors and not HEX_COLOR.match(str(colors[key]))]
    if malformed:
        problems.append(f"not #RRGGBB: {', '.join(malformed)}")
    if problems:
        raise ConfigError(f"{path}: {'; '.join(problems)}")
