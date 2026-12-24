"""Script behind the panel's power reading (watts drawn by the processor chip).

    handlers:
      - power/tdp-widget

Installs /usr/local/bin/arch-setup-tdp. The panel item itself is the `genmon`
entry under appearance/xfce-panel -> items. Reads the amdgpu power sensor, so
it needs an AMD processor with integrated graphics; shows "-- W" elsewhere.
"""

import infrastructure as infra

SCRIPT = "/usr/local/bin/arch-setup-tdp"


class Handler(infra.Handler):
    description = "panel widget: processor power in watts"
    requires = ("xfce4-genmon-plugin",)

    def apply(self):
        infra.copy_file(self.ctx, self.dir / "tdp-widget.sh", SCRIPT, sudo=True, mode=0o755)
