#!/usr/bin/env bash
# Entry point: make sure Python and PyYAML are available, then hand over to
# main.py. All arguments are passed through (try ./setup.sh --help).
set -euo pipefail

cd "$(dirname "$(readlink -f "$0")")"

die() { echo "setup.sh: $*" >&2; exit 1; }

[[ $EUID -ne 0 ]] || die "run as your regular user (sudo is used where needed), not as root"
[[ -f /etc/arch-release ]] || die "this setup only supports Arch Linux"
command -v sudo >/dev/null || die "sudo is required"

missing=()
command -v python3 >/dev/null || missing+=(python)
if ! command -v python3 >/dev/null || ! python3 -c 'import yaml' 2>/dev/null; then
    missing+=(python-yaml)
fi

if ((${#missing[@]})); then
    echo "setup.sh: installing bootstrap dependencies: ${missing[*]}"
    # -Syu instead of -Sy: installing after a bare database sync is a partial
    # upgrade, which Arch does not support. main.py upgrades the system anyway.
    sudo pacman -Syu --needed --noconfirm "${missing[@]}"
fi

exec python3 main.py "$@"
