"""Well-known locations used across the infrastructure."""

import os
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
MODULES_DIR = REPO_DIR / "modules"
SCRIPTS_DIR = REPO_DIR / "scripts"
THEMES_DIR = REPO_DIR / "themes"
DEFAULT_CONFIG = REPO_DIR / "config.yaml"

HOME = Path.home()
STATE_DIR = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / "arch-setup"
LOG_DIR = STATE_DIR / "logs"
MANAGED_CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "arch-setup"


def expand_path(path) -> Path:
    """Expand ``~`` and ``$VARS`` in a path from the config."""
    return Path(os.path.expandvars(os.path.expanduser(str(path))))
