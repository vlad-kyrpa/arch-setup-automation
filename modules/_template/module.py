"""Template for a module's code. Only needed when config.yaml alone can't do
the job; delete it otherwise. Folders starting with "_" are never loaded.
"""

import infrastructure as infra
# from .utils import helper        # siblings in this folder are importable


class Module(infra.Module):
    # Skipped unless this module's config.yaml lists these packages (and,
    # outside dry-run, they are installed).
    requires = ("some-package",)

    # One summary line per method; one failing does not stop the others.
    # steps = ("config", "plugins")      # default: ("apply",)

    def apply(self):
        font = self.options.get("font")
        self.log.debug("using font %s", font)

        # Bundled files live in this folder:
        # infra.copy_file(self.ctx, self.dir / "config.ini", "~/.config/some-package/config.ini", backup=True)
        # infra.write_file(self.ctx, "/etc/some-package.conf", f"font={font}\n", sudo=True)
        # self.render("templates/colors.conf", "~/.config/some-package/colors.conf")   # global palette

        # Commands that change the system go through ctx.run (skipped in dry-run);
        # read-only checks through ctx.query (always run):
        # if self.ctx.query(["some-tool", "--status"]).returncode != 0:
        #     self.ctx.run(["some-tool", "--init"], describe="initialise some-tool")
