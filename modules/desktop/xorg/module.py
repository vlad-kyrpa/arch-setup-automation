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

SOFTWARE_CURSOR_CONFIG = Path("/etc/X11/xorg.conf.d/20-swcursor.conf")
KEYBOARD_CONFIG = Path("/etc/X11/xorg.conf.d/00-keyboard.conf")


class Module(infra.Module):
    steps = ("software_cursor", "keyboard")
    requires = ("xorg-server",)

    def software_cursor(self):
        if not self.options.get("software_cursor", False):
            infra.remove_file_if_exists(self.ctx, SOFTWARE_CURSOR_CONFIG, sudo=True)
            return
        changed = infra.copy_file_if_changed(self.ctx, self.dir / "files/20-swcursor.conf",
                                             SOFTWARE_CURSOR_CONFIG, sudo=True, mode=0o644)
        if changed:
            self.ctx.notice("Software cursor configured; log out and back in (or reboot) "
                            "to see the pointer.")

    def keyboard(self):
        keyboard = self.options.get("keyboard")
        if not keyboard:
            return
        layouts = list_as_strings(keyboard.get("layouts")) or ["us"]
        variants = list_as_strings(keyboard.get("variants"))
        options = list_as_strings(keyboard.get("options"))
        if variants and len(variants) != len(layouts):
            raise infra.SetupError(
                f"keyboard: {len(variants)} variants for {len(layouts)} layouts")

        content = format_keyboard_config(layouts, variants, options)
        if infra.write_file_if_changed(self.ctx, KEYBOARD_CONFIG, content,
                                       sudo=True, mode=0o644, backup=True):
            self.ctx.notice("Keyboard layouts changed; log out and back in to use them.")


def list_as_strings(values: list | None) -> list[str]:
    return [str(value) for value in values or []]


def format_keyboard_config(layouts: list[str], variants: list[str], options: list[str]) -> str:
    lines = [
        "# Managed by arch-setup (module xorg).",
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
