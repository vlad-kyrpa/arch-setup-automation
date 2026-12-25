"""Is there a graphical session whose settings can be changed?"""

import os


def is_desktop_session_running() -> bool:
    has_display = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    return bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS") and has_display)
