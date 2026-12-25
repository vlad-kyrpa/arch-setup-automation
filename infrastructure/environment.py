"""Environment variables for every login session."""

from .context import Context
from .files import read_text_or_empty, write_file_if_changed

ENVIRONMENT_FILE = "/etc/environment"


def set_login_environment_variable(ctx: Context, key: str, value: str) -> bool:
    """Set KEY=value in /etc/environment (read by PAM for every login),
    replacing any existing KEY= line."""
    lines = read_text_or_empty(ENVIRONMENT_FILE).splitlines()
    wanted = f"{key}={value}"
    if wanted in lines:
        return False
    other_lines = [line for line in lines if not line.strip().startswith(f"{key}=")]
    return write_file_if_changed(ctx, ENVIRONMENT_FILE, "\n".join([*other_lines, wanted]) + "\n",
                                 sudo=True, mode=0o644, backup=True)
