"""Generic preset: apply a list of xfconf properties.

    handlers:
      - ref: appearance/xfconf
        options:
          settings:
            - {channel: xsettings, property: /Gtk/FontName, value: "Noto Sans Mono 10"}
            - {channel: xfwm4, property: /general/use_compositing, value: true}
            - {channel: xfce4-panel, property: /panels/dark-mode, value: true, type: bool}

The value type is derived from YAML (string/int/bool/float) unless ``type``
is given. Needs a running XFCE session; skipped otherwise.
"""

import infrastructure as infra


class Handler(infra.Handler):
    description = "apply xfconf properties from options.settings"
    requires = ("xfconf",)

    def apply(self):
        settings = self.options.get("settings") or []
        if not settings:
            return
        infra.require_xfconf()
        for entry in settings:
            missing = {"channel", "property", "value"} - set(entry)
            if missing:
                raise infra.SetupError(f"xfconf setting {entry} lacks {', '.join(sorted(missing))}")
            infra.xfconf_set(self.ctx, entry["channel"], entry["property"], entry["value"], entry.get("type"))
