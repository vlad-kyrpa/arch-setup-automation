"""Xorg software cursor: fixes an invisible mouse pointer.

On some laptops (hybrid Intel+NVIDIA, some AMD) the modesetting driver's
hardware cursor plane is never drawn: the pointer moves and clicks, but you
cannot see it. Forcing the software cursor makes Xorg draw it itself.

    handlers:
      - ref: desktop/xorg-swcursor
        options:
          enabled: true      # false removes the drop-in again

Writes /etc/X11/xorg.conf.d/20-swcursor.conf. Takes effect after Xorg
restarts (log out and back in, or reboot).
"""

from pathlib import Path

import infrastructure as infra

CONFIG = Path("/etc/X11/xorg.conf.d/20-swcursor.conf")

CONTENT = """\
# Managed by arch-setup (modules/desktop/xorg-swcursor.py).
# Draw the mouse pointer in software: the hardware cursor is invisible here.
Section "Device"
    Identifier "modesetting-swcursor"
    Driver     "modesetting"
    Option     "SWcursor" "true"
EndSection
"""


class Handler(infra.Handler):
    description = "Xorg: force the software cursor (invisible pointer fix)"
    requires = ("xorg-server",)

    def apply(self):
        if not self.options.get("enabled", True):
            infra.remove_file(self.ctx, CONFIG, sudo=True)
            return
        if infra.write_file(self.ctx, CONFIG, CONTENT, sudo=True, mode=0o644):
            self.ctx.notice("Software cursor configured; log out and back in (or reboot) to see the pointer.")
