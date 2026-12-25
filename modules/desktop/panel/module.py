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
processor power item (files/arch-setup-tdp.sh, the `genmon` item; needs an AMD processor
with integrated graphics, shows "-- W" elsewhere) and the icons in icons/ (e.g.
arch-logo-symbolic) into ~/.local/share/icons/hicolor. "-symbolic" icons are
recolored by GTK to the panel's text color, so they match light and dark themes.
The layout needs a running XFCE session; skipped otherwise.
"""

import re

import infrastructure as infra

ICONS = "~/.local/share/icons/hicolor/scalable/apps"
TDP_SCRIPT = "/usr/local/bin/arch-setup-tdp"
CHANNEL = "xfce4-panel"
PLUGIN_PATH = re.compile(r"/plugins/plugin-(\d+)")


class Module(infra.Module):
    steps = ("files", "layout")

    # -- files ---------------------------------------------------------------------
    def files(self):
        self.write_file_from_palette_template("templates/gtk.css", "~/.config/gtk-3.0/gtk.css")
        infra.copy_file_if_changed(self.ctx, self.dir / "files/arch-setup-tdp.sh", TDP_SCRIPT,
                                   sudo=True, mode=0o755)
        for icon in sorted((self.dir / "icons").glob("*.svg")):
            infra.copy_file_if_changed(self.ctx, icon, f"{ICONS}/{icon.name}", mode=0o644)

    # -- layout --------------------------------------------------------------------
    def layout(self):
        self.skip_step_unless_packages_installed("xfce4-panel", "xfconf")
        infra.skip_step_unless_xfconf_available()
        self.plugin_types = self.read_plugin_types()

        if "dark_mode" in self.options:
            self.set_property("/panels/dark-mode", bool(self.options["dark_mode"]))
        restart = False
        for number, panel in (self.options.get("panels") or {}).items():
            restart |= self.apply_panel(int(number), panel)
        for plugin_type, properties in (self.options.get("plugins") or {}).items():
            self.set_properties_of_all_plugins(plugin_type, properties or {})
        if restart:
            self.ctx.run(["xfce4-panel", "-r"], describe="restart xfce4-panel")

    def apply_panel(self, number: int, panel: dict | bool | None) -> bool:
        """Returns whether the panel must be restarted."""
        if panel is False:
            return self.remove_panel(number)
        properties = dict(panel or {})
        items = properties.pop("items", None)
        for name, value in properties.items():
            self.set_property(f"/panels/panel-{number}/{name}", value)
        return items is not None and self.arrange_items(number, items)

    def remove_panel(self, number: int) -> bool:
        """Drop panel N from the list of shown panels. Its /panels/panel-N
        settings stay, so adding N to /panels again restores it."""
        shown = infra.read_xfconf_int_list(self.ctx, CHANNEL, "/panels")
        if number not in shown:
            return False
        remaining = [n for n in shown if n != number]
        if not remaining:
            raise infra.SetupError(f"panel {number} is the only panel; not removing it")
        infra.write_xfconf_int_list(self.ctx, CHANNEL, "/panels", remaining,
                                    describe=f"remove panel {number}")
        return True

    def arrange_items(self, number: int, items: list[str | dict]) -> bool:
        """Make panel N contain exactly ``items``, in order. Plugins already on
        the panel are reused by type (keeping their settings), missing ones are
        created. Returns whether the plugin list changed."""
        ids_property = f"/panels/panel-{number}/plugin-ids"
        current_ids = infra.read_xfconf_int_list(self.ctx, CHANNEL, ids_property)
        unused_ids = list(current_ids)
        wanted_ids = [self.reuse_or_create_plugin(number, item, unused_ids) for item in items]
        if wanted_ids == current_ids:
            return False

        names = ", ".join(self.plugin_types[plugin_id] for plugin_id in wanted_ids)
        infra.write_xfconf_int_list(self.ctx, CHANNEL, ids_property, wanted_ids,
                                    describe=f"panel {number}: items = {names}")
        for plugin_id in unused_ids:  # so `plugins:` settings are not written to removed ones
            self.plugin_types.pop(plugin_id, None)
        return True

    # -- plugins (panel items) -------------------------------------------------------
    def read_plugin_types(self) -> dict[int, str]:
        """Plugin id -> type, for every configured plugin."""
        types = {}
        for path, value in infra.read_xfconf_subtree(self.ctx, CHANNEL, "/plugins").items():
            match = PLUGIN_PATH.fullmatch(path)
            if match:
                types[int(match[1])] = value
        return types

    def reuse_or_create_plugin(self, panel_number: int, item: str | dict,
                               unused_ids: list[int]) -> int:
        """The id of a plugin for ``item``, taken out of ``unused_ids`` if one fits."""
        properties = {"type": item} if isinstance(item, str) else dict(item)
        plugin_type = properties.pop("type", None)
        if not plugin_type:
            raise infra.SetupError(f"panel item {item} has no type")

        for plugin_id in unused_ids:
            if self.plugin_types.get(plugin_id) == plugin_type:
                unused_ids.remove(plugin_id)
                break
        else:
            plugin_id = self.create_plugin(panel_number, plugin_type)
        for name, value in properties.items():
            self.set_property(f"/plugins/plugin-{plugin_id}/{name}", value)
        return plugin_id

    def create_plugin(self, panel_number: int, plugin_type: str) -> int:
        plugin_id = max(self.plugin_types, default=0) + 1
        self.ctx.run(["xfconf-query", "-c", CHANNEL, "-p", f"/plugins/plugin-{plugin_id}",
                      "-n", "-t", "string", "-s", plugin_type],
                     describe=f"panel {panel_number}: add {plugin_type} (plugin-{plugin_id})")
        self.plugin_types[plugin_id] = plugin_type
        return plugin_id

    def set_properties_of_all_plugins(self, plugin_type: str, properties: dict):
        plugin_ids = [plugin_id for plugin_id, kind in self.plugin_types.items()
                      if kind == plugin_type]
        if not plugin_ids:
            self.log.info("  panel has no '%s' plugin; add it to `items` "
                          "or via Panel -> Add New Items", plugin_type)
        for plugin_id in plugin_ids:
            for name, value in properties.items():
                self.set_property(f"/plugins/plugin-{plugin_id}/{name}", value)

    def set_property(self, prop: str, value):
        infra.set_xfconf_property(self.ctx, CHANNEL, prop, value)
