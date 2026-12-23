"""Loading and validating config.yaml."""

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError
from .logger import log

DEFAULTS: dict[str, Any] = {
    "settings": {
        "update": True,          # full system upgrade on every run
        "cleanup": True,         # run the cleanup stage at the end
        "aur_helper": "yay",     # yay or paru; bootstrapped from the AUR (-bin) if missing
        "fail_fast": False,      # stop at the first failed step
    },
    "groups": {},
    "shell": {
        "rc_files": ["~/.bashrc"],
        "aliases": {},
        "scripts": {"target_dir": "~/.local/share/arch-setup/scripts", "aliases": {}},
    },
    "hotkeys": {"backend": "xfce", "commands": {}, "window_manager": {}},
    "cleanup": {
        "orphans": True,
        "cache_keep": 2,
        "remove_unlisted": False,
        "keep": [],
    },
}

TOP_LEVEL_KEYS = set(DEFAULTS)
GROUP_KEYS = {"description", "enabled", "packages", "aur", "services", "user_groups", "handlers"}
SERVICE_KEYS = {"enable", "disable", "user_enable", "user_disable"}


@dataclass
class ServiceSpec:
    name: str
    now: bool = False  # also start/stop it immediately


@dataclass
class HandlerSpec:
    """One entry of a group's ``handlers:`` list."""
    ref: str                          # "module/name" or a path to a .py file
    group: str
    options: dict = field(default_factory=dict)
    requires: list[str] | None = None  # None: use Handler.requires


@dataclass
class Group:
    name: str
    description: str = ""
    enabled: bool = True
    packages: list[str] = field(default_factory=list)
    aur: list[str] = field(default_factory=list)
    services: dict[str, list[ServiceSpec]] = field(default_factory=dict)
    user_groups: list[str] = field(default_factory=list)
    handlers: list[HandlerSpec] = field(default_factory=list)


@dataclass
class Config:
    path: Path
    data: dict
    groups: list[Group]

    @property
    def settings(self) -> dict:
        return self.data["settings"]

    @property
    def shell(self) -> dict:
        return self.data["shell"]

    @property
    def hotkeys(self) -> dict:
        return self.data["hotkeys"]

    @property
    def cleanup(self) -> dict:
        return self.data["cleanup"]

    def enabled_groups(self) -> list[Group]:
        return [g for g in self.groups if g.enabled]

    def desired_packages(self) -> set[str]:
        """Every repo and AUR package named by an enabled group (not only the
        groups selected with --only). Handlers' ``requires`` check against this."""
        return {p for g in self.enabled_groups() for p in (*g.packages, *g.aur)}

    def group(self, name: str) -> Group:
        for g in self.groups:
            if g.name == name:
                return g
        raise ConfigError(f"unknown group '{name}' (known: {', '.join(g.name for g in self.groups)})")


def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _str_list(value, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where} must be a list of strings")
    return list(value)


def _parse_services(raw, where: str) -> dict[str, list[ServiceSpec]]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{where} must be a mapping")
    unknown = set(raw) - SERVICE_KEYS
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {sorted(unknown)}; allowed: {sorted(SERVICE_KEYS)}")
    services: dict[str, list[ServiceSpec]] = {}
    for key, entries in raw.items():
        specs = []
        for entry in entries or []:
            if isinstance(entry, str):
                specs.append(ServiceSpec(entry))
            elif isinstance(entry, dict) and isinstance(entry.get("name"), str):
                specs.append(ServiceSpec(entry["name"], bool(entry.get("now", False))))
            else:
                raise ConfigError(f"{where}.{key}: entries must be a unit name or {{name: ..., now: true}}")
        services[key] = specs
    return services


def _parse_handlers(raw, group: str) -> list[HandlerSpec]:
    where = f"groups.{group}.handlers"
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError(f"{where} must be a list")
    specs = []
    for entry in raw:
        if isinstance(entry, str):
            specs.append(HandlerSpec(entry, group))
        elif isinstance(entry, dict) and isinstance(entry.get("ref"), str):
            unknown = set(entry) - {"ref", "options", "requires"}
            if unknown:
                raise ConfigError(f"{where}: unknown key(s) {sorted(unknown)} in '{entry['ref']}'")
            requires = entry.get("requires")
            specs.append(HandlerSpec(
                ref=entry["ref"],
                group=group,
                options=entry.get("options") or {},
                requires=None if requires is None else _str_list(requires, f"{where}.requires"),
            ))
        else:
            raise ConfigError(f"{where}: entries must be 'module/name' or {{ref: ..., options: ...}}")
    return specs


def _parse_group(name: str, raw) -> Group:
    where = f"groups.{name}"
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{where} must be a mapping")
    unknown = set(raw) - GROUP_KEYS
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {sorted(unknown)}; allowed: {sorted(GROUP_KEYS)}")
    return Group(
        name=name,
        description=str(raw.get("description", "")),
        enabled=bool(raw.get("enabled", True)),
        packages=_str_list(raw.get("packages"), f"{where}.packages"),
        aur=_str_list(raw.get("aur"), f"{where}.aur"),
        services=_parse_services(raw.get("services"), f"{where}.services"),
        user_groups=_str_list(raw.get("user_groups"), f"{where}.user_groups"),
        handlers=_parse_handlers(raw.get("handlers"), name),
    )


def load_config(path: Path) -> Config:
    """Read config.yaml, merge it over DEFAULTS and validate its structure."""
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except yaml.YAMLError as error:
        raise ConfigError(f"{path}: invalid YAML: {error}") from None
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: top level must be a mapping")

    unknown = set(raw) - TOP_LEVEL_KEYS
    if unknown:
        raise ConfigError(f"{path}: unknown top-level key(s) {sorted(unknown)}; allowed: {sorted(TOP_LEVEL_KEYS)}")

    data = _deep_merge(DEFAULTS, raw)
    if not isinstance(data["groups"], dict):
        raise ConfigError("groups must be a mapping of group name -> group")
    groups = [_parse_group(name, body) for name, body in data["groups"].items()]

    _str_list(data["shell"]["rc_files"], "shell.rc_files")
    _str_list(data["cleanup"]["keep"], "cleanup.keep")
    for key in ("aliases",):
        if not isinstance(data["shell"][key], dict):
            raise ConfigError(f"shell.{key} must be a mapping")

    log.debug("loaded %s: %d group(s)", path, len(groups))
    return Config(path=Path(path), data=data, groups=groups)
