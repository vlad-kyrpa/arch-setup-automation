#!/usr/bin/env python3
"""Set up an Arch XFCE desktop from a YAML configuration."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import yaml


def run(*command, **kwargs):
    print('+', ' '.join(map(str, command)), flush=True)
    subprocess.run([str(arg) for arg in command], check=True, **kwargs)


def install_packages(config):
    run('sudo', 'pacman', '-S', '--needed', '--noconfirm', *config['packages'])
    # Preserve configured packages even if they were originally dependencies.
    # Groups are expanded by pacman during installation and cannot be passed
    # to pacman -D as package names, so protect the filesystem utilities here.
    protected = [name for name in ('ntfs-3g', 'exfatprogs', 'dosfstools')
                 if name in config['packages']]
    if protected:
        run('sudo', 'pacman', '-D', '--asexplicit', *protected)


def configure_services(config):
    services = config['services']
    if services['enable']:
        run('sudo', 'systemctl', 'enable', *services['enable'])
    if services['start']:
        run('sudo', 'systemctl', 'start', *services['start'])
    if services.get('default_target'):
        run('sudo', 'systemctl', 'set-default', services['default_target'])


def install_aur_packages(config):
    if config.get('aur_packages'):
        if not shutil.which('yay'):
            with tempfile.TemporaryDirectory(prefix='arch-setup-yay-') as temp:
                checkout = Path(temp) / 'yay-bin'
                run('git', 'clone', 'https://aur.archlinux.org/yay-bin.git', checkout)
                run('makepkg', '-si', '--needed', '--noconfirm', cwd=checkout)
        run('yay', '-S', '--needed', '--noconfirm', *config['aur_packages'])


def install_font(config):
    font = config['font']
    with tempfile.TemporaryDirectory(prefix='arch-setup-font-') as temp:
        checkout = Path(temp) / 'font'
        run('git', 'clone', '--depth', '1', font['repository'], checkout)
        destination = Path.home() / '.local/share/fonts' / font['directory']
        destination.mkdir(parents=True, exist_ok=True)
        fonts = list(checkout.rglob('*.ttf'))
        if not fonts:
            raise RuntimeError('No TTF fonts found in the font repository')
        for path in fonts:
            shutil.copy2(path, destination / path.name)
    run('fc-cache', '-f', str(destination))


def configure_kitty(config):
    kitty = config['kitty']
    kitty_dir = Path.home() / '.config/kitty'
    kitty_dir.mkdir(parents=True, exist_ok=True)
    # Keep existing user configuration and manage only our own include file.
    main_config = kitty_dir / 'kitty.conf'
    include = 'include arch-setup.conf'
    existing = main_config.read_text(encoding='utf-8') if main_config.exists() else ''
    if include not in existing.splitlines():
        with main_config.open('a', encoding='utf-8') as output:
            output.write(('\n' if existing and not existing.endswith('\n') else '') + include + '\n')
    (kitty_dir / 'arch-setup.conf').write_text(
        ''.join(f'{key} {value}\n' for key, value in kitty['settings'].items()), encoding='utf-8')
    run('kitten', 'themes', '--reload-in=all', kitty['theme'])


def configure_xfce(config):
    if not os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
        raise RuntimeError('XFCE settings require a desktop session D-Bus; run this script inside XFCE')
    for channel, prop, kind, value in config['xfce']:
        command = ['xfconf-query', '-c', channel, '-p', prop]
        exists = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        run(*command, *([] if exists else ['-n', '-t', kind]), '-s', value)


def start_display_manager(config):
    if config['services'].get('start_display_manager'):
        run('sudo', 'systemctl', 'start', 'lightdm')


def review_orphans(config):
    result = subprocess.run(['pacman', '-Qdtq'], text=True, capture_output=True)
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        print('No orphaned packages found.')
        return
    if result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, result.args, result.stdout, result.stderr)
    packages = result.stdout.splitlines()
    print('Orphaned packages:', ', '.join(packages), flush=True)
    if not sys.stdin.isatty():
        print('Skipping orphan removal: an interactive terminal is required.')
        return
    if input('Remove these packages and their unneeded dependencies? [y/N] ').strip().lower() in ('y', 'yes'):
        run('sudo', 'pacman', '-Rns', *packages)


JOBS = [
    ('packages', 'Install system packages', install_packages, None),
    ('services', 'Configure services', configure_services, ('services',)),
    ('aur_packages', 'Install AUR packages', install_aur_packages, None),
    ('font', 'Install font', install_font, ('font',)),
    ('kitty', 'Configure Kitty', configure_kitty, ('kitty',)),
    ('xfce', 'Configure XFCE', configure_xfce, ('xfce',)),
    ('orphans', 'Review orphaned packages', review_orphans, None),
    ('display_manager', 'Start display manager', start_display_manager, ('services',)),
]


def fingerprint(config, keys):
    data = {key: config[key] for key in keys}
    serialized = json.dumps(data, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(serialized).hexdigest()


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent,
                                     prefix='.setup-state-', delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(state, output, indent=2)
            output.write('\n')
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('config', type=Path)
    parser.add_argument('--force', action='store_true', help='rerun all jobs')
    args = parser.parse_args()
    if not Path('/etc/arch-release').exists():
        parser.error('Arch Linux is required')
    if os.geteuid() == 0:
        parser.error('run as your desktop user, with sudo access')
    with args.config.open(encoding='utf-8') as source:
        config = yaml.safe_load(source)

    state_dir = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state')
    state_path = state_dir / 'arch-setup' / 'jobs.json'
    state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}

    for job_id, name, job, keys in JOBS:
        current = fingerprint(config, keys) if keys is not None else None
        if keys is not None and not args.force and state.get(job_id) == current:
            print(f'\n==> {name} (unchanged; skipped)', flush=True)
            continue
        print(f'\n==> {name}', flush=True)
        # Clear the old success before running, so a failed forced rerun is retried.
        if job_id in state:
            del state[job_id]
            save_state(state_path, state)
        job(config)
        if current is not None:
            state[job_id] = current
            save_state(state_path, state)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError, yaml.YAMLError) as error:
        print(f'Setup failed: {error}', file=sys.stderr)
        sys.exit(1)
