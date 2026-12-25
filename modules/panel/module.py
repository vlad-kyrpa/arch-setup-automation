"""XFCE panel (top bar): panel properties and per-plugin settings.

    options:
      dark_mode: true                     # /panels/dark-mode (panel follows the dark variant)
      panels:                             # panel number -> properties of /panels/panel-N
        1:
          size: 28
          items:                          # optional: exact plugin order on this panel
            - applicationsmenu
            - tasklist
            - {type: separator, expand: true, style: 0}   # dict = type + props for this item
            - systray
            - clock
            - actions
        2: false                          # take this panel off the desktop (settings are kept)
      plugins:                            # plugin type -> properties, applied to every
        applicationsmenu:                 # instance of that type already on the panel
          show-button-title: false
          button-icon: arch-logo-symbolic
        whiskermenu:
          show-button-title: false
          button-icon: arch-logo-symbolic
        clock:
          digital-format: "%a %d %b  %H:%M"

Plugin types are the names in `xfconf-query -c xfce4-panel -p /plugins -l -v`
(applicationsmenu, whiskermenu, clock, systray, pulseaudio, ...). A type that
is not on the panel is reported and ignored: add the item via Panel ->
Add New Items, then rerun.

Also installs the panel colors (templates/gtk.css), the script behind the
processor power item (tdp-widget.sh, the `genmon` item; needs an AMD processor
with integrated graphics, shows "-- W" elsewhere) and the icons in icons/ (e.g.
arch-logo-symbolic) into ~/.local/share/icons/hicolor. "-symbolic" icons are
recolored by GTK to the panel's text color, so they match light and dark themes.
The layout needs a running XFCE session; skipped otherwise.
"""

import re

import infrastructure as infra

ICONS = "~/.local/share/icons/hicolor/scalable/apps"
TDP_SCRIPT = "/usr/local/bin/arch-setup-tdp"
PLUGIN_LINE = re.compile(r"^/plugins/(plugin-\d+)\s+(\S+)\s*$")


class Module(infra.Module):
    steps = ("files", "layout")

    def files(self):
        self.render("templates/gtk.css", "~/.config/gtk-3.0/gtk.css")
        infra.copy_file(self.ctx, self.dir / "tdp-widget.sh", TDP_SCRIPT, sudo=True, mode=0o755)
        for src in sorted((self.dir / "icons").glob("*.svg")):
            infra.copy_file(self.ctx, src, f"{ICONS}/{src.name}", mode=0o644)

    def layout(self):
        self.require("xfce4-panel", "xfconf")
        infra.require_xfconf()
        if "dark_mode" in self.options:
            infra.xfconf_set(self.ctx, "xfce4-panel", "/panels/dark-mode", bool(self.options["dark_mode"]))

        self.found = self.plugins()
        restart = False
        for number, props in (self.options.get("panels") or {}).items():
            if props is False:
                restart |= self.remove_panel(int(number))
                continue
            props = dict(props or {})
            items = props.pop("items", None)
            for prop, value in props.items():
                infra.xfconf_set(self.ctx, "xfce4-panel", f"/panels/panel-{number}/{prop}", value)
            if items is not None:
                restart |= self.apply_layout(int(number), items)

        for plugin_type, props in (self.options.get("plugins") or {}).items():
            ids = [pid for pid, kind in self.found.items() if kind == plugin_type]
            if not ids:
                self.log.info("  panel has no '%s' plugin; add it to `items` or via Panel -> Add New Items", plugin_type)
            for pid in ids:
                for prop, value in (props or {}).items():
                    infra.xfconf_set(self.ctx, "xfce4-panel", f"/plugins/{pid}/{prop}", value)

        if restart:
            self.ctx.run(["xfce4-panel", "-r"], describe="restart xfce4-panel")

    def remove_panel(self, number: int) -> bool:
        """Drop panel N from the list of shown panels. Its /panels/panel-N
        settings stay, so adding N to /panels again restores it."""
        current = self.int_array("/panels")
        wanted = [n for n in current if n != number]
        if wanted == current:
            return False
        if not wanted:
            raise infra.SetupError(f"panel {number} is the only panel; not removing it")
        self.set_int_array("/panels", wanted, f"remove panel {number}")
        return True

    # -- layout --------------------------------------------------------------------
    def apply_layout(self, number: int, items: list) -> bool:
        """Make panel N contain exactly ``items``, in order. Plugins already on
        the panel are reused by type (keeping their settings); missing ones are
        created. Returns True when the plugin list changed (panel restart)."""
        prop = f"/panels/panel-{number}/plugin-ids"
        current = self.int_array(prop)
        reusable: dict[str, list[int]] = {}
        for pid in current:
            reusable.setdefault(self.found.get(f"plugin-{pid}", ""), []).append(pid)
        next_id = max([int(k.split("-")[1]) for k in self.found] + [0]) + 1

        wanted: list[int] = []
        for item in items:
            spec = {"type": item} if isinstance(item, str) else dict(item)
            plugin_type = spec.pop("type", None)
            if not plugin_type:
                raise infra.SetupError(f"panel item {item} has no type")
            if reusable.get(plugin_type):
                pid = reusable[plugin_type].pop(0)
            else:
                pid, next_id = next_id, next_id + 1
                self.ctx.run(["xfconf-query", "-c", "xfce4-panel", "-p", f"/plugins/plugin-{pid}",
                              "-n", "-t", "string", "-s", plugin_type],
                             describe=f"panel {number}: add {plugin_type} (plugin-{pid})")
                self.found[f"plugin-{pid}"] = plugin_type
            for key, value in spec.items():   # per-item props, e.g. separator expand
                infra.xfconf_set(self.ctx, "xfce4-panel", f"/plugins/plugin-{pid}/{key}", value)
            wanted.append(pid)

        if wanted == current:
            return False
        self.set_int_array(prop, wanted,
                           f"panel {number}: items = {', '.join(self.found[f'plugin-{p}'] for p in wanted)}")
        # Keep self.found to plugins that are on a panel, so `plugins:` props
        # are not written to removed ones.
        for pid in set(current) - set(wanted):
            self.found.pop(f"plugin-{pid}", None)
        return True

    def set_int_array(self, prop: str, values: list[int], describe: str):
        args = [a for value in values for a in ("-t", "int", "-s", str(value))]
        self.ctx.run(["xfconf-query", "-c", "xfce4-panel", "-p", prop, "-n", "--force-array", *args],
                     describe=describe)

    def int_array(self, prop: str) -> list[int]:
        result = self.ctx.query(["xfconf-query", "-c", "xfce4-panel", "-p", prop])
        if result.returncode != 0:
            return []
        # One value per line, after a "Value is an array with N items:" header.
        return [int(line) for line in result.stdout.splitlines() if line.strip().isdigit()]

    def plugins(self) -> dict[str, str]:
        """plugin id (plugin-N) -> plugin type, for every configured plugin."""
        result = self.ctx.query(["xfconf-query", "-c", "xfce4-panel", "-p", "/plugins", "-l", "-v"])
        found = {}
        for line in result.stdout.splitlines():
            match = PLUGIN_LINE.match(line)
            if match:
                found[match.group(1)] = match.group(2)
        return found
