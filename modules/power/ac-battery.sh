#!/bin/sh
# Managed by arch-setup (modules/power/ac-battery.sh).
# Applies the CPU limit and screen brightness for the current power source.
# Values: /etc/arch-setup-power.conf (generated from modules/power/config.yaml).
# Without --force it does nothing unless the power source changed, so
# brightness you set by hand stays until the next plug/unplug.
. /etc/arch-setup-power.conf

SYS=${SYS:-/sys}
STATE=${STATE:-/run/arch-setup-power.state}

source=ac                       # no mains adapter reported (desktop PC) = AC
for supply in "$SYS"/class/power_supply/*; do
    [ "$(cat "$supply/type" 2>/dev/null)" = Mains ] || continue
    source=battery
    if [ "$(cat "$supply/online")" = 1 ]; then source=ac; break; fi
done

[ "$1" = --force ] || [ "$(cat "$STATE" 2>/dev/null)" != "$source" ] || exit 0

if [ "$source" = ac ]; then
    boost=$AC_BOOST khz=$AC_MAX_KHZ percent=$AC_BRIGHTNESS
else
    boost=$BATTERY_BOOST khz=$BATTERY_MAX_KHZ percent=$BATTERY_BRIGHTNESS
fi

status=0
put() {
    [ -e "$2" ] || return 0
    echo "$1" > "$2" || { echo "could not write $1 to $2" >&2; status=1; }
}

# Boost first: it changes the range scaling_max_freq accepts. The kernel
# clamps values to what the CPU supports.
put "$boost" "$SYS/devices/system/cpu/cpufreq/boost"
for policy in "$SYS"/devices/system/cpu/cpufreq/policy*; do
    put "$khz" "$policy/scaling_max_freq"
done
for light in "$SYS"/class/backlight/*; do
    [ -r "$light/max_brightness" ] || continue
    put $(( $(cat "$light/max_brightness") * percent / 100 )) "$light/brightness"
done

[ "$status" = 0 ] && echo "$source" > "$STATE"
echo "$source: boost=$boost max=${khz}kHz brightness=$percent%"
exit "$status"
