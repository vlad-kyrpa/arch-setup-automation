# arch-setup-automation

Turns a minimal Arch Linux install into a configured XFCE desktop. Everything
it sets up, including packages, services, font, Kitty, keyboard shortcuts and
themes, is listed in [`config.yaml`](config.yaml). Comments in that file explain
each section. Running the setup again redoes only the parts whose
configuration changed.

## Usage

Requirements:

- Arch Linux with network access
- A normal user account with `sudo` (don't run the setup as root)

```sh
git clone <this repo> ~/arch-setup-automation
cd ~/arch-setup-automation
./check-system.sh
```

On a fresh install:

1. Run it from a text console (TTY). It installs and configures everything,
   then starts LightDM. The XFCE settings and shortcut steps are skipped.
2. Log in to XFCE, open a terminal and run `./check-system.sh` again to apply
   the XFCE settings and shortcuts.

To change something later, edit `config.yaml` and run `./check-system.sh` again.

| Command | Effect |
| --- | --- |
| `./check-system.sh` | Run new and changed steps |
| `./check-system.sh --force` | Rerun every step |

## Logs

Each run ends with a summary that marks each step as `done`, `unchanged`,
`skipped` (it can't run here yet and stays pending), `failed`, or `not run`
(after a failure). A log of each run is saved in
`~/.local/state/arch-setup/logs/`, and the newest 20 are kept.

## Troubleshooting

- **XFCE or shortcut step is always skipped:** run the setup from a terminal
  inside an XFCE session.
- **`theme '…' is not installed`:** use one of the names listed in the error.
- **Kitty theme step fails:** check the network connection.
- **Start over:** run `./check-system.sh --force`, or delete
  `~/.local/state/arch-setup/jobs.json`.
