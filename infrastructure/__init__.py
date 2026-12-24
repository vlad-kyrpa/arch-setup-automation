"""Infrastructure for arch-setup.

main.py decides *what* runs and in which order; this package provides *how*.
Module handlers import what they need from here:

    from infrastructure import Handler, write_file, enable_service, xfconf_set
"""

from .config import Config, Group, HandlerSpec, ServiceSpec, load_config
from .context import Context, Status, StepResult, acquire_sudo, execute
from .desktop import HOTKEY_BACKENDS, apply_hotkeys, has_desktop_session, require_xfconf, xfconf_get, xfconf_reset, xfconf_set
from .errors import CommandError, ConfigError, SetupError, Skip
from .files import copy_file, ensure_block, ensure_line, ensure_mode, remove_file, symlink, write_file
from .handlers import Handler, handler_status, resolve_handler_path, run_handler
from .logger import log, print_notices, print_summary, setup_logging
from .packages import (cleanup, ensure_aur_helper, expand_groups, install_packages, installed_packages,
                       is_installed, system_update)
from .paths import DEFAULT_CONFIG, HOME, MODULES_DIR, REPO_DIR, SCRIPTS_DIR, expand_path
from .preflight import preflight
from .services import apply_group_services, disable_service, enable_service, ensure_user_in_group
from .shell import ensure_path_entry, setup_shell

__all__ = [name for name in dir() if not name.startswith("_")]
