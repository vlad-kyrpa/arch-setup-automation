#!/usr/bin/env python3
"""Set up an Arch XFCE desktop from a YAML configuration."""

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import yaml


# Returned by a job that could not do its work in the current environment.
# The job is not recorded as done, so it runs again next time.
SKIPPED = 'skipped'

HOME = Path.home()
THEME_DIRS = [Path('/usr/share/themes'), HOME / '.local/share/themes', HOME / '.themes']
ICON_DIRS = [Path('/usr/share/icons'), HOME / '.local/share/icons', HOME / '.icons']

# xfconf properties that name an installed theme, and the subdirectory the
# theme must contain to be usable for that property.
THEME_PROPERTIES = {
    ('xsettings', '/Net/ThemeName'): (THEME_DIRS, ''),
    ('xsettings', '/Net/IconThemeName'): (ICON_DIRS, ''),
    ('xfwm4', '/general/theme'): (THEME_DIRS, 'xfwm4'),
}


KEEP_LOGS = 20

# Open run log file, or None before main() opens it.
_log_file = None


def log(message):
    """Write a timestamped line to the run log (not to the terminal)."""
    if _log_file is not None:
        _log_file.write(f"{datetime.now().strftime('%H:%M:%S')} {message}\n")
        _log_file.flush()


def note(message):
    """Print a message and record it in the run log."""
    print(message, flush=True)
    log(message)


def open_log(log_dir):
    """Start a new log file for this run and delete all but the newest KEEP_LOGS."""
    global _log_file
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / f"{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log"
    _log_file = path.open('a', encoding='utf-8')
    for old in sorted(log_dir.glob('*.log'))[:-KEEP_LOGS]:
        old.unlink(missing_ok=True)
    return path


def run(*command, **kwargs):
    line = ' '.join(map(str, command))
    print('+', line, flush=True)
    log(f'+ {line}')
    try:
        subprocess.run([str(arg) for arg in command], check=True, **kwargs)
    except subprocess.CalledProcessError as error:
        log(f'  exit status {error.returncode}')
        raise


def install_packages(config):
    packages = config['packages']
    run('sudo', 'pacman', '-Syu', '--needed', '--noconfirm', *packages)
    # --needed leaves packages that were already installed as dependencies
    # marked as dependencies. Mark every configured package as explicit so it
    # is never reported as an orphan. Group names (xfce4, xfce4-goodies) are
    # not package names, so only pass names pacman reports as installed.
    installed = set(subprocess.run(['pacman', '-Qq'], text=True, capture_output=True,
                                   check=True).stdout.split())
    explicit = [name for name in packages if name in installed]
    if explicit:
        run('sudo', 'pacman', '-D', '--asexplicit', *explicit)


def configure_services(config):
    services = config['services']
    if services.get('enable'):
        run('sudo', 'systemctl', 'enable', *services['enable'])
    if services.get('start'):
        run('sudo', 'systemctl', 'start', *services['start'])
    if services.get('default_target'):
        run('sudo', 'systemctl', 'set-default', services['default_target'])


def install_aur_packages(config):
    if not config.get('aur_packages'):
        return
    if not shutil.which('yay'):
        with tempfile.TemporaryDirectory(prefix='arch-setup-yay-') as temp:
            checkout = Path(temp) / 'yay-bin'
            run('git', 'clone', 'https://aur.archlinux.org/yay-bin.git', checkout)
            run('makepkg', '-si', '--needed', '--noconfirm', cwd=checkout)
    run('yay', '-S', '--needed', '--noconfirm', *config['aur_packages'])


def install_font(config):
    font = config['font']
    destination = HOME / '.local/share/fonts' / font['directory']
    with tempfile.TemporaryDirectory(prefix='arch-setup-font-') as temp:
        checkout = Path(temp) / 'font'
        run('git', 'clone', '--depth', '1', font['repository'], checkout)
        fonts = list(checkout.rglob('*.ttf'))
        if not fonts:
            raise RuntimeError(f"No TTF fonts found in {font['repository']}")
        destination.mkdir(parents=True, exist_ok=True)
        for path in fonts:
            shutil.copy2(path, destination / path.name)
    run('fc-cache', '-f', destination)


def configure_kitty(config):
    kitty = config['kitty']
    kitty_dir = HOME / '.config/kitty'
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
    # Downloads the theme list, so this step needs network access.
    run('kitten', 'themes', '--reload-in=all', kitty['theme'])


def in_xfce_session():
    desktops = os.environ.get('XDG_CURRENT_DESKTOP', '').upper().split(':')
    return 'XFCE' in desktops and bool(os.environ.get('DBUS_SESSION_BUS_ADDRESS'))


