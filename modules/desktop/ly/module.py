"""ly display manager: set keys in /etc/ly/config.ini.

The packaged file stays the base (it documents every option), and only the
keys listed in ``options.settings`` are changed. A key that is commented out
is uncommented and set; a key that does not exist in this ly version is
reported, never invented.

    options:
      settings:
        animation: matrix
        clock: "%c"
"""

from pathlib import Path

import infrastructure as infra

CONFIG = Path("/etc/ly/config.ini")


class Module(infra.Module):
    requires = ("ly",)

    def apply(self):
        settings = self.options.get("settings") or {}
        if not settings:
            self.log.info("  no ly settings configured; packaged defaults are used")
            return
        if not CONFIG.exists():
            raise infra.SkipStep(f"{CONFIG} does not exist yet (ly is installed on a real run)")

        values = {key: format_ly_value(value) for key, value in settings.items()}
        content, unknown = infra.replace_documented_ini_values(
            CONFIG.read_text(encoding="utf-8"), values)
        if unknown:
            self.log.warning("ly settings not present in %s, ignored: %s",
                             CONFIG, ", ".join(unknown))
        infra.write_file_if_changed(self.ctx, CONFIG, content, sudo=True, mode=0o644, backup=True)


def format_ly_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return "null" if value is None else str(value)
