#!/bin/sh
# Managed by arch-setup (modules/power/tdp-widget.sh).
# Output for the XFCE panel's genmon plugin: power drawn by the processor chip
# (CPU + graphics), lightly smoothed. Tooltip: exact values + battery draw.
for hwmon in /sys/class/hwmon/hwmon*; do
    [ "$(cat "$hwmon/name" 2>/dev/null)" = amdgpu ] || continue
    chip=$(cat "$hwmon/power1_input" 2>/dev/null || cat "$hwmon/power1_average" 2>/dev/null)
    [ -n "$chip" ] && break
done
[ -n "$chip" ] || { echo "<txt> -- W </txt><tool>No chip power sensor found</tool>"; exit 0; }

# The sensor jumps by several watts between reads: average with the last value.
state=${XDG_RUNTIME_DIR:-/tmp}/arch-setup-tdp
last=$(cat "$state" 2>/dev/null)
case $last in ''|*[!0-9]*) last=$chip ;; esac
smooth=$(( (last + chip) / 2 ))
echo "$smooth" > "$state"

tooltip="Processor chip (CPU + graphics): $((chip / 1000000)) W now"
for battery in /sys/class/power_supply/BAT*; do
    [ "$(cat "$battery/status" 2>/dev/null)" = Discharging ] || continue
    draw=$(cat "$battery/power_now" 2>/dev/null) || continue
    tooltip="$tooltip
Whole laptop, from battery: $((draw / 1000000)) W"
done
printf '<txt> %2d W </txt><tool>%s</tool>\n' $(( (smooth + 500000) / 1000000 )) "$tooltip"
