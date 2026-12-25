"""Infrastructure for arch-setup.

main.py decides *what* runs and in which order; this package provides *how*.
Modules import what they need from here:

    from infrastructure import Module, write_file, enable_service, xfconf_set
"""

from .config import Config, ModuleConfig, ServiceSpec, available_modules, load_config
from .context import Context, Status, StepResult, acquire_sudo, execute
from .desktop import (HOTKEY_BACKENDS, apply_hotkeys, has_desktop_session, require_xfconf, xfconf_get, xfconf_reset,
                      xfconf_set)
from .errors import CommandError, ConfigError, SetupError, Skip
from .files import copy_file, ensure_block, ensure_line, ensure_mode, remove_file, symlink, write_file
from .logger import log, print_notices, print_summary, setup_logging
from .modules import Module, module_steps
from .packages import (cleanup, ensure_aur_helper, expand_groups, install_packages, installed_packages,
                       is_installed, system_update)
from .paths import DEFAULT_CONFIG, HOME, MODULES_DIR, REPO_DIR, SCRIPTS_DIR, THEMES_DIR, expand_path
from .preflight import preflight
from .services import apply_module_services, disable_service, enable_service, ensure_user_in_group
from .shell import ensure_path_entry, setup_shell
from .theme import render_template

__all__ = [name for name in dir() if not name.startswith("_")]
