"""Xorg drop-ins in /etc/X11/xorg.conf.d, active after Xorg restarts (log out and back in).

software_cursor: on some laptops (hybrid Intel+NVIDIA, some AMD) the
modesetting driver's hardware cursor plane is never drawn: the pointer moves
and clicks, but you cannot see it. The software cursor makes Xorg draw it
itself. false removes the drop-in again.

keyboard: 00-keyboard.conf is the same file ``localectl set-x11-keymap``
writes, so the layouts work in every X session without a running desktop.
"""

from pathlib import Path

import infrastructure as infra

XORG_CONF = Path("/etc/X11/xorg.conf.d")

SWCURSOR = """\
# Managed by arch-setup (modules/xorg).
# Draw the mouse pointer in software: the hardware cursor is invisible here.
Section "Device"
    Identifier "modesetting-swcursor"
    Driver     "modesetting"
    Option     "SWcursor" "true"
EndSection
"""


def render_keyboard(layouts: list[str], variants: list[str], options: list[str]) -> str:
    lines = [
        "# Managed by arch-setup (modules/xorg).",
        'Section "InputClass"',
        '    Identifier "system-keyboard"',
        '    MatchIsKeyboard "on"',
        f'    Option "XkbLayout" "{",".join(layouts)}"',
    ]
    if any(variants):
        lines.append(f'    Option "XkbVariant" "{",".join(variants)}"')
    if options:
        lines.append(f'    Option "XkbOptions" "{",".join(options)}"')
    lines.append("EndSection")
    return "\n".join(lines) + "\n"


class Module(infra.Module):
    steps = ("software_cursor", "keyboard")
    requires = ("xorg-server",)

    def software_cursor(self):
        path = XORG_CONF / "20-swcursor.conf"
        if not self.options.get("software_cursor", False):
            infra.remove_file(self.ctx, path, sudo=True)
        elif infra.write_file(self.ctx, path, SWCURSOR, sudo=True, mode=0o644):
            self.ctx.notice("Software cursor configured; log out and back in (or reboot) to see the pointer.")

    def keyboard(self):
        keyboard = self.options.get("keyboard")
        if not keyboard:
            return
        layouts = [str(x) for x in keyboard.get("layouts") or ["us"]]
        variants = [str(x) for x in keyboard.get("variants") or []]
        options = [str(x) for x in keyboard.get("options") or []]
        if variants and len(variants) != len(layouts):
            raise infra.SetupError(f"keyboard: {len(variants)} variants for {len(layouts)} layouts")
        if infra.write_file(self.ctx, XORG_CONF / "00-keyboard.conf", render_keyboard(layouts, variants, options),
                            sudo=True, mode=0o644, backup=True):
            self.ctx.notice("Keyboard layouts changed; log out and back in to use them.")
