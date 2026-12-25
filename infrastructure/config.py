"""Loading and validating the configuration.

Two levels: the global config.yaml (settings, which modules run, the shared
theme) and one modules/<group>/<name>/config.yaml per module. Module configs may use
``${theme.<key>}`` to take a value from the global ``theme:`` section.
"""

import copy
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError
from .logger import log
from .paths import MODULES_DIR

DEFAULTS: dict[str, Any] = {
    "settings": {
        "update": True,             # full system upgrade on every run
        "cleanup": True,            # run the cleanup stage at the end
        "aur_helper": "yay",        # yay or paru; bootstrapped from the AUR (-bin) if missing
        "fail_fast": False,         # stop at the first failed step
        "hotkeys_backend": "xfce",  # see HOTKEY_BACKENDS in desktop.py
    },
    "modules": {},                  # group -> enabled modules
    "overrides": {},                # module name -> values merged over that module's config.yaml
    "theme": {},
    "shell": {
        "rc_files": ["~/.bashrc"],
        "scripts": {"target_dir": "~/.local/share/arch-setup/scripts", "aliases": {}},
    },
    "cleanup": {
        "orphans": True,
        "cache_keep": 2,
        "remove_unlisted": False,
        "keep": [],
    },
}

MODULE_KEYS = {"description", "packages", "aur", "services", "user_groups", "aliases",
               "hotkeys", "default_apps", "autostart", "xfconf", "options"}
SERVICE_KEYS = {"enable", "disable", "user_enable", "user_disable"}
HOTKEY_KEYS = {"commands", "window_manager"}
XFCONF_KEYS = {"channel", "property", "value", "type"}

THEME_REF = re.compile(r"\$\{(theme(?:\.[\w-]+)+)\}")


@dataclass
class ServiceSpec:
    name: str
    now: bool = False  # also start/stop it immediately


@dataclass
class ModuleConfig:
    """One modules/<group>/<name>/config.yaml."""
    name: str
    group: str
    dir: Path
    description: str = ""
    packages: list[str] = field(default_factory=list)
    aur: list[str] = field(default_factory=list)
    services: dict[str, list[ServiceSpec]] = field(default_factory=dict)
    user_groups: list[str] = field(default_factory=list)
    aliases: dict[str, str] = field(default_factory=dict)
    hotkeys: dict[str, dict] = field(default_factory=dict)
    default_apps: dict[str, str | dict] = field(default_factory=dict)
    autostart: dict[str, dict | bool] = field(default_factory=dict)
    xfconf: list[dict] = field(default_factory=list)
    options: dict = field(default_factory=dict)


@dataclass
class Config:
    path: Path
    data: dict
    modules: list[ModuleConfig]  # the enabled ones, in run order

    @property
    def settings(self) -> dict:
        return self.data["settings"]

    @property
    def theme(self) -> dict:
        return self.data["theme"]

    @property
    def shell(self) -> dict:
        return self.data["shell"]

    @property
    def cleanup(self) -> dict:
        return self.data["cleanup"]

    @property
    def aliases(self) -> dict[str, str]:
        """Terminal aliases of all enabled modules."""
        return {name: command for m in self.modules for name, command in m.aliases.items()}

    @property
    def hotkeys(self) -> dict[str, dict]:
        """Hotkeys of all enabled modules: section -> key -> action."""
        return {section: {key: action for m in self.modules for key, action in m.hotkeys.get(section, {}).items()}
                for section in sorted(HOTKEY_KEYS)}

    @property
    def default_apps(self) -> dict[str, str | dict]:
        """Default apps declared by all enabled modules: category -> app."""
        return {category: app for m in self.modules for category, app in m.default_apps.items()}

    def desired_packages(self) -> set[str]:
        """Every repo and AUR package named by an enabled module (not only
        the modules selected with --only)."""
        return {p for m in self.modules for p in (*m.packages, *m.aur)}

    def module(self, name: str) -> ModuleConfig:
        for m in self.modules:
            if m.name == name:
                return m
        raise ConfigError(f"module '{name}' is not enabled (enabled: {', '.join(m.name for m in self.modules)})")


