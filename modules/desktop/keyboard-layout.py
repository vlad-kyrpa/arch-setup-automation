"""System-wide X11 keyboard layouts (e.g. English + Ukrainian).

Writes /etc/X11/xorg.conf.d/00-keyboard.conf (the same file
``localectl set-x11-keymap`` writes), so it works in every X session without
a running desktop. XFCE uses it as long as its Keyboard settings keep
"Use system defaults" on.

    handlers:
      - ref: desktop/keyboard-layout
        options:
          layouts: [us, ua]                 # first one is the default
          variants: ["", ""]                # optional, one per layout ("" = default)
          options: [grp:alt_shift_toggle]   # switch key; e.g. grp:win_space_toggle, grp:caps_toggle

Takes effect after Xorg restarts (log out and back in, or reboot).
"""

from pathlib import Path

import infrastructure as infra

CONFIG = Path("/etc/X11/xorg.conf.d/00-keyboard.conf")


def render(layouts: list[str], variants: list[str], options: list[str]) -> str:
    lines = [
        "# Managed by arch-setup (modules/desktop/keyboard-layout.py).",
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


class Handler(infra.Handler):
    description = "X11 keyboard layouts -> /etc/X11/xorg.conf.d/00-keyboard.conf"
    requires = ("xorg-server",)

    def apply(self):
        layouts = [str(x) for x in self.options.get("layouts") or ["us"]]
        variants = [str(x) for x in self.options.get("variants") or []]
        options = [str(x) for x in self.options.get("options") or []]
        if variants and len(variants) != len(layouts):
            raise infra.SetupError(f"keyboard-layout: {len(variants)} variants for {len(layouts)} layouts")
        if infra.write_file(self.ctx, CONFIG, render(layouts, variants, options), sudo=True, mode=0o644, backup=True):
            self.ctx.notice("Keyboard layouts changed; log out and back in to use them.")
