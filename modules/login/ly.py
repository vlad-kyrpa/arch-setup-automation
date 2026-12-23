"""ly display manager: set keys in /etc/ly/config.ini.

The packaged file stays the base (it documents every option), and only the
keys listed in ``options.settings`` are changed. A key that is commented out
is uncommented and set; a key that does not exist in this ly version is
reported, never invented.

    handlers:
      - ref: login/ly
        options:
          settings:
            animation: matrix
            clock: "%c"
"""

import re
from pathlib import Path

import infrastructure as infra

CONFIG = Path("/etc/ly/config.ini")


def _format(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    return str(value)


def apply_settings(text: str, settings: dict) -> tuple[str, list[str]]:
    """Return the new file content and the keys that were not found."""
    lines = text.splitlines()
    unknown = []
    for key, value in settings.items():
        active = re.compile(rf"^\s*{re.escape(key)}\s*=")
        commented = re.compile(rf"^\s*#\s*{re.escape(key)}\s*=")
        new_line = f"{key} = {_format(value)}"
        index = next((i for i, line in enumerate(lines) if active.match(line)), None)
        if index is None:
            index = next((i for i, line in enumerate(lines) if commented.match(line)), None)
        if index is None:
            unknown.append(key)
        else:
            lines[index] = new_line
    return "\n".join(lines) + "\n", unknown


class Handler(infra.Handler):
    description = "ly: apply settings to /etc/ly/config.ini"
    requires = ("ly",)

    def apply(self):
        settings = self.options.get("settings") or {}
        if not settings:
            self.log.info("  no ly settings configured; packaged defaults are used")
            return
        if not CONFIG.exists():
            raise infra.Skip(f"{CONFIG} does not exist yet (ly is installed on a real run)")

        new, unknown = apply_settings(CONFIG.read_text(encoding="utf-8"), settings)
        if unknown:
            self.log.warning("ly settings not present in %s, ignored: %s", CONFIG, ", ".join(unknown))
        infra.write_file(self.ctx, CONFIG, new, sudo=True, mode=0o644, backup=True)
