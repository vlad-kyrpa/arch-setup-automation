"""The schema of modules/<group>/<name>/config.yaml: loading and validating it."""

from dataclasses import dataclass, field
from pathlib import Path

from .config_helpers import (as_mapping, as_string_list, merge_mappings_recursively,
                             raise_on_unknown_keys, read_yaml_mapping, replace_theme_references)
from .errors import ConfigError
from .paths import MODULES_DIR

MODULE_KEYS = {"description", "packages", "aur", "services", "user_groups", "aliases",
               "hotkeys", "default_apps", "autostart", "xfconf", "options"}
SERVICE_KEYS = {"enable", "disable", "user_enable", "user_disable"}
HOTKEY_KEYS = {"commands", "window_manager"}
XFCONF_KEYS = {"channel", "property", "value", "type"}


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


# -- finding modules -------------------------------------------------------------
def find_all_modules() -> dict[str, Path]:
    """Every module folder, enabled or not: name -> modules/<group>/<name>."""
    found: dict[str, Path] = {}
    for directory in sorted(path.parent for path in MODULES_DIR.glob("*/*/config.yaml")):
        name = directory.name
        if name in found:
            raise ConfigError(f"two modules are named '{name}': "
                              f"{path_in_repo(found[name])} and {path_in_repo(directory)}")
        found[name] = directory
    return found


def path_in_repo(module_dir: Path) -> str:
    return f"modules/{module_dir.relative_to(MODULES_DIR)}"


# -- loading one module ------------------------------------------------------------
def load_module_config(directory: Path, theme: dict, override) -> ModuleConfig:
    """Read a module's config.yaml, apply ``override`` and the global theme values."""
    name, where = directory.name, path_in_repo(directory)
    raw = merge_mappings_recursively(read_yaml_mapping(directory / "config.yaml"),
                                     as_mapping(override, f"overrides.{name}"))
    raise_on_unknown_keys(raw, MODULE_KEYS, where)
    raw = replace_theme_references(raw, theme, where)
    aliases = as_mapping(raw.get("aliases"), f"{where}: aliases")
    return ModuleConfig(
        name=name,
        group=directory.parent.name,
        dir=directory,
        description=str(raw.get("description") or ""),
        packages=as_string_list(raw.get("packages"), f"{where}: packages"),
        aur=as_string_list(raw.get("aur"), f"{where}: aur"),
        services=_parse_services(raw.get("services"), f"{where}: services"),
        user_groups=as_string_list(raw.get("user_groups"), f"{where}: user_groups"),
        aliases={str(alias): str(command) for alias, command in aliases.items()},
        hotkeys=_parse_hotkeys(raw.get("hotkeys"), f"{where}: hotkeys"),
        default_apps=_parse_default_apps(raw.get("default_apps"), f"{where}: default_apps"),
        autostart=_parse_autostart(raw.get("autostart"), f"{where}: autostart"),
        xfconf=_parse_xfconf(raw.get("xfconf"), f"{where}: xfconf"),
        options=as_mapping(raw.get("options"), f"{where}: options"),
    )


def _parse_services(raw, where: str) -> dict[str, list[ServiceSpec]]:
    raw = as_mapping(raw, where)
    raise_on_unknown_keys(raw, SERVICE_KEYS, where)
    return {action: [_parse_service(entry, f"{where}.{action}") for entry in entries or []]
            for action, entries in raw.items()}


def _parse_service(entry, where: str) -> ServiceSpec:
    if isinstance(entry, str):
        return ServiceSpec(entry)
    if isinstance(entry, dict) and isinstance(entry.get("name"), str):
        return ServiceSpec(entry["name"], bool(entry.get("now", False)))
    raise ConfigError(f"{where}: entries must be a unit name or {{name: ..., now: true}}")


def _parse_hotkeys(raw, where: str) -> dict[str, dict]:
    raw = as_mapping(raw, where)
    raise_on_unknown_keys(raw, HOTKEY_KEYS, where)
    return {section: as_mapping(bindings, f"{where}.{section}")
            for section, bindings in raw.items()}


def _parse_default_apps(raw, where: str) -> dict[str, str | dict]:
    raw = as_mapping(raw, where)
    for category, app in raw.items():
        is_terminal_program = isinstance(app, dict) and {"id", "name", "exec"} <= set(app)
        if not isinstance(app, str) and not is_terminal_program:
            raise ConfigError(f"{where}.{category} must be a .desktop id (terminal: a command) "
                              "or a terminal program {id: ..., name: ..., exec: ...}")
    return raw


def _parse_autostart(raw, where: str) -> dict[str, dict | bool]:
    raw = as_mapping(raw, where)
    for name, entry in raw.items():
        is_program = isinstance(entry, dict) and entry.get("exec")
        if not isinstance(entry, bool) and not is_program:
            raise ConfigError(f"{where}.{name} must be {{name: ..., exec: ...}}, "
                              "false (disable) or true (re-enable)")
    return raw


def _parse_xfconf(raw, where: str) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError(f"{where} must be a list")
    for entry in raw:
        if not isinstance(entry, dict) or not {"channel", "property", "value"} <= set(entry):
            raise ConfigError(f"{where}: {entry} must have channel, property and value")
        raise_on_unknown_keys(entry, XFCONF_KEYS, where)
    return raw


# -- checking modules against each other ---------------------------------------------
def raise_on_conflicting_modules(modules: list[ModuleConfig]) -> None:
    """Two modules must not claim the same alias, hotkey, default app or autostart
    entry: the winner would silently depend on module order."""
    owners: dict[tuple[str, str], str] = {}
    for module in modules:
        module_path = path_in_repo(module.dir)
        for claim in _list_exclusive_claims(module):
            if claim in owners:
                kind, name = claim
                raise ConfigError(
                    f"{kind} '{name}' is set by both {owners[claim]} and {module_path}")
            owners[claim] = module_path


def _list_exclusive_claims(module: ModuleConfig) -> list[tuple[str, str]]:
    claims = [("alias", name) for name in module.aliases]
    claims += [("autostart entry", name) for name in module.autostart]
    claims += [("default app", category) for category in module.default_apps]
    claims += [(f"hotkey ({section})", str(key))
               for section, bindings in module.hotkeys.items() for key in bindings]
    return claims
