"""Template for a module handler. Copy to modules/<module>/<name>.py and
reference it from config.yaml:

    groups:
      my-group:
        packages: [some-package]
        handlers:
          - <module>/<name>
          # or with options:
          - ref: <module>/<name>
            options: {theme: dark}

Not referenced from config.yaml, so it never runs.
"""

import infrastructure as infra
from infrastructure import copy_file, enable_service, write_file  # noqa: F401


class Handler(infra.Handler):
    description = "Example: install a config file for some-package"

    # Skipped unless every package here is listed in an enabled group
    # (and installed, outside dry-run). config.yaml `requires:` overrides it.
    requires = ("some-package",)

    def check(self):
        # Optional. Return True to skip apply() when nothing needs doing.
        # Returning None (the default) is fine: helpers are idempotent anyway.
        return None

    def apply(self):
        theme = self.options.get("theme", "dark")
        self.log.debug("using theme %s", theme)

        # Bundled files live next to the handler: modules/<module>/...
        # copy_file(self.ctx, self.dir / "config.ini", "~/.config/some-package/config.ini", backup=True)
        # write_file(self.ctx, "/etc/some-package.conf", f"theme={theme}\n", sudo=True)
        # enable_service(self.ctx, "some-package.service")

        # Commands that change the system go through ctx.run (skipped in dry-run);
        # read-only checks through ctx.query (always run):
        # if self.ctx.query(["some-tool", "--status"]).returncode != 0:
        #     self.ctx.run(["some-tool", "--init"], describe="initialise some-tool")
