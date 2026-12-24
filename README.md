# arch-setup-automation

Turns a minimal Arch Linux install into a configured desktop, from a single
YAML file. You can safely run it again at any time: each run upgrades the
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
- [config.yaml reference](#configyaml-reference)
- [Maintaining: common tasks](#maintaining-common-tasks)
- [Extending: writing a handler](#extending-writing-a-handler)
- [Infrastructure API](#infrastructure-api)
- [Rules that keep it idempotent and dry-run safe](#rules-that-keep-it-idempotent-and-dry-run-safe)
- [Logs and troubleshooting](#logs-and-troubleshooting)

## Command line

`setup.sh` passes all arguments to `main.py`.

| Option                 | Effect                                                                                                   |
| ---------------------- | -------------------------------------------------------------------------------------------------------- |
| `-n`, `--dry-run`      | Inspect the system and print what would change. Nothing is changed and no sudo password is needed.       |
| `--only GROUP[,GROUP]` | Process only these groups (repeatable).                                                                  |
| `--skip GROUP[,GROUP]` | Leave these groups out (repeatable).                                                                     |
| `--skip-stage STAGE`   | Leave out one stage: `update`, `packages`, `aur`, `services`, `handlers`, `shell`, `hotkeys`, `cleanup`. |
| `--no-update`          | Don't upgrade installed packages on this run.                                                            |
| `--no-cleanup`         | Don't remove orphans or prune the package cache on this run.                                             |
| `--fail-fast`          | Stop at the first failed step. By default the run continues with the remaining steps.                    |
| `--list`               | Show the groups, their handlers (implemented or missing) and the stages, then exit.                      |
| `-c`, `--config FILE`  | Use a different config file, for example one per machine.                                                |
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
  ├─ load_config()           config.yaml merged over defaults and validated (typos are errors)
  ├─ preflight               Arch?, not root?, required tools present, sudo once + keep-alive,
  │                          warns about handlers that are referenced but not written yet
  └─ plan (in this order)
       1. update             pacman -Syu (+ AUR helper -Sua); keyring upgraded first if needed
       2. packages           all selected groups' `packages`, in one pacman transaction
       3. aur                bootstrap yay/paru if missing, then all `aur` packages
       4. services           per group: systemd system/user units, unix group membership
       5. handlers           per group, in order: modules/<module>/<name>.py
       6. shell              ./scripts → target dir, aliases file, source block in ~/.bashrc
       7. hotkeys            keyboard shortcuts via the configured backend (xfce)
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
| `missing`      | config.yaml references a handler whose file doesn't exist yet.                                                                                        |
| `failed`       | The step raised an error. Other steps still run unless `--fail-fast` is set.                                                                          |

A step doesn't report its own status. Every helper that changes something
calls `ctx.change(...)`. A step that recorded no changes is `ok`, and a step
that recorded any is `changed` (or `would change`). This gives handlers dry-run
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
  - lists explicitly installed packages that no enabled group mentions. It
    only removes them when `cleanup.remove_unlisted: true`. Base system
    packages (`base`, kernels, microcode, bootloader, …) and `cleanup.keep`
    are never touched.

## Repository layout

```
setup.sh                      entry point (bash bootstrap)
main.py                       orchestrator: argument parsing, plan, step loop, summary
config.yaml                   everything that gets installed and configured
infrastructure/               shared infrastructure, no package-specific code
  __init__.py                 public API: `import infrastructure as infra`
  paths.py                    repo/state/log locations, expand_path()
  errors.py                   SetupError, ConfigError, CommandError, Skip
  logger.py                   console + file logging, summary table
  config.py                   config schema, defaults, validation (Config, Group, HandlerSpec)
  context.py                  Context: run/query, dry-run, change tracking, steps, sudo keep-alive
  packages.py                 pacman/AUR install, system update, cleanup
  services.py                 systemd units, user groups
  files.py                    write_file, copy_file, symlink, ensure_block, ensure_line, ...
  desktop.py                  xfconf get/set, hotkey backends
  shell.py                    aliases file, script seeding, rc-file integration
  handlers.py                 Handler base class, handler loading and execution
  preflight.py                checks before anything changes
themes/                       shared color palette (colloid-dark.yaml) + app templates
modules/                      package/stage-specific code (handlers)
  _template/example.py        documented handler skeleton to copy
  desktop/xorg-swcursor.py    Xorg software cursor drop-in (fixes an invisible mouse pointer)
  desktop/keyboard-layout.py  X11 keyboard layouts + switch key (/etc/X11/xorg.conf.d/00-keyboard.conf)
  desktop/autostart.py        session autostart: adds programs (easyeffects, redshift blue light filter), disables/enables entries (one polkit agent: xfce-polkit)
  desktop/default-apps.py     default browser/file manager/terminal + per-file-type apps (mimeapps.list, XFCE helpers)
  utilities/rofi.py           generated ~/.config/rofi/config.rasi; themes from utilities/rofi/themes/ (theme option)
  utilities/alacritty.py      generated ~/.config/alacritty/alacritty.toml; themes from utilities/alacritty/themes/
  appearance/palette.py       renders themes/templates/* from one Base16 palette (themes/*.yaml)
  appearance/theme-files.py   installs single Colloid/Bibata variants into ~ (the AUR packages build all 300+)
  appearance/theme.py         GTK/xfwm4/icon/cursor theme + dark preference (xfconf, gsettings, gtk-4.0 links)
  appearance/xfce-panel.py    top panel + per-plugin props (e.g. Arch-icon-only Applications button)
  power/ac-battery.py         CPU limit + brightness that follow the charger (udev rule, boot service)
  power/tdp-widget.py         script behind the panel's processor power reading (watts, genmon plugin)
  login/ly.py                 sets keys in /etc/ly/config.ini (options.settings), keeps the rest
  appearance/xfconf.py        preset: applies a list of xfconf properties (fonts, ...)
  development/lazyvim.py      your nvim config repo → ~/.config/nvim (git kept, fast-forward pulls), or the LazyVim starter
  development/npm-globals.py  user-owned npm prefix on PATH, installs/upgrades global packages
  ai-tools/claude-code.py     Claude Code native installer, ~/.local/bin on PATH
  <module>/<name>.py          a handler, referenced from config.yaml as "<module>/<name>"
  <module>/<anything>         config files the handler installs (e.g. nvim/, config.ini, *.rasi)
scripts/                      your terminal scripts; each gets installed and aliased
```

Each run's logs go to `~/.local/state/arch-setup/logs/`, and the generated
aliases go to `~/.config/arch-setup/aliases.sh`.

## config.yaml reference

```yaml
settings:
  update: true # upgrade the system on every run
  cleanup: true # run the cleanup stage
  aur_helper: yay # yay | paru
  fail_fast: true

groups: # processed in the order written
  <group-name>:
    description: ... # shown by --list
    enabled: true # false = ignored entirely (and its packages count as "unlisted")
    packages: [...] # official repos; pacman package groups are allowed
    aur: [...] # AUR packages
    services:
      enable: [unit, { name: unit, now: true }] # now: also start it
      disable: [...]
      user_enable: [...] # systemctl --user
      user_disable: [...]
    user_groups: [docker] # usermod -aG
    handlers:
      - module/name # → modules/module/name.py
      - module # → modules/module/module.py
      - ref: module/name
        options: { any: data } # handed to the handler as self.options
        requires: [pkg] # override the handler's own `requires`
      - ref: presets/foo.py # any .py file in the repo ("preset")

shell:
  rc_files: [~/.bashrc] # add ~/.zshrc etc. if needed
  aliases: { name: command }
  scripts:
    target_dir: ~/.local/share/arch-setup/scripts
    aliases: { "file.sh": name | false } # default alias: file name without extension

hotkeys:
  backend: xfce
  commands: { "<Super>Return": alacritty } # key → command
  window_manager: { "<Super>q": close_window_key } # key → xfwm4 action

cleanup:
  orphans: true
  cache_keep: 2 # null disables cache pruning
  remove_unlisted: false
  keep: []
```

Unknown keys are an error, so a typo such as `pacakges:` stops the run
instead of being ignored.

## Maintaining: common tasks

**Add a package.** Add it to the `packages:` (repo) or `aur:` list of a group
and rerun. A name that isn't in the repositories fails the `packages` step with
`not found in the repositories` after everything else is installed. Usually it
is an AUR package that belongs under `aur:`.

**Remove a package.** Delete it from the config. The next run lists it under
"not in the config". To remove it, set `cleanup.remove_unlisted: true` or run
`sudo pacman -Rns <pkg>`. Its dependencies are then removed as orphans.

**Add a new group.** Add a key under `groups:`. Groups are processed in the
order they're written.

**Enable or disable a service.** Use the group's `services:`. Use
`user_enable` for user units such as PipeWire.

**Add a terminal alias.** Add it under `shell.aliases`. Open a new shell, or
run `. ~/.config/arch-setup/aliases.sh`, to use it.

**Add a script with an alias.** Drop the file into `./scripts`, for example
`scripts/git-clean.sh`, and rerun. It is copied to `shell.scripts.target_dir`,
made executable, and gets the alias `git-clean`. To use a different alias name,
or none, use `shell.scripts.aliases`:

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

**Add or change a hotkey.** Use `hotkeys.commands` (key → command) or
`hotkeys.window_manager` (key → xfwm4 action). Key syntax follows XFCE:
`<Super>`, `<Primary>` (Ctrl), `<Alt>`, `<Shift>`, for example
`<Primary><Alt>t`. This step needs a running XFCE session, so on a fresh
install from a TTY it is `skipped`. Rerun from a terminal inside XFCE.

**Use different configs per machine.** Copy `config.yaml` (for example to
`laptop.yaml`) and run `./setup.sh -c laptop.yaml`. Alternatively, set
`enabled: false` on the groups a machine doesn't need.

## Extending: writing a handler

Use a handler when a package needs more than installing and enabling a
service, for example a config file, a `git clone`, an installer script or
xfconf settings.

1. **Create the file** `modules/<module>/<name>.py`. Copy
   `modules/_template/example.py` to start.

   ```python
   import infrastructure as infra

   class Handler(infra.Handler):
       description = "ly login manager configuration"
       requires = ("ly",)          # skipped unless ly is in an enabled group

       def apply(self):
           infra.copy_file(self.ctx, self.dir / "config.ini", "/etc/ly/config.ini",
                           sudo=True, backup=True)
   ```

2. **Put the files it needs next to it**, for example
   `modules/login/config.ini` or `modules/development/nvim/`. Reference them
   through `self.dir`.

3. **Reference it from config.yaml**, in the group that installs the package:

   ```yaml
   login:
     packages: [ly]
     handlers:
       - login/ly
   ```

4. **Check it**: run `./setup.sh --list`. The handler should show as
   `implemented`. Then run `./setup.sh --dry-run --only login -v`, then
   `./setup.sh --only login`, then the same command again. The second real
   run must report `ok`.

### The handler contract

| Member                     | Purpose                                                                                                                                                                                                                                                                         |
| -------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `requires` (class attr)    | Packages that must be listed in an enabled group. Outside dry-run, they must also be installed. Otherwise the handler is `skipped`. This keeps configuration code from running for software you removed from the config. Override it per entry with `requires:` in config.yaml. |
| `description` (class attr) | One line describing the handler.                                                                                                                                                                                                                                                |
| `check()`                  | Optional fast path. Return `True` if everything is already in place, and `apply()` is skipped. The default `None` is fine when `apply()` only uses idempotent helpers.                                                                                                          |
| `apply()`                  | Does the work. It must be safe to run again and again.                                                                                                                                                                                                                          |
| `self.ctx`                 | The `Context`: `dry_run`, `update` (False with `--no-update`; honour it when upgrading software pacman doesn't manage), `config`, `run()`, `query()`, `change()`.                                                                                                                |
| `self.options`             | The `options:` mapping from config.yaml (`{}` if none).                                                                                                                                                                                                                         |
| `self.dir`                 | The handler's directory, for bundled config files.                                                                                                                                                                                                                              |
| `self.log`                 | A logger named after the handler. Messages go to the console and the run log.                                                                                                                                                                                                   |

Raise `infra.Skip("reason")` when the handler can't run yet, for example when
it needs a desktop session. Raise `infra.SetupError("message")` for a failure
that should be shown without a traceback. Any other exception is caught too:
the step is marked `failed`, and the traceback goes to the log file.

### Presets: one handler, many uses

A handler that is driven by `options` can be reused. The
`appearance/xfconf` entry in config.yaml shows the idea: one generic handler
applies a list of xfconf properties, and the config supplies the list. A
handler can also live outside `modules/`: `ref: presets/my-thing.py` points at
any `.py` file in the repo that defines `class Handler(infra.Handler)`.

### Adding infrastructure

Put code in `infrastructure/` when more than one handler would use it, or when
it backs a new top-level config section:

- **A new helper**, for example `ensure_git_clone`: add it to the right module
  in `infrastructure/` and export it from `infrastructure/__init__.py`. Follow
  the pattern in `files.py`: check the current state, `ctx.change(...)`, return
  early in dry-run, then act.
- **A new hotkey backend**, for example for another window manager: write
  `def _mywm_hotkeys(ctx, spec)` in `desktop.py`, register it in
  `HOTKEY_BACKENDS`, and set `hotkeys.backend: mywm`.
- **A new stage**: add the config section to `DEFAULTS` in `config.py`, write
  the function in `infrastructure/`, add the stage name to `STAGES` in
  `main.py`, and add it to `build_plan()` in the right position.
- **A new group key**: add it to `GROUP_KEYS` and `Group` in `config.py`,
  parse it in `_parse_group`, and use it in `build_plan()`.

## Infrastructure API

Everything below is importable from `infrastructure`. Every helper takes the
`Context` as its first argument, and every helper that changes something
respects dry-run and records its changes.

| Area     | Functions                                                                                                                                                                                                                               |
| -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Commands | `ctx.run(cmd, sudo=, describe=, cwd=, env=, interactive=)`, `ctx.query(cmd, sudo=)`, `ctx.change(msg)`                                                                                                                                  |
| Notices  | `ctx.notice(msg)`: queue an action for the user (log out, reboot, …). Printed once under "Next steps" after the summary, followed by every skipped, missing or failed step                                                                 |
| Packages | `install_packages(ctx, names, aur=False)`, `is_installed(ctx, name)`, `installed_packages(ctx)`, `ensure_aur_helper(ctx)`                                                                                                               |
| Services | `enable_service(ctx, unit, user=False, now=False)`, `disable_service(...)`, `ensure_user_in_group(ctx, group)`                                                                                                                          |
| Files    | `write_file(ctx, path, content, mode=, sudo=, backup=)`, `copy_file(ctx, src, dest, ...)`, `symlink(ctx, target, link)`, `ensure_block(ctx, path, id, content)`, `ensure_line(ctx, path, line)`, `ensure_mode(...)`, `remove_file(...)` |
| Desktop  | `xfconf_get(ctx, channel, prop)`, `xfconf_set(ctx, channel, prop, value)`, `require_xfconf()`, `has_desktop_session()`                                                                                                                  |
| Shell    | `ensure_path_entry(ctx, directory, block_id)`: adds a directory to PATH in every `shell.rc_files` entry and for the rest of the run                                                                                                      |
| Errors   | `SetupError`, `ConfigError`, `CommandError`, `Skip(reason)`                                                                                                                                                                             |
| Paths    | `REPO_DIR`, `MODULES_DIR`, `SCRIPTS_DIR`, `HOME`, `expand_path(p)`                                                                                                                                                                      |

Paths given to helpers may use `~` and `$VARS`. Pass `sudo=True` for paths
outside your home.

## Rules that keep it idempotent and dry-run safe

1. **Never call `subprocess`, `os.system` or write files directly in a
   handler.** Use `ctx.run` for changes and `ctx.query` for inspection, or a
   helper. Otherwise dry-run would really change the system, and the summary
   would say `ok` when something changed.
2. **Check before you act.** If the helper doesn't check for you, query the
   current state first. For example, `ctx.query(["npm", "ls", "-g", pkg])`
   before `ctx.run(["npm", "i", "-g", pkg])`.
3. **Own whole files, or a marked block.** Don't append lines to user files
   without a check. Use `ensure_block` or `ensure_line`.
4. **Keep handlers order-independent within their group.** They run after all
   packages and services are in place.
5. **Run it twice.** The second run must report every step as `ok` or
   `skipped`.

## Logs and troubleshooting

Each run writes a detailed log to
`~/.local/state/arch-setup/logs/<timestamp>.log`. `latest.log` links to the
newest one, and the 30 most recent logs are kept. The log contains every
command, its full output and exit status, the file diffs, and errors with
tracebacks. With `-v` the same details are printed on the console.

| Symptom                                                   | Cause / fix                                                                                                           |
| --------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| `not found in the repositories: X`                        | X is misspelled or is an AUR package. Move it to `aur:`.                                                              |
| A handler shows `missing`                                 | It is referenced in config.yaml but `modules/<module>/<name>.py` doesn't exist yet. Write it or remove the reference. |
| `hotkeys` or an xfconf handler is `skipped`               | It needs a running XFCE session. Rerun from a terminal inside XFCE.                                                   |
| A handler is `skipped: required package(s) not in config` | Add the package to an enabled group, or adjust `requires`.                                                            |
| Mouse pointer invisible (moves and clicks, not drawn)     | Hardware cursor not drawn by modesetting. `desktop/xorg-swcursor` fixes it; log out/in after the run.                 |
| X won't start after `xorg-swcursor`                       | From a TTY: `sudo rm /etc/X11/xorg.conf.d/20-swcursor.conf`, then set `enabled: false` (e.g. proprietary nvidia).     |
| `docker` group has no effect                              | Log out and back in. Group membership applies to new sessions.                                                        |
| A step failed with `command failed (exit N)`              | The last output lines are shown. The full output is in `latest.log`.                                                  |
