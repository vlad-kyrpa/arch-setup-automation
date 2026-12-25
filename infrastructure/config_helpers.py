"""Reading, merging and checking raw YAML values. Knows nothing about their meaning."""

import copy
import re
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

THEME_REFERENCE = re.compile(r"\$\{(theme(?:\.[\w-]+)+)\}")


def read_yaml_mapping(path: Path) -> dict:
    try:
        content = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except yaml.YAMLError as error:
        raise ConfigError(f"{path}: invalid YAML: {error}") from None
    if not isinstance(content, dict):
        raise ConfigError(f"{path}: top level must be a mapping")
    return content


def merge_mappings_recursively(base: dict, override: dict) -> dict:
    """``base`` with the values of ``override`` on top. Lists are replaced, not merged."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_mappings_recursively(result[key], value)
        else:
            result[key] = value
    return result


def replace_theme_references(value, theme: dict, where: str):
    """Replace ``${theme.a.b}`` in every string inside ``value``. A string that is
    only a reference takes the referenced value with its type (bool, mapping...)."""
    if isinstance(value, dict):
        return {key: replace_theme_references(item, theme, f"{where}.{key}")
                for key, item in value.items()}
    if isinstance(value, list):
        return [replace_theme_references(item, theme, f"{where}[{index}]")
                for index, item in enumerate(value)]
    if not isinstance(value, str):
        return value

    whole_string = THEME_REFERENCE.fullmatch(value)
    if whole_string:
        return _look_up_theme_value(whole_string.group(1), theme, where)
    return THEME_REFERENCE.sub(
        lambda match: str(_look_up_theme_value(match.group(1), theme, where)), value)


def _look_up_theme_value(reference: str, theme: dict, where: str):
    current: Any = {"theme": theme}
    for part in reference.split("."):
        if not isinstance(current, dict) or part not in current:
            raise ConfigError(f"{where}: '${{{reference}}}' is not set in the global config")
        current = current[part]
    return copy.deepcopy(current)


def raise_on_unknown_keys(mapping: dict, allowed: set[str], where: str) -> None:
    unknown = set(mapping) - allowed
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {sorted(map(str, unknown))}; "
                          f"allowed: {sorted(allowed)}")


def as_mapping(value, where: str) -> dict:
    """``value`` itself, {} for an empty YAML key, an error for anything else."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping")
    return value


def as_string_list(value, where: str) -> list[str]:
    """A copy of ``value``, [] for an empty YAML key, an error for anything else."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(f"{where} must be a list of strings")
    return list(value)
