"""Global npm packages in a user-owned prefix (no sudo, no files under /usr).

Sets npm's ``prefix`` (stored in ~/.npmrc), puts ``<prefix>/bin`` on PATH,
installs the listed packages and, unless updates are disabled for the run,
upgrades the ones that are outdated.

    options:
      prefix: ~/.local/share/npm      # default
      packages: ["@openai/codex"]
"""

import json
import shutil

import infrastructure as infra

DEFAULT_PREFIX = "~/.local/share/npm"


class Module(infra.Module):
    requires = ("npm",)

    def apply(self):
        self.prefix = infra.expand_path(self.options.get("prefix", DEFAULT_PREFIX))
        packages = list(self.options.get("packages") or [])
        if not shutil.which("npm"):  # only in dry-run: the packages stage installs it
            self.record_planned_changes(packages)
            return

        self.set_npm_prefix()
        infra.add_directory_to_path(self.ctx, self.prefix / "bin", "npm")
        installed = self.read_installed_packages()
        self.install_packages([name for name in packages if name not in installed])
        if self.ctx.update:
            self.upgrade_outdated_packages([name for name in packages if name in installed])

    def record_planned_changes(self, packages: list[str]):
        self.ctx.record_change(f"set npm prefix to {self.prefix}")
        for name in packages:
            self.ctx.record_change(f"npm install -g {name}")
        infra.add_directory_to_path(self.ctx, self.prefix / "bin", "npm")

    def set_npm_prefix(self):
        current = self.ctx.query(["npm", "config", "get", "prefix"]).stdout.strip()
        if current != str(self.prefix):
            self.ctx.run(["npm", "config", "set", "prefix", self.prefix],
                         describe=f"set npm prefix to {self.prefix} (was {current})")

    def read_installed_packages(self) -> set[str]:
        listed = self.query_npm_json("ls", "--depth=0")
        return set(listed.get("dependencies") or {})

    def install_packages(self, names: list[str]):
        if names:
            self.ctx.run(["npm", "install", *self.global_options, *names],
                         describe=f"npm install -g {' '.join(names)}")

    def upgrade_outdated_packages(self, names: list[str]):
        all_outdated = self.query_npm_json("outdated")
        outdated = [name for name in names if name in all_outdated]
        if outdated:
            self.ctx.run(["npm", "install", *self.global_options,
                          *(f"{name}@latest" for name in outdated)],
                         describe=f"npm upgrade {' '.join(outdated)}")

    @property
    def global_options(self) -> list[str]:
        # In dry-run the prefix may not be set yet, so it is always passed explicitly.
        return ["-g", "--prefix", str(self.prefix)]

    def query_npm_json(self, *args: str) -> dict:
        output = self.ctx.query(["npm", *args, "--json", *self.global_options]).stdout
        return parse_json_surrounded_by_text(output)


def parse_json_surrounded_by_text(output: str) -> dict:
    """Command output includes stderr, so npm warnings may surround the JSON."""
    start, end = output.find("{"), output.rfind("}")
    if start == -1 or end < start:
        return {}
    try:
        return json.loads(output[start:end + 1])
    except json.JSONDecodeError:
        return {}
