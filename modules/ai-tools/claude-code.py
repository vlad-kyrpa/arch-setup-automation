"""Claude Code via the official native installer.

Installs into ~/.local/bin when ``claude`` is not found. The native build
updates itself in the background, so later runs only make sure ~/.local/bin
is on PATH.

    handlers:
      - ref: ai-tools/claude-code
        options:
          installer: https://claude.ai/install.sh   # default
"""

import shutil

import infrastructure as infra

DEFAULT_INSTALLER = "https://claude.ai/install.sh"
BIN_DIR = "~/.local/bin"


class Handler(infra.Handler):
    description = "Claude Code (native installer)"

    def apply(self):
        infra.ensure_path_entry(self.ctx, BIN_DIR, "local-bin")
        if shutil.which("claude") or (infra.expand_path(BIN_DIR) / "claude").exists():
            return
        installer = self.options.get("installer", DEFAULT_INSTALLER)
        self.ctx.run(["bash", "-c", f'set -o pipefail; curl -fsSL "{installer}" | bash'],
                     describe=f"install Claude Code from {installer}")
