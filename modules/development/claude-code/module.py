"""Claude Code via the official native installer.

Installs into ~/.local/bin when ``claude`` is not found. The native build
updates itself in the background, so later runs only make sure ~/.local/bin
is on PATH.

    options:
      installer: https://claude.ai/install.sh   # default
"""

import shutil

import infrastructure as infra

DEFAULT_INSTALLER = "https://claude.ai/install.sh"
BIN_DIR = "~/.local/bin"


class Module(infra.Module):
    def apply(self):
        infra.add_directory_to_path(self.ctx, BIN_DIR, "local-bin")
        if not self.is_installed():
            self.run_installer(self.options.get("installer", DEFAULT_INSTALLER))

    def is_installed(self) -> bool:
        return bool(shutil.which("claude")) or (infra.expand_path(BIN_DIR) / "claude").exists()

    def run_installer(self, url: str):
        self.ctx.run(["bash", "-c", f'set -o pipefail; curl -fsSL "{url}" | bash'],
                     describe=f"install Claude Code from {url}")
