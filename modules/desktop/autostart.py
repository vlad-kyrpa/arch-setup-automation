"""Session autostart entries for this user: add programs, turn existing entries off or on.

    handlers:
      - ref: desktop/autostart
        options:
          disable: [some-entry]     # names from /etc/xdg/autostart, without .desktop
          enable: [other-entry]     # drops a "disabled" override again
          add:                      # programs to start at login
            some-app: {name: Some App, exec: some-app --hidden}

Disabling writes ~/.config/autostart/<name>.desktop with Hidden=true, which
overrides the system entry and survives package updates. This is what
unticking an entry in Session and Startup does. Added programs get a file in
the same directory and are ignored while not installed (TryExec); to stop
starting one, move its name from `add` to `disable`. Applies at the next login.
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

ADDED = """\
# Managed by arch-setup (modules/desktop/autostart.py).
[Desktop Entry]
Type=Application
Name={name}
Exec={exec}
TryExec={program}
"""


class Handler(infra.Handler):
    description = "Session autostart: add/disable/enable entries"
    requires = ("xfce4-session",)

    def apply(self):
        disable = self.options.get("disable") or []
        enable = self.options.get("enable") or []
        add = self.options.get("add") or {}
        changed = False
        for name in disable:
            changed |= infra.write_file(self.ctx, f"{USER_DIR}/{name}.desktop", CONTENT.format(name=name))
        for name in enable:
            path = infra.expand_path(f"{USER_DIR}/{name}.desktop")
            # Only an override that hides the entry; keep customised ones.
            if path.is_file() and "Hidden=true" in path.read_text().splitlines():
                changed |= infra.remove_file(self.ctx, path)
        for name, entry in add.items():
            command = (entry or {}).get("exec")
            if not command:
                raise infra.SetupError(f"autostart entry '{name}' has no exec")
            changed |= infra.write_file(self.ctx, f"{USER_DIR}/{name}.desktop", ADDED.format(
                name=entry.get("name", name), exec=command, program=command.split()[0]))
        if changed:
            self.ctx.notice("Autostart entries changed; log out and back in to apply.")
