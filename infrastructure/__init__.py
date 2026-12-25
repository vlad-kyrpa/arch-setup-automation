"""Infrastructure for arch-setup.

main.py decides *what* runs and in which order; this package provides *how*.
Modules import what they need from here:

    import infrastructure as infra
    infra.write_file_if_changed(self.ctx, "~/.config/foo.ini", content)
"""

from .config import Config, load_config
from .context import Context, Status, StepResult, acquire_sudo, execute
from .desktop_entries import (AUTOSTART_DIR, USER_APPLICATIONS_DIR, find_command_of_desktop_entry,
                              format_desktop_entry)
from .desktop_session import is_desktop_session_running
from .environment import set_login_environment_variable
from .errors import CommandError, ConfigError, SetupError, SkipStep
from .files import (append_line_if_missing, copy_file_if_changed, create_symlink,
                    move_to_timestamped_backup, read_text_or_empty, remove_file_if_exists,
                    set_file_mode_if_different, write_file_if_changed, write_marked_block)
from .git import (GitRepository, clone_repository, download_single_commit,
                  is_same_repository_url)
from .gsettings import is_gsettings_available, read_gsettings_value, set_gsettings_value
from .hotkeys import HOTKEY_BACKENDS, apply_hotkeys
from .ini_files import replace_documented_ini_values, set_ini_values
from .logger import log, print_notices, print_summary, setup_logging
from .module_config import ModuleConfig, ServiceSpec, find_all_modules
from .modules import Module, list_module_steps
from .packages import (clean_up_packages, install_aur_helper_if_missing, install_missing_packages,
                       is_package_installed, read_installed_packages, upgrade_system)
from .paths import (DEFAULT_CONFIG, HOME, MODULES_DIR, REPO_DIR, SCRIPTS_DIR, THEMES_DIR,
                    expand_path)
from .preflight import preflight
from .services import (add_user_to_group, apply_module_services, disable_service, enable_service,
                       install_systemd_unit_file, install_udev_rule_file,
                       reload_systemd_unit_files, reload_udev_rules)
from .shell import add_directory_to_path, install_aliases_and_scripts
from .templates import load_global_palette, render_template
from .xfconf import (is_xfconf_available, read_xfconf_int_list, read_xfconf_property,
                     read_xfconf_subtree, remove_xfconf_property, set_xfconf_property,
                     skip_step_unless_xfconf_available, write_xfconf_int_list)

__all__ = [name for name in dir() if not name.startswith("_")]
