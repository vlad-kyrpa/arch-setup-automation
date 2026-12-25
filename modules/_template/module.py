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
        # infra.copy_file_if_changed(self.ctx, self.dir / "files/config.ini",
        #                            "~/.config/some-package/config.ini", backup=True)
        # infra.write_file_if_changed(self.ctx, "/etc/some-package.conf", content, sudo=True)
        # Colors from the global palette:
        # self.write_file_from_palette_template("templates/colors.conf",
        #                                       "~/.config/some-package/colors.conf")

        # Commands that change the system go through ctx.run (skipped in dry-run);
        # read-only checks through ctx.query (always run):
        # if self.ctx.query(["some-tool", "--status"]).returncode != 0:
        #     self.ctx.run(["some-tool", "--init"], describe="initialise some-tool")