def available_modules() -> dict[str, Path]:
    """Every module folder, enabled or not: name -> modules/<group>/<name>."""
    found: dict[str, Path] = {}
    for path in sorted(p.parent for p in MODULES_DIR.glob("*/*/config.yaml")):
        if path.name in found:
            raise ConfigError(f"two modules are named '{path.name}': {_rel(found[path.name])} and {_rel(path)}")
        found[path.name] = path
    return found


def _rel(path: Path) -> str:
    return f"modules/{path.relative_to(MODULES_DIR)}"


# -- helpers -------------------------------------------------------------------
def _read_yaml(path: Path) -> dict:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except yaml.YAMLError as error:
        raise ConfigError(f"{path}: invalid YAML: {error}") from None
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: top level must be a mapping")
    return raw


def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _resolve(value, theme: dict, where: str):
    """Replace ``${theme.a.b}`` in every string of ``value``. A string that is
    only a reference takes the referenced value with its type (bool, mapping...)."""
    if isinstance(value, dict):
        return {k: _resolve(v, theme, f"{where}.{k}") for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, theme, f"{where}[{i}]") for i, v in enumerate(value)]
    if not isinstance(value, str):
        return value

    def lookup(ref: str):
        current: Any = {"theme": theme}
        for part in ref.split("."):
            if not isinstance(current, dict) or part not in current:
                raise ConfigError(f"{where}: '${{{ref}}}' is not set in the global config")
            current = current[part]
        return copy.deepcopy(current)

    whole = THEME_REF.fullmatch(value)
    if whole:
        return lookup(whole.group(1))
    return THEME_REF.sub(lambda match: str(lookup(match.group(1))), value)


def _check_keys(raw: dict, allowed: set[str], where: str) -> None:
    unknown = set(raw) - allowed
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {sorted(map(str, unknown))}; allowed: {sorted(allowed)}")