def check_themes(settings):
    """Fail early when a setting names a theme that is not installed.

    xfconf accepts any string, so a wrong name would otherwise fall back to
    the default theme without any error.
    """
    for channel, prop, _kind, value in settings:
        if (channel, prop) not in THEME_PROPERTIES:
            continue
        directories, required = THEME_PROPERTIES[(channel, prop)]
        if any((directory / value / required).is_dir() for directory in directories):
            continue
        available = sorted({path.name for directory in directories if directory.is_dir()
                            for path in directory.iterdir() if (path / required).is_dir()})
        raise RuntimeError(f'{channel} {prop}: theme {value!r} is not installed. '
                           f"Available: {', '.join(available) or 'none'}")


def set_xfconf(settings):
    """Set [channel, property, type, value] entries, creating missing properties."""
    for channel, prop, kind, value in settings:
        command = ['xfconf-query', '-c', channel, '-p', prop]
        exists = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        run(*command, *([] if exists else ['-n', '-t', kind]), '-s', value)


def skip_outside_xfce():
    # Settings written before the first XFCE login can be lost: on its first
    # start XFCE replaces the custom shortcut tree with its defaults. Only
    # apply XFCE settings inside a running XFCE session.
    if in_xfce_session():
        return False
    note('Not inside an XFCE session; skipping. Run the setup again after logging in to XFCE.')
    return True


def configure_xfce(config):
    if skip_outside_xfce():
        return SKIPPED
    check_themes(config['xfce'])
    set_xfconf(config['xfce'])
    return None


REPO_DIR = Path(__file__).resolve().parent


def link_configs(config):
    """Link each repository folder in `links` to its target, backing up what was there."""
    for folder, destination in config['links'].items():
        source = REPO_DIR / folder
        if not source.is_dir():
            raise RuntimeError(f'Config folder not found: {source}')
        target = Path(destination).expanduser()
        if target.is_symlink() and target.resolve() == source:
            note(f'{target} already links to {source}')
            continue
        if target.exists() or target.is_symlink():
            backup = target.with_name(f"{target.name}.bak-{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}")
            target.rename(backup)
            note(f'Moved existing {target} to {backup}')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source, target_is_directory=True)
        note(f'Linked {target} -> {source}')


HELPER_DIRS = [Path('/usr/share/xfce4/helpers'), HOME / '.local/share/xfce4/helpers']


def configure_default_apps(config):
    """Set XFCE preferred applications in helpers.rc, keeping other entries."""
    apps = config['default_apps']
    for category, helper in apps.items():
        if not any((directory / f'{helper}.desktop').is_file() for directory in HELPER_DIRS):
            available = sorted({path.stem for directory in HELPER_DIRS if directory.is_dir()
                                for path in directory.glob('*.desktop')})
            raise RuntimeError(f"{category}: XFCE helper {helper!r} not found. "
                               f"Available: {', '.join(available) or 'none'}")
    path = HOME / '.config/xfce4/helpers.rc'
    lines = path.read_text(encoding='utf-8').splitlines() if path.exists() else []
    kept = [line for line in lines if line.split('=', 1)[0].strip() not in apps]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(kept + [f'{key}={value}' for key, value in apps.items()]) + '\n',
                    encoding='utf-8')
    note(f'Wrote {path}')


# Shortcut section in config -> base property in the xfce4-keyboard-shortcuts channel.
SHORTCUT_BASES = {
    'commands': '/commands/custom',
    'window_manager': '/xfwm4/custom',
}


def configure_shortcuts(config):
    if skip_outside_xfce():
        return SKIPPED
    shortcuts = config['shortcuts']
    unknown = set(shortcuts) - set(SHORTCUT_BASES)
    if unknown:
        raise RuntimeError(f"Unknown shortcuts section(s): {', '.join(sorted(unknown))}; "
                           f"expected {', '.join(SHORTCUT_BASES)}")
    # xfconf stores each shortcut as <base>/<key combo> = <command or action>.
    set_xfconf([('xfce4-keyboard-shortcuts', f'{SHORTCUT_BASES[section]}/{keys}', 'string', action)
                for section, bindings in shortcuts.items()
                for keys, action in (bindings or {}).items()])
    return None


def review_orphans(config):
    result = subprocess.run(['pacman', '-Qdtq'], text=True, capture_output=True)
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        note('No orphaned packages found.')
        return
    if result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, result.args, result.stdout, result.stderr)
    packages = result.stdout.splitlines()
    note(f"Orphaned packages: {', '.join(packages)}")
    if not sys.stdin.isatty():
        note('Skipping orphan removal: an interactive terminal is required.')
        return
    if input('Remove these packages and their unneeded dependencies? [y/N] ').strip().lower() in ('y', 'yes'):
        run('sudo', 'pacman', '-Rns', *packages)
    else:
        note('Orphan removal declined.')


