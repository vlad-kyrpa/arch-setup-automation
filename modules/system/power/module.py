"""CPU limit and screen brightness that follow the charger.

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
SERVICE = "arch-setup-power.service"
SERVICE_FILE = Path("/etc/systemd/system/arch-setup-power.service")
UDEV_RULE_FILE = Path("/etc/udev/rules.d/90-arch-setup-power.rules")


class Module(infra.Module):
    def apply(self):
        if self.options.get("enabled", True):
            self.install()
        else:
            self.uninstall()

    def install(self):
        changed = self.write_power_limits()
        changed |= infra.copy_file_if_changed(self.ctx, self.dir / "files/arch-setup-power.sh",
                                              SCRIPT, sudo=True, mode=0o755)
        infra.install_systemd_unit_file(
            self.ctx, self.dir / "files/arch-setup-power.service", SERVICE_FILE)
        infra.install_udev_rule_file(
            self.ctx, self.dir / "files/90-arch-setup-power.rules", UDEV_RULE_FILE)
        if changed:
            self.ctx.run([SCRIPT, "--force"], sudo=True, describe="apply power settings now")
        infra.enable_service(self.ctx, SERVICE, now=True)

    def uninstall(self):
        if SERVICE_FILE.exists():
            infra.disable_service(self.ctx, SERVICE)
        files = (UDEV_RULE_FILE, SERVICE_FILE, SCRIPT, CONFIG)
        removed = [infra.remove_file_if_exists(self.ctx, path, sudo=True) for path in files]
        if any(removed):
            infra.reload_systemd_unit_files(self.ctx)
            infra.reload_udev_rules(self.ctx)
            self.ctx.notice("Power settings removed; reboot to restore the CPU defaults.")

    def write_power_limits(self) -> bool:
        """The config file that the script reads."""
        values = {**self.read_limits("ac"), **self.read_limits("battery")}
        content = infra.render_template(self.dir / "templates/arch-setup-power.conf", values)
        return infra.write_file_if_changed(self.ctx, CONFIG, content, sudo=True, mode=0o644)

    def read_limits(self, source: str) -> dict[str, int]:
        """Validated template values for one power source (``ac`` or ``battery``)."""
        limits = self.options.get(source) or {}
        boost = limits.get("boost")
        max_mhz = limits.get("max_freq_mhz")
        brightness = limits.get("brightness")
        if type(boost) is not bool:
            raise infra.SetupError(f"power: {source}.boost must be true or false")
        if type(max_mhz) is not int or not 400 <= max_mhz <= 10000:
            raise infra.SetupError(
                f"power: {source}.max_freq_mhz must be a number in MHz, e.g. 2400")
        if type(brightness) is not int or not 1 <= brightness <= 100:
            raise infra.SetupError(f"power: {source}.brightness must be 1-100")
        return {f"{source}_boost": int(boost),
                f"{source}_max_khz": max_mhz * 1000,
                f"{source}_brightness": brightness}
