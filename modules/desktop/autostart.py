"""Session autostart entries: turn individual ones off or back on for this user.

    handlers:
      - ref: desktop/autostart
        options:
          disable: [some-entry]     # names from /etc/xdg/autostart, without .desktop
          enable: [other-entry]     # drops a "disabled" override again

Disabling writes ~/.config/autostart/<name>.desktop with Hidden=true, which
overrides the system entry and survives package updates. This is what
unticking an entry in Session and Startup does. Applies at the next login.
"""

import infrastructure as infra

USER_DIR = "~/.config/autostart"

CONTENT = """\
# Managed by arch-setup (modules/desktop/autostart.py).
[Desktop Entry]
Type=Application
Name={name}
Hidden=true
"""


class Handler(infra.Handler):
    description = "Session autostart: disable/enable entries"
    requires = ("xfce4-session",)

    def apply(self):
        disable = self.options.get("disable") or []
        enable = self.options.get("enable") or []
        changed = False
        for name in disable:
            changed |= infra.write_file(self.ctx, f"{USER_DIR}/{name}.desktop", CONTENT.format(name=name))
        for name in enable:
            path = infra.expand_path(f"{USER_DIR}/{name}.desktop")
            # Only an override that hides the entry; keep customised ones.
            if path.is_file() and "Hidden=true" in path.read_text().splitlines():
                changed |= infra.remove_file(self.ctx, path)
        if changed:
            self.ctx.notice("Autostart entries changed; log out and back in to apply.")