def start_display_manager(config):
    if not config['services'].get('start_display_manager'):
        return None
    if in_xfce_session():
        # Already running inside a desktop session started by the display manager.
        return None
    run('sudo', 'systemctl', 'start', 'lightdm')
    return None


# (id, title, function, config keys). A job with config keys runs again only
# when those keys change (or with --force). A job with None runs every time,
# so it must be safe to repeat.
JOBS = [
    ('packages', 'Install system packages', install_packages, None),
    ('services', 'Configure services', configure_services, ('services',)),
    ('aur_packages', 'Install AUR packages', install_aur_packages, None),
    ('font', 'Install font', install_font, ('font',)),
    ('kitty', 'Configure Kitty', configure_kitty, ('kitty',)),
    ('links', 'Link config folders', link_configs, None),
    ('default_apps', 'Set default applications', configure_default_apps, ('default_apps',)),
    ('xfce', 'Configure XFCE', configure_xfce, ('xfce',)),
    ('shortcuts', 'Configure keyboard shortcuts', configure_shortcuts, ('shortcuts',)),
    ('orphans', 'Review orphaned packages', review_orphans, None),
    ('display_manager', 'Start display manager', start_display_manager, ('services',)),
]


def fingerprint(config, keys):
    data = {key: config[key] for key in keys}
    serialized = json.dumps(data, sort_keys=True, ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(serialized).hexdigest()


def load_state(path):
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise RuntimeError(f'State file {path} is corrupt ({error}); delete it to rerun all jobs') from error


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
    if not isinstance(config, dict):
        raise RuntimeError(f'{args.config} must contain a YAML mapping')

    state_dir = Path(os.environ.get('XDG_STATE_HOME') or HOME / '.local/state')
    state_path = state_dir / 'arch-setup' / 'jobs.json'
    state = load_state(state_path)
    log_path = open_log(state_dir / 'arch-setup' / 'logs')
    log(f"Run started: config={args.config.resolve()} force={args.force}")

    results = []  # (job title, status, seconds)
    try:
        for job_id, name, job, keys in JOBS:
            current = fingerprint(config, keys) if keys is not None else None
            if keys is not None and not args.force and state.get(job_id) == current:
                print(f'\n==> {name} (unchanged; skipped)', flush=True)
                log(f'==> {name}: unchanged, skipped')
                results.append((name, 'unchanged', 0.0))
                continue
            print(f'\n==> {name}', flush=True)
            log(f'==> {name}: started')
            started = time.monotonic()
            # Clear the old success before running, so a failed forced rerun is retried.
            if job_id in state:
                del state[job_id]
                save_state(state_path, state)
            try:
                status = 'skipped' if job(config) == SKIPPED else 'done'
            except BaseException as error:
                elapsed = time.monotonic() - started
                results.append((name, 'failed', elapsed))
                log(f'==> {name}: failed after {elapsed:.1f}s: {error!r}')
                raise
            elapsed = time.monotonic() - started
            results.append((name, status, elapsed))
            log(f'==> {name}: {status} in {elapsed:.1f}s')
            if status == 'done' and current is not None:
                state[job_id] = current
                save_state(state_path, state)
    finally:
        print_summary(results, log_path)


def print_summary(results, log_path):
    lines = ['', '==> Summary']
    lines += [f"  {status:<9} {name}" + (f' ({seconds:.0f}s)' if seconds >= 1 else '')
              for name, status, seconds in results]
    remaining = len(JOBS) - len(results)
    if remaining:
        lines.append(f'  {"not run":<9} {remaining} later step(s)')
    lines.append(f'Log: {log_path}')
    print('\n'.join(lines), flush=True)
    log('Summary:' + ''.join(f'\n  {line.strip()}' for line in lines[2:-1]))


if __name__ == '__main__':
    try:
        main()
    except KeyError as error:
        print(f'Setup failed: missing configuration key {error}', file=sys.stderr)
        log(f'Setup failed: missing configuration key {error}')
        sys.exit(1)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, yaml.YAMLError) as error:
        print(f'Setup failed: {error}', file=sys.stderr)
        log(f'Setup failed: {error}')
        sys.exit(1)
    except KeyboardInterrupt:
        print('\nSetup interrupted.', file=sys.stderr)
        log('Setup interrupted.')
        sys.exit(130)
