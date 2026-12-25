"""The global config.yaml: settings, enabled modules and the shared theme.

Each enabled module brings its own config.yaml, see module_config.py. Those may
use ``${theme.<key>}`` to take a value from the global ``theme:`` section.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config_helpers import (as_mapping, as_string_list, merge_mappings_recursively,
                             raise_on_unknown_keys, read_yaml_mapping)
from .errors import ConfigError
from .logger import log
from .module_config import (HOTKEY_KEYS, ModuleConfig, find_all_modules, load_module_config,
                            path_in_repo, raise_on_conflicting_modules)
from .paths import MODULES_DIR

DEFAULTS: dict[str, Any] = {
    "settings": {
        "update": True,             # full system upgrade on every run
        "cleanup": True,            # run the cleanup stage at the end
        "aur_helper": "yay",        # yay or paru; bootstrapped from the AUR (-bin) if missing
        "fail_fast": False,         # stop at the first failed step
        "hotkeys_backend": "xfce",  # see HOTKEY_BACKENDS in hotkeys.py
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
        return {alias: command
                for module in self.modules for alias, command in module.aliases.items()}

    @property
    def default_apps(self) -> dict[str, str | dict]:
        """Default apps declared by all enabled modules: category -> app."""
        return {category: app
                for module in self.modules for category, app in module.default_apps.items()}

    @property
    def hotkeys(self) -> dict[str, dict]:
        """Hotkeys of all enabled modules: section -> key -> action."""
        merged: dict[str, dict] = {section: {} for section in sorted(HOTKEY_KEYS)}
        for module in self.modules:
            for section, bindings in module.hotkeys.items():
                merged[section].update(bindings)
        return merged

    def desired_packages(self) -> set[str]:
        """Every repo and AUR package named by an enabled module (not only
        the modules selected with --only)."""
        return {package
                for module in self.modules for package in (*module.packages, *module.aur)}

    def get_enabled_module(self, name: str) -> ModuleConfig:
        for module in self.modules:
            if module.name == name:
                return module
        enabled = ", ".join(module.name for module in self.modules)
        raise ConfigError(f"module '{name}' is not enabled (enabled: {enabled})")


def load_config(path: Path) -> Config:
    """Read the global config, merge it over DEFAULTS and load every enabled module."""
    path = Path(path)
    data = _read_global_config(path)
    all_modules = find_all_modules()
    _validate_global_config(data, all_modules)
    modules = [load_module_config(directory, data["theme"], data["overrides"].get(directory.name))
               for directory in _list_enabled_module_dirs(data["modules"], all_modules)]
    raise_on_conflicting_modules(modules)
    log.debug("loaded %s: %d module(s)", path, len(modules))
    return Config(path=path, data=data, modules=modules)


def _read_global_config(path: Path) -> dict:
    raw = read_yaml_mapping(path)
    raise_on_unknown_keys(raw, set(DEFAULTS), str(path))
    data = merge_mappings_recursively(DEFAULTS, raw)
    return {section: as_mapping(value, section) for section, value in data.items()}


def _validate_global_config(data: dict, all_modules: dict[str, Path]) -> None:
    unknown = sorted(set(data["overrides"]) - set(all_modules))
    if unknown:
        raise ConfigError(f"overrides: no such module(s): {', '.join(map(str, unknown))}")
    as_string_list(data["shell"]["rc_files"], "shell.rc_files")
    as_string_list(data["cleanup"]["keep"], "cleanup.keep")


def _list_enabled_module_dirs(groups: dict, all_modules: dict[str, Path]) -> list[Path]:
    """The folders of the modules listed under ``modules:``, in order."""
    enabled: list[Path] = []
    for group, names in groups.items():
        where = f"modules.{group}"
        if group in all_modules:
            raise ConfigError(f"modules: '{group}' is both a group and a module; "
                              "rename one of them")
        for name in as_string_list(names, where):
            directory = MODULES_DIR / str(group) / name
            _raise_unless_module_is_there(name, directory, all_modules, where)
            if directory in enabled:
                raise ConfigError(f"{where}: '{name}' is listed more than once")
            enabled.append(directory)
    return enabled


def _raise_unless_module_is_there(name: str, directory: Path, all_modules: dict[str, Path],
                                  where: str) -> None:
    if name not in all_modules:
        raise ConfigError(f"{where}: '{name}' not found, expected "
                          f"{path_in_repo(directory)}/config.yaml "
                          f"(available: {', '.join(all_modules)})")
    if all_modules[name] != directory:
        raise ConfigError(f"{where}: '{name}' is in {path_in_repo(all_modules[name])}; "
                          "list it under that group or move the folder")
