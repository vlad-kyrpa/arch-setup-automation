"""CPU limit and screen brightness that follow the charger.

    handlers:
      - ref: power/ac-battery
        options:
          enabled: true      # false removes everything again (reboot for CPU defaults)
          ac:      {boost: true,  max_freq_mhz: 4000, brightness: 100}
          battery: {boost: false, max_freq_mhz: 2400, brightness: 20}

Only picks limits inside the CPU's stock range (no overclocking). Installs a
script, its config, a systemd service that runs at boot, and a udev rule that
runs the service on plug/unplug. Brightness is set only when the power source
changes, so manual adjustments stay until then.
"""

from pathlib import Path

import infrastructure as infra

SCRIPT = Path("/usr/local/bin/arch-setup-power")
CONFIG = Path("/etc/arch-setup-power.conf")
UNIT = "arch-setup-power.service"
SERVICE = Path("/etc/systemd/system") / UNIT
RULE = Path("/etc/udev/rules.d/90-arch-setup-power.rules")

HEADER = "# Managed by arch-setup (modules/power/ac-battery.py).\n"

SERVICE_CONTENT = HEADER + f"""\
[Unit]
Description=CPU limit and brightness for the current power source
StartLimitIntervalSec=0

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart={SCRIPT}

[Install]
WantedBy=multi-user.target
"""

RULE_CONTENT = HEADER + f"""\
ACTION=="change", SUBSYSTEM=="power_supply", ATTR{{type}}=="Mains", RUN+="/usr/bin/systemctl --no-block restart {UNIT}"
"""


class Handler(infra.Handler):
    description = "CPU limit + brightness on AC / battery"

    def _profile(self, name: str) -> str:
        profile = self.options.get(name) or {}
        boost, mhz, brightness = (profile.get(k) for k in ("boost", "max_freq_mhz", "brightness"))
        if type(boost) is not bool:
            raise infra.SetupError(f"power/ac-battery: {name}.boost must be true or false")
        if type(mhz) is not int or not 400 <= mhz <= 10000:
            raise infra.SetupError(f"power/ac-battery: {name}.max_freq_mhz must be a number in MHz, e.g. 2400")
        if type(brightness) is not int or not 1 <= brightness <= 100:
            raise infra.SetupError(f"power/ac-battery: {name}.brightness must be 1-100")
        prefix = name.upper()
        return f"{prefix}_BOOST={int(boost)}\n{prefix}_MAX_KHZ={mhz * 1000}\n{prefix}_BRIGHTNESS={brightness}\n"

    def apply(self):
        if not self.options.get("enabled", True):
            self._remove()
            return
        config = HEADER + self._profile("ac") + self._profile("battery")
        changed = infra.write_file(self.ctx, CONFIG, config, sudo=True, mode=0o644)
        changed |= infra.copy_file(self.ctx, self.dir / "ac-battery.sh", SCRIPT, sudo=True, mode=0o755)
        if infra.write_file(self.ctx, SERVICE, SERVICE_CONTENT, sudo=True, mode=0o644):
            self.ctx.run(["systemctl", "daemon-reload"], sudo=True)
        if infra.write_file(self.ctx, RULE, RULE_CONTENT, sudo=True, mode=0o644):
            self.ctx.run(["udevadm", "control", "--reload"], sudo=True)
        if changed:
            self.ctx.run([SCRIPT, "--force"], sudo=True, describe="apply power settings now")
        infra.enable_service(self.ctx, UNIT, now=True)

    def _remove(self):
        if SERVICE.exists():
            infra.disable_service(self.ctx, UNIT)
        removed = [infra.remove_file(self.ctx, path, sudo=True) for path in (RULE, SERVICE, SCRIPT, CONFIG)]
        if any(removed):
            self.ctx.run(["systemctl", "daemon-reload"], sudo=True)
            self.ctx.run(["udevadm", "control", "--reload"], sudo=True)
            self.ctx.notice("Power settings removed; reboot to restore the CPU defaults.")
