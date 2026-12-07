#!/usr/bin/env bash

# Install Python on Arch Linux, then run this repository's setup script using
# its accompanying configuration file.
set -euo pipefail

if [[ ! -f /etc/arch-release ]]; then
  echo "Error: this script is intended for Arch Linux." >&2
  exit 1
fi

if ! command -v python >/dev/null 2>&1 || ! python -c 'import yaml' >/dev/null 2>&1; then
  echo "Installing Python and PyYAML..."
  if [[ ${EUID} -eq 0 ]]; then
    pacman -S --needed --noconfirm python python-yaml
  else
    sudo pacman -S --needed --noconfirm python python-yaml
  fi
fi

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
setup_script="${script_dir}/setup.py"
config_file="${script_dir}/config.yaml"

if [[ ! -f "${setup_script}" ]]; then
  echo "Error: setup.py was not found beside this script." >&2
  exit 1
fi

if [[ ! -f "${config_file}" ]]; then
  echo "Error: config.yaml was not found beside this script." >&2
  exit 1
fi

exec python "${setup_script}" "${config_file}"
