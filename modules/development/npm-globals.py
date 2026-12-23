"""Global npm packages in a user-owned prefix (no sudo, no files under /usr).

Sets npm's ``prefix`` (stored in ~/.npmrc), puts ``<prefix>/bin`` on PATH,
installs the listed packages and, unless updates are disabled for the run,
upgrades the ones that are outdated.

    handlers:
      - ref: development/npm-globals
        options:
          prefix: ~/.local/share/npm      # default
          packages: ["@openai/codex"]
"""

import json
import shutil

import infrastructure as infra

DEFAULT_PREFIX = "~/.local/share/npm"


def parse_json(output: str) -> dict:
    """Command output includes stderr, so npm warnings may surround the JSON."""
    start, end = output.find("{"), output.rfind("}")
    if start == -1 or end < start:
        return {}
    try:
        return json.loads(output[start:end + 1])
    except json.JSONDecodeError:
        return {}


class Handler(infra.Handler):
    description = "global npm packages in a user-owned prefix"
    requires = ("npm",)

    def apply(self):
        prefix = infra.expand_path(self.options.get("prefix", DEFAULT_PREFIX))
        packages: list[str] = list(self.options.get("packages") or [])

        if not shutil.which("npm"):
            # Only possible in dry-run: npm is installed by the packages stage.
            self.ctx.change(f"set npm prefix to {prefix}")
            for name in packages:
                self.ctx.change(f"npm install -g {name}")
            infra.ensure_path_entry(self.ctx, prefix / "bin", "npm")
            return

        current = self.ctx.query(["npm", "config", "get", "prefix"]).stdout.strip()
        if current != str(prefix):
            self.ctx.run(["npm", "config", "set", "prefix", str(prefix)],
                         describe=f"set npm prefix to {prefix} (was {current})")
        infra.ensure_path_entry(self.ctx, prefix / "bin", "npm")

        # In dry-run the prefix may not be set yet, so query with it explicitly.
        env_prefix = ["--prefix", str(prefix)]
        listed = self.ctx.query(["npm", "ls", "-g", "--depth=0", "--json", *env_prefix]).stdout
        installed = set((parse_json(listed).get("dependencies") or {}).keys())

        missing = [name for name in packages if name not in installed]
        if missing:
            self.ctx.run(["npm", "install", "-g", *env_prefix, *missing],
                         describe=f"npm install -g {' '.join(missing)}")

        if self.ctx.update:
            present = [name for name in packages if name in installed]
            outdated_json = self.ctx.query(["npm", "outdated", "-g", "--json", *env_prefix]).stdout
            outdated = [name for name in present if name in parse_json(outdated_json)]
            if outdated:
                self.ctx.run(["npm", "install", "-g", *env_prefix, *(f"{name}@latest" for name in outdated)],
                             describe=f"npm upgrade {' '.join(outdated)}")