def _mapping(value, where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping")
    return value


def _str_list(value, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where} must be a list of strings")
    return list(value)


# -- module configs --------------------------------------------------------------
def _parse_services(raw, where: str) -> dict[str, list[ServiceSpec]]:
    raw = _mapping(raw, where)
    _check_keys(raw, SERVICE_KEYS, where)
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


def _parse_hotkeys(raw, where: str) -> dict[str, dict]:
    raw = _mapping(raw, where)
    _check_keys(raw, HOTKEY_KEYS, where)
    return {section: _mapping(bindings, f"{where}.{section}") for section, bindings in raw.items()}


def _parse_default_apps(raw, where: str) -> dict[str, str | dict]:
    raw = _mapping(raw, where)
    for category, app in raw.items():
        if not isinstance(app, str) and not (isinstance(app, dict) and {"id", "name", "exec"} <= set(app)):
            raise ConfigError(f"{where}.{category} must be a .desktop id (terminal: a command) "
                              "or a terminal program {id: ..., name: ..., exec: ...}")
    return raw


def _parse_autostart(raw, where: str) -> dict[str, dict | bool]:
    raw = _mapping(raw, where)
    for name, entry in raw.items():
        if not isinstance(entry, bool) and not (isinstance(entry, dict) and entry.get("exec")):
            raise ConfigError(f"{where}.{name} must be {{name: ..., exec: ...}}, false (disable) or true (re-enable)")
    return raw


def _parse_xfconf(raw, where: str) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError(f"{where} must be a list")
    for entry in raw:
        if not isinstance(entry, dict) or not {"channel", "property", "value"} <= set(entry):
            raise ConfigError(f"{where}: {entry} must have channel, property and value")
        _check_keys(entry, XFCONF_KEYS, where)
    return raw


def _load_module(directory: Path, theme: dict, override) -> ModuleConfig:
    name = directory.name
    where = _rel(directory)
    raw = _deep_merge(_read_yaml(directory / "config.yaml"), _mapping(override, f"overrides.{name}"))
    _check_keys(raw, MODULE_KEYS, where)
    raw = _resolve(raw, theme, where)
    return ModuleConfig(
        name=name,
        group=directory.parent.name,
        dir=directory,
        description=str(raw.get("description") or ""),
        packages=_str_list(raw.get("packages"), f"{where}: packages"),
        aur=_str_list(raw.get("aur"), f"{where}: aur"),
        services=_parse_services(raw.get("services"), f"{where}: services"),
        user_groups=_str_list(raw.get("user_groups"), f"{where}: user_groups"),
        aliases={str(k): str(v) for k, v in _mapping(raw.get("aliases"), f"{where}: aliases").items()},
        hotkeys=_parse_hotkeys(raw.get("hotkeys"), f"{where}: hotkeys"),
        default_apps=_parse_default_apps(raw.get("default_apps"), f"{where}: default_apps"),
        autostart=_parse_autostart(raw.get("autostart"), f"{where}: autostart"),
        xfconf=_parse_xfconf(raw.get("xfconf"), f"{where}: xfconf"),
        options=_mapping(raw.get("options"), f"{where}: options"),
    )


def _check_conflicts(modules: list[ModuleConfig]) -> None:
    """Two modules must not claim the same alias, hotkey, default app or autostart entry:
    the winner would silently depend on module order."""
    owners: dict[tuple[str, str], str] = {}
    for m in modules:
        claims = [("alias", name) for name in m.aliases] + [("autostart entry", name) for name in m.autostart]
        claims += [("default app", category) for category in m.default_apps]
        claims += [(f"hotkey ({section})", str(key)) for section, keys in m.hotkeys.items() for key in keys]
        for claim in claims:
            if claim in owners:
                raise ConfigError(f"{claim[0]} '{claim[1]}' is set by both {owners[claim]} and {_rel(m.dir)}")
            owners[claim] = _rel(m.dir)


# -- global config ---------------------------------------------------------------
def _enabled_modules(groups: dict, available: dict[str, Path]) -> list[Path]:
    """The folders of the modules listed under ``modules:``, in order."""
    enabled: list[Path] = []
    for group, names in groups.items():
        if group in available:
            raise ConfigError(f"modules: '{group}' is both a group and a module; rename one of them")
        for name in _str_list(names, f"modules.{group}"):
            directory = MODULES_DIR / str(group) / name
            if name not in available:
                raise ConfigError(f"modules.{group}: '{name}' not found, expected {_rel(directory)}/config.yaml "
                                  f"(available: {', '.join(available)})")
            if available[name] != directory:
                raise ConfigError(f"modules.{group}: '{name}' is in {_rel(available[name])}; "
                                  "list it under that group or move the folder")
            if directory in enabled:
                raise ConfigError(f"modules.{group}: '{name}' is listed more than once")
            enabled.append(directory)
    return enabled


def load_config(path: Path) -> Config:
    """Read the global config, merge it over DEFAULTS and load every enabled module."""
    path = Path(path)
    raw = _read_yaml(path)
    _check_keys(raw, set(DEFAULTS), str(path))
    data = _deep_merge(DEFAULTS, raw)
    for key, default in DEFAULTS.items():
        if isinstance(default, dict):
            _mapping(data[key], key)
            data[key] = data[key] or {}

    available = available_modules()
    enabled = _enabled_modules(data["modules"], available)
    unknown = sorted(set(data["overrides"]) - set(available))
    if unknown:
        raise ConfigError(f"overrides: no such module(s): {', '.join(map(str, unknown))}")
    _str_list(data["shell"]["rc_files"], "shell.rc_files")
    _str_list(data["cleanup"]["keep"], "cleanup.keep")

    modules = [_load_module(directory, data["theme"], data["overrides"].get(directory.name)) for directory in enabled]
    _check_conflicts(modules)
    log.debug("loaded %s: %d module(s)", path, len(modules))
    return Config(path=path, data=data, modules=modules)
