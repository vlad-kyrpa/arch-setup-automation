# arch-setup-automation

Turns a minimal Arch Linux install into a configured desktop, from a set of
self-contained modules. You can safely run it again at any time: each run upgrades the
system, installs or configures only what is missing, and cleans up what is no
longer needed. `--dry-run` shows what a run would change without changing it.

```sh
git clone <this repo> ~/arch-setup-automation
cd ~/arch-setup-automation
./setup.sh --dry-run   # inspect: what would change?
./setup.sh             # apply
```

Run it as your regular user with `sudo` rights, not as root. The script asks
for the sudo password once, at the start.

## Contents

- [Command line](#command-line)
- [How it works](#how-it-works)
- [Repository layout](#repository-layout)
- [Global config](#global-config)
- [Module config](#module-config)
- [Maintaining: common tasks](#maintaining-common-tasks)
- [Extending: writing a module](#extending-writing-a-module)
- [Infrastructure API](#infrastructure-api)
- [Rules that keep it idempotent and dry-run safe](#rules-that-keep-it-idempotent-and-dry-run-safe)
- [Logs and troubleshooting](#logs-and-troubleshooting)

## Command line

`setup.sh` passes all arguments to `main.py`.

| Option                 | Effect                                                                                                   |
| ---------------------- | -------------------------------------------------------------------------------------------------------- |
| `-n`, `--dry-run`      | Inspect the system and print what would change. Nothing is changed and no sudo password is needed.       |
| `--only MODULE[,MODULE]` | Process only these modules or groups (repeatable). Aliases and hotkeys always cover all enabled modules. |
| `--skip MODULE[,MODULE]` | Leave these modules or groups out (repeatable). |
| `--skip-stage STAGE` | Leave out one stage: `update`, `packages`, `aur`, `services`, `modules`, `shell`, `hotkeys`, `cleanup`. |
| `--no-update`          | Don't upgrade installed packages on this run.                                                            |
| `--no-cleanup`         | Don't remove orphans or prune the package cache on this run.                                             |
| `--fail-fast`          | Stop at the first failed step. By default the run continues with the remaining steps.                    |
| `--list` | Show the modules, their steps and the stages, then exit. |
| `-c`, `--config FILE` | Use a different global config file, for example one per machine. |
| `-v`, `--verbose`      | Also print debug output and the full output of each command.                                             |

Exit codes: `0` when every step succeeded or was skipped, `1` when a step
failed, `2` when the config is invalid.

## How it works

```
setup.sh                     bash: checks it is Arch and not root, installs python + python-yaml if
  │                          missing, then runs main.py
  ▼
main.py                      orchestration only: parses arguments, loads the config, builds the plan,
  │                          runs each step, prints the summary
  ├─ load_config()           global config.yaml + modules/*/*/config.yaml, validated (typos are errors)
  ├─ preflight               Arch?, not root?, required tools present, sudo once + keep-alive
  └─ plan (in this order)
       1. update             pacman -Syu (+ AUR helper -Sua); keyring upgraded first if needed
       2. packages           all selected modules' `packages`, in one pacman transaction
       3. aur                bootstrap yay/paru if missing, then all `aur` packages
       4. services           per module: systemd system/user units, unix group membership
       5. modules            per module, in order: module.py, then autostart and xfconf settings
       6. shell              ./scripts → target dir, all modules' aliases, source block in ~/.bashrc
       7. hotkeys            all modules' keyboard shortcuts via the configured backend (xfce)
       8. cleanup            orphans, package cache, report of packages not in the config
```

### Steps and statuses

Each item in the plan is a **step**. `Context.run_step` runs it, catches its
errors and assigns it one status:

| Status         | Meaning                                                                                                                                               |
| -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ok`           | The step checked everything and nothing needed to change.                                                                                             |
| `changed`      | The step changed something. Each change is logged with `->`.                                                                                          |
| `would change` | Dry run: the step would change something. Each change is logged with `would:`.                                                                        |
| `skipped`      | The step can't run here yet, for example because it needs a running XFCE session or a required package isn't in the config. The next run tries again. |
| `failed`       | The step raised an error. Other steps still run unless `--fail-fast` is set.                                                                          |

A step doesn't report its own status. Every helper that changes something
calls `ctx.record_change(...)`. A step that recorded no changes is `ok`, and a step
that recorded any is `changed` (or `would change`). This gives modules dry-run
support and correct summaries without extra code.

### Dry run

`Context` separates two kinds of commands:

- `ctx.query(cmd)` is read-only, for example `pacman -Qq` or
  `systemctl is-enabled`. It always runs, so a dry run reflects the real
  state of the machine.
- `ctx.run(cmd)` changes the system. It records a change, and in dry-run mode
  it only prints the command.

The file helpers work the same way. They compare the current content with the
desired content and log a unified diff (visible with `-v`). They write only when
the two differ, and never in dry-run mode. A dry run reports the actual
difference, not everything the config mentions.

### Idempotency

Each operation checks the current state before it acts:

| Operation                                  | Check                                                                                                                                                                     |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Packages                                   | Compared with `pacman -Qq`. Only missing packages are passed to pacman. Configured packages are marked as explicitly installed, so cleanup never removes them as orphans. |
| Services                                   | `systemctl is-enabled` / `is-active`                                                                                                                                      |
| Files                                      | Content comparison. Symlinks are compared with their target.                                                                                                              |
| Blocks in files you own (e.g. `~/.bashrc`) | A marked block is replaced in place, never appended twice.                                                                                                                |
| xfconf and hotkeys                         | The current value is compared with the desired one.                                                                                                                       |
| Scripts                                    | The target directory belongs to the setup, so scripts deleted from `./scripts` are removed from it too.                                                                   |

### Updates and cleanup

- The **update** stage runs by default (`settings.update`). It syncs the
  databases, lists the pending upgrades, upgrades `archlinux-keyring` first
  when it is outdated, and then runs `pacman -Su`. When the AUR helper is
  installed, AUR packages are upgraded too. In dry-run mode the pending list
  comes from `checkupdates`, which comes with `pacman-contrib`.
- The **cleanup** stage runs by default (`settings.cleanup`):
  - removes orphans with `pacman -Qdtq` and `pacman -Rns`, repeating while new
    orphans appear
  - prunes the package cache with `paccache -rk <cache_keep>`
  - lists explicitly installed packages that no enabled module mentions. It
    only removes them when `cleanup.remove_unlisted: true`. Base system
    packages (`base`, kernels, microcode, bootloader, …) and `cleanup.keep`
    are never touched.

## Repository layout

```
setup.sh                      entry point (bash bootstrap)
main.py                       orchestrator: argument parsing, plan, step loop, summary
config.yaml                   global config: enabled modules, theme and fonts, system-wide settings
modules/<group>/<name>/       one app or topic, self-contained
  config.yaml                 packages, services, hotkeys, aliases, autostart, xfconf, options
  module.py                   optional: code for what config.yaml can't express
  <anything else>             helpers (utils.py), templates/, themes/, icons, scripts
modules/_template/            documented skeleton to copy
themes/                       shared color palettes (theme.palette)
scripts/                      your terminal scripts; each gets installed and aliased
infrastructure/               shared code, nothing app-specific; one file per topic
  __init__.py                 public API: `import infrastructure as infra`
  config.py                   the global config.yaml: defaults, enabled modules
  module_config.py            a module's config.yaml: schema and validation
  config_helpers.py           reading, merging and checking YAML, ${theme.*}
  modules.py                  Module base class, loading module.py, module steps
  context.py                  Context: run/query, dry-run, change tracking, steps, sudo keep-alive
  packages.py                 pacman/AUR install, system upgrade, cleanup
  services.py                 systemd units, udev rules, user groups
  files.py                    write, copy, link, remove files; marked blocks
  ini_files.py                change single values in key=value files
  templates.py                render templates, the shared color palette
  desktop_entries.py          .desktop files: launchers, autostart
  xfconf.py, gsettings.py     desktop settings
  desktop_session.py          is a desktop running?
  hotkeys.py                  hotkeys stage and its backends
  git.py                      clone, inspect and fast-forward repositories
  environment.py              login environment variables
  live_status_line.py         progress of slow commands on the console
  shell.py                    aliases file, script seeding, PATH entries
  preflight.py, paths.py, errors.py, logger.py
```

`./setup.sh --list` shows every module, its description and its steps.

Each run's logs go to `~/.local/state/arch-setup/logs/`, and the generated
aliases go to `~/.config/arch-setup/aliases.sh`.

## Global config

`config.yaml` only holds what is shared between modules or applies to the
whole system.

```yaml
settings:
  update: true # upgrade the system on every run
  cleanup: true # run the cleanup stage
  aur_helper: yay # yay | paru
  fail_fast: false
  hotkeys_backend: xfce

modules: # enabled modules, in run order; the groups are the folders in ./modules
  desktop: [xorg, xfce, theme, rofi]
  apps: [alacritty, nemo]

theme: # free-form; modules read it as ${theme.<key>}
  palette: colloid-dark # themes/<name>.yaml
  font: { family: Noto Sans Mono, size: 10 }

shell:
  rc_files: [~/.bashrc] # add ~/.zshrc etc. if needed
  scripts:
    target_dir: ~/.local/share/arch-setup/scripts
    aliases: { "file.sh": name | false } # default alias: file name without extension

cleanup:
  orphans: true
  cache_keep: 2 # null disables cache pruning
  remove_unlisted: false
  keep: []

overrides: # optional: values merged over a module's config.yaml
  power: { options: { battery: { brightness: 30 } } }
```

## Module config

`modules/<group>/<name>/config.yaml`. Every key is optional.

```yaml
description: ... # shown by --list
packages: [...] # official repos; pacman package groups are allowed
aur: [...] # AUR packages
services:
  enable: [unit, { name: unit, now: true }] # now: also start it
  disable: [...]
  user_enable: [...] # systemctl --user
  user_disable: [...]
user_groups: [docker] # usermod -aG
aliases: { lg: lazygit } # terminal aliases
hotkeys:
  commands: { "<Super>Return": alacritty } # key → command
  window_manager: { "<Super>q": close_window_key } # key → xfwm4 action, null unbinds
default_apps:
  browser: foo.desktop # also file_manager, video, audio, image, pdf, archive, text
  terminal: foo # the terminal's command
  text: { id: foo-terminal, name: Foo, exec: foo %F } # terminal program, opened in the default terminal
autostart:
  some-app: { name: Some App, exec: some-app --hidden } # start at login
  other-app: false # disable the system's autostart entry; true re-enables it
xfconf:
  - { channel: xfwm4, property: /general/title_font, value: "${theme.font.family} 10" } # type: optional
options: { any: data } # handed to module.py as self.options
```

- `${theme.<key>}` inserts a value from the global config. A value that is
  only a reference keeps its type, so `font: "${theme.terminal_font}"` passes
  the whole mapping.
- Modules never refer to each other, and there are no dependency declarations.
  A module lists every package it needs, even if another one lists it too
  (duplicates are harmless). What combines several modules, such as hotkeys,
  aliases and default apps, is declared by each app's module and collected.
- Unknown keys are an error, so a typo such as `pacakges:` stops the run
  instead of being ignored. So is the same alias, hotkey, default app or autostart
  entry in two enabled modules.

## Maintaining: common tasks

**Add a package.** Add it to `packages:` (repo) or `aur:` of the module it
belongs to and rerun. A name that isn't in the repositories fails the
`packages` step with `not found in the repositories` after everything else is
installed. Usually it is an AUR package that belongs under `aur:`.

**Disable a module.** Comment it out under `modules:` in the global config. Its
aliases are gone on the next run, and its packages are listed as "not in any
enabled module". To remove those, set `cleanup.remove_unlisted: true` or run
`sudo pacman -Rns <pkg>`. Files, services, hotkeys and autostart entries it
already set up stay until you undo them. For an autostart entry, set it to
`false` before you disable the module, or delete it from `~/.config/autostart`.

**Group modules.** A group is just a folder in `modules/`. To move a module,
move its folder and its line under `modules:`; to add a group, create the
folder and the key. Module names are unique across groups, so `--only` and
`overrides:` use the plain name.

**Add a module.** See [Extending](#extending-writing-a-module).

**Change the font or theme.** Edit `theme:` in the global config. A
Colloid or Bibata variant is downloaded and built from its name (a new Bibata
cursor also needs its checksum in `modules/desktop/theme/config.yaml`). For any other
theme, add its package there. For different app
colors, edit the palette in `themes/` or add one and set `theme.palette`.

**Add a terminal alias or hotkey.** Put it in the module of the app it starts.
General aliases go into `modules/system/shell/config.yaml`. Open a new shell, or run
`. ~/.config/arch-setup/aliases.sh`, to use a new alias. Hotkey syntax follows
XFCE: `<Super>`, `<Primary>` (Ctrl), `<Alt>`, `<Shift>`, for example
`<Primary><Alt>t`. Hotkeys need a running XFCE session, so on a fresh install
from a TTY that step is `skipped`. Rerun from a terminal inside XFCE.

**Change a default app.** Set `default_apps:` in the module of the app that
should open the files, and remove the category from the module that had it.
The `default-apps` module applies them.

**Add a script with an alias.** Drop the file into `./scripts`, for example
`scripts/git-clean.sh`, and rerun. It is copied to `shell.scripts.target_dir`,
made executable, and gets the alias `git-clean`. To use a different alias name,
or none, use `shell.scripts.aliases` in the global config:

```yaml
shell:
  scripts:
    aliases:
      git-clean.sh: gclean # alias gclean instead of git-clean
      helper.sh: false # installed, no alias
```

Files starting with `.` or `_`, and `*.md` or `*.txt` files, are not
installed. A script deleted from `./scripts` is removed from the target
directory on the next run.

**Use different configs per machine.** Copy the global `config.yaml` (for
example to `laptop.yaml`), pick its `modules:`, put machine-specific module
values under `overrides:`, and run `./setup.sh -c laptop.yaml`.

## Extending: writing a module

1. **Copy the template**: `cp -r modules/_template modules/apps/foo`, and add
   `foo` to that group under `modules:` in the global config.
2. **Fill in `config.yaml`.** Packages, services, hotkeys, aliases, autostart
   and xfconf settings need no code. If that covers it, delete `module.py`.
3. **Write `module.py`** for the rest, such as a config file, a `git clone` or
   an installer:

   ```python
   import infrastructure as infra

   from .utils import something   # siblings in the folder are importable

   class Module(infra.Module):
       requires = ("foo",)         # skipped unless this module lists foo

       def apply(self):
           infra.copy_file_if_changed(self.ctx, self.dir / "files/foo.ini",
                                      "~/.config/foo/foo.ini", backup=True)
           self.write_file_from_palette_template("templates/colors.conf",
                                                 "~/.config/foo/colors.conf")
   ```

4. **Check it**: run `./setup.sh --dry-run --only foo -v`, then
   `./setup.sh --only foo`, then the same command again. The second real run
   must report `ok`.

### The module contract

| Member                     | Purpose |
| -------------------------- | ------- |
| `steps` (class attr)       | Methods to run, in order; default `("apply",)`. Each is its own line in the summary, and one failing doesn't stop the others. |
| `requires` (class attr)    | Packages every step needs. They must be in the module's own config.yaml and, outside dry-run, be installed. Otherwise the steps are `skipped`. |
| `self.skip_step_unless_packages_installed(*packages)`  | The same check for a single step. |
| `self.write_file_from_palette_template(template, target)` | Writes `target` from a template in the module folder, filled with the global palette: `$base00` … `$base0F`, `$base00_hex`, `$name`, `$slug`; `$$` is a literal dollar. |
| `self.options`             | The `options:` mapping from the module's config.yaml (`{}` if none). |
| `self.theme`               | The global `theme:` section. |
| `self.dir`                 | The module's folder, for bundled files. |
| `self.ctx`                 | The `Context`: `dry_run`, `update` (False with `--no-update`; honour it when upgrading software pacman doesn't manage), `run()`, `query()`, `record_change()`. |
| `self.log`                 | A logger named after the module. Messages go to the console and the run log. |

Don't name a step after one of these members.

Raise `infra.SkipStep("reason")` when a step can't run yet, for example when
it needs a desktop session. Raise `infra.SetupError("message")` for a failure
that should be shown without a traceback. Any other exception is caught too:
the step is marked `failed`, and the traceback goes to the log file.

### Adding infrastructure

Put code in `infrastructure/` when more than one module would use it:

- **A new function**. Name it after exactly what it does, for example
  `set_push_url_if_different`: add it to the right file
  in `infrastructure/` and export it from `infrastructure/__init__.py`. Follow
  the pattern in `files.py`: check the current state, `ctx.record_change(...)`, return
  early in dry-run, then act.
- **A new hotkey backend**, for example for another window manager: write
  `def _mywm_hotkeys(ctx, spec)` in `hotkeys.py`, register it in
  `HOTKEY_BACKENDS`, and set `settings.hotkeys_backend: mywm`.
- **A new module config key**: add it to `MODULE_KEYS` and `ModuleConfig` in
  `module_config.py`, parse it in `load_module_config`, and use it in `list_module_steps()`
  (`modules.py`) or `build_plan()` (`main.py`).
- **A new stage**: write the function in `infrastructure/`, add the stage name
  to `STAGES` in `main.py`, and add it to `build_plan()` in the right position.

## Infrastructure API

Everything below is importable from `infrastructure`. Every helper takes the
`Context` as its first argument, and every helper that changes something
respects dry-run and records its changes.

| Area | Functions |
| ---- | --------- |
| Commands | `ctx.run(cmd, sudo=, describe=, cwd=, env=, interactive=)`, `ctx.query(cmd, sudo=)`, `ctx.record_change(msg)` |
| Notices | `ctx.notice(msg)`: queue an action for the user (log out, reboot, …). Printed once under "Next steps" after the summary, followed by every skipped or failed step |
| Files | `write_file_if_changed`, `copy_file_if_changed`, `remove_file_if_exists`, `create_symlink`, `set_file_mode_if_different`, `move_to_timestamped_backup`, `read_text_or_empty` |
| Parts of files | `write_marked_block`, `append_line_if_missing`; on text: `set_ini_values`, `replace_documented_ini_values` |
| Templates | `render_template(path, values)`, `load_global_palette(ctx)` |
| Packages | `install_missing_packages`, `is_package_installed`, `read_installed_packages`, `install_aur_helper_if_missing` |
| Services | `enable_service`, `disable_service`, `install_systemd_unit_file`, `install_udev_rule_file`, `reload_systemd_unit_files`, `reload_udev_rules`, `add_user_to_group` |
| Xfconf | `set_xfconf_property`, `read_xfconf_property`, `remove_xfconf_property`, `read_xfconf_int_list`, `write_xfconf_int_list`, `read_xfconf_subtree`, `is_xfconf_available`, `skip_step_unless_xfconf_available` |
| Gsettings | `set_gsettings_value`, `read_gsettings_value`, `is_gsettings_available` |
| Desktop | `format_desktop_entry`, `find_command_of_desktop_entry`, `is_desktop_session_running` |
| Git | `clone_repository`, `download_single_commit`, `is_same_repository_url`, `GitRepository(ctx, path)` |
| Shell | `add_directory_to_path(ctx, directory, block_id)`: in every `shell.rc_files` entry and for the rest of the run; `set_login_environment_variable(ctx, key, value)` |
| Errors | `SetupError`, `ConfigError`, `CommandError`, `SkipStep(reason)` |
| Paths | `REPO_DIR`, `MODULES_DIR`, `SCRIPTS_DIR`, `THEMES_DIR`, `HOME`, `expand_path(p)` |

Paths given to helpers may use `~` and `$VARS`. Pass `sudo=True` for paths
outside your home.

## Rules that keep it idempotent and dry-run safe

1. **Never call `subprocess`, `os.system` or write files directly in a
   module.** Use `ctx.run` for changes and `ctx.query` for inspection, or a
   helper. Otherwise dry-run would really change the system, and the summary
   would say `ok` when something changed.
2. **Check before you act.** If the helper doesn't check for you, query the
   current state first. For example, `ctx.query(["npm", "ls", "-g", pkg])`
   before `ctx.run(["npm", "i", "-g", pkg])`.
3. **Own whole files, or a marked block.** Don't append lines to user files
   without a check. Use `write_marked_block` or `append_line_if_missing`.
4. **Keep modules independent of each other.** They run after all packages and
   services are in place. Share values through the global `theme:`, not by
   reading another module's files.
5. **Run it twice.** The second run must report every step as `ok` or
   `skipped`.

## Logs and troubleshooting

The console shows each step with its position (`[ 5/31]`), its changes and its
result. While a command takes longer than a second, a line that updates in place
shows the elapsed time and the command's latest output. It only appears on a
terminal and without `-v`.

Each run writes a detailed log to
`~/.local/state/arch-setup/logs/<timestamp>.log`. `latest.log` links to the
newest one, and the 30 most recent logs are kept. The log contains every
command, its full output and exit status, the file diffs, and errors with
tracebacks. With `-v` the same details are printed on the console.

| Symptom                                                   | Cause / fix                                                                                                           |
| --------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `not found in the repositories: X`                        | X is misspelled or is an AUR package. Move it to `aur:`.                                                              |
| `modules.G: 'X' not found` | The global config lists a module without a `modules/G/X/config.yaml`. |
| `hotkeys` or an xfconf step is `skipped` | It needs a running XFCE session. Rerun from a terminal inside XFCE. |
| A step is `skipped: required package(s) not in the module's config.yaml` | Add the package to that module's `packages:` or `aur:`. |
| Mouse pointer invisible (moves and clicks, not drawn) | Hardware cursor not drawn by modesetting. `software_cursor: true` in `modules/desktop/xorg` fixes it; log out/in after the run. |
| X won't start after enabling `software_cursor` | From a TTY: `sudo rm /etc/X11/xorg.conf.d/20-swcursor.conf`, then set it to `false` (e.g. proprietary nvidia). |
| `docker` group has no effect                              | Log out and back in. Group membership applies to new sessions.                                                        |
| A step failed with `command failed (exit N)`              | The last output lines are shown. The full output is in `latest.log`.                                                  |
