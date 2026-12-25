#!/usr/bin/env python3
"""Orchestrator: reads the configuration, builds the list of steps and runs them.

Infrastructure lives in ./infrastructure, everything specific to one app or
topic in ./modules/<group>/<name>/. Start it through ./setup.sh.
"""

import argparse
import sys
from functools import partial
from pathlib import Path

import infrastructure as infra
from infrastructure import Status, log

# Stages in execution order. Each produces one or more steps.
STAGES = ["update", "packages", "aur", "services", "modules", "shell", "hotkeys", "cleanup"]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="setup.sh",
        description="Idempotent Arch Linux desktop setup built from modules.",
    )
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="inspect the system and show what would change, without changing anything")
    parser.add_argument("-c", "--config", type=Path, default=infra.DEFAULT_CONFIG,
                        help="global configuration file (default: config.yaml)")
    parser.add_argument("--only", action="append", default=[], metavar="MODULE[,MODULE]",
                        help="process only these modules or groups (repeatable)")
    parser.add_argument("--skip", action="append", default=[], metavar="MODULE[,MODULE]",
                        help="leave these modules or groups out (repeatable)")
    parser.add_argument("--skip-stage", action="append", default=[], choices=STAGES, metavar="STAGE",
                        help=f"leave out a stage: {', '.join(STAGES)} (repeatable)")
    parser.add_argument("--no-update", action="store_true", help="do not upgrade installed packages")
    parser.add_argument("--no-cleanup", action="store_true", help="do not remove orphans or prune the cache")
    parser.add_argument("--fail-fast", action="store_true", help="stop at the first failed step")
    parser.add_argument("--list", action="store_true", help="show modules, their steps and stages, then exit")
    parser.add_argument("-v", "--verbose", action="store_true", help="show debug output and command output")
    return parser.parse_args(argv)


def _split(values: list[str]) -> list[str]:
    return [v.strip() for value in values for v in value.split(",") if v.strip()]


def select_modules(config: infra.Config, only: list[str], skip: list[str]) -> list[infra.ModuleConfig]:
    """Apply --only and --skip; both take module and group names."""
    groups = {m.group for m in config.modules}
    for name in (*only, *skip):
        if name not in groups:
            config.module(name)  # raises ConfigError for unknown names

    def named(m: infra.ModuleConfig, names: list[str]) -> bool:
        return m.name in names or m.group in names
    return [m for m in config.modules if (not only or named(m, only)) and not named(m, skip)]


def build_plan(ctx: infra.Context, args: argparse.Namespace, modules: list[infra.ModuleConfig]):
    """Return [(step name, callable)] in execution order."""
    settings = ctx.config.settings
    skipped = set(args.skip_stage)
    if args.no_update or not settings["update"]:
        skipped.add("update")
    if args.no_cleanup or not settings["cleanup"]:
        skipped.add("cleanup")

    plan: list[tuple[str, object]] = []

    def add(stage: str, name: str, fn) -> None:
        if stage not in skipped:
            plan.append((name, fn))

    add("update", "system update", partial(infra.system_update, ctx))

    repo = [p for m in modules for p in m.packages]
    if repo:
        add("packages", "packages", partial(infra.install_packages, ctx, repo))

    aur = [p for m in modules for p in m.aur]
    if aur:
        def install_aur():
            infra.ensure_aur_helper(ctx)
            infra.install_packages(ctx, aur, aur=True)
        add("aur", "aur packages", install_aur)

    for m in modules:
        if m.services or m.user_groups:
            add("services", f"{m.name}: services", partial(infra.apply_module_services, ctx, m))

    for m in modules:
        for name, fn in infra.module_steps(ctx, m):
            add("modules", name, fn)

    add("shell", "shell aliases and scripts", partial(infra.setup_shell, ctx))
    add("hotkeys", "hotkeys", partial(infra.apply_hotkeys, ctx))
    add("cleanup", "cleanup", partial(infra.cleanup, ctx))
    return plan


def print_list(config: infra.Config) -> None:
    ctx = infra.Context(config, dry_run=True)
    print(f"Config: {config.path}\n\nEnabled modules (in order):")
    group = None
    for m in config.modules:
        if m.group != group:
            group = m.group
            print(f"\n{group}")
        print(f"  {m.name:<20} {len(m.packages):>3} pkg  {len(m.aur):>2} aur" + (f"  - {m.description}" if m.description else ""))
        for name, _ in infra.module_steps(ctx, m):
            print(f"      step {name}")
    enabled = {m.name for m in config.modules}
    disabled = [f"{path.parent.name}/{name}" for name, path in infra.available_modules().items() if name not in enabled]
    print(f"\nNot enabled: {', '.join(disabled) or 'none'}")
    print(f"Stages (in order): preflight, {', '.join(STAGES)}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    log_path = infra.setup_logging(args.verbose)

    try:
        config = infra.load_config(args.config)
        if args.list:
            print_list(config)
            return 0
        modules = select_modules(config, _split(args.only), _split(args.skip))
    except infra.ConfigError as error:
        log.error("%s", error)
        return 2

    ctx = infra.Context(config, dry_run=args.dry_run,
                        update=config.settings["update"] and not args.no_update and "update" not in args.skip_stage)
    log.info("arch-setup%s | config: %s | modules: %s", " (DRY RUN)" if ctx.dry_run else "",
             config.path, ", ".join(m.name for m in modules) or "none")
    log.info("log file: %s", log_path)

    if ctx.run_step("preflight", partial(infra.preflight, ctx)).status == Status.FAILED:
        infra.print_summary(ctx.results, ctx.dry_run, log_path)
        return 1

    fail_fast = args.fail_fast or config.settings["fail_fast"]
    try:
        for name, fn in build_plan(ctx, args, modules):
            if ctx.run_step(name, fn).status == Status.FAILED and fail_fast:
                log.error("stopping after failed step (fail-fast)")
                break
    except KeyboardInterrupt:
        log.error("interrupted")

    infra.print_summary(ctx.results, ctx.dry_run, log_path)
    infra.print_notices(ctx.notices, ctx.results, ctx.dry_run, log_path)
    return 1 if any(r.status == Status.FAILED for r in ctx.results) else 0


if __name__ == "__main__":
    sys.exit(main())
