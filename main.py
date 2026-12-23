#!/usr/bin/env python3
"""Orchestrator: reads config.yaml, builds the list of steps and runs them.

Infrastructure lives in ./infrastructure, package/stage specific code in
./modules/<module>/<name>.py. Start it through ./setup.sh.
"""

import argparse
import sys
from functools import partial
from pathlib import Path

import infrastructure as infra
from infrastructure import Status, log

# Stages in execution order. Each produces one or more steps.
STAGES = ["update", "packages", "aur", "services", "handlers", "shell", "hotkeys", "cleanup"]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="setup.sh",
        description="Idempotent Arch Linux desktop setup driven by config.yaml.",
    )
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="inspect the system and show what would change, without changing anything")
    parser.add_argument("-c", "--config", type=Path, default=infra.DEFAULT_CONFIG,
                        help="configuration file (default: config.yaml)")
    parser.add_argument("--only", action="append", default=[], metavar="GROUP[,GROUP]",
                        help="process only these groups (repeatable)")
    parser.add_argument("--skip", action="append", default=[], metavar="GROUP[,GROUP]",
                        help="leave these groups out (repeatable)")
    parser.add_argument("--skip-stage", action="append", default=[], choices=STAGES, metavar="STAGE",
                        help=f"leave out a stage: {', '.join(STAGES)} (repeatable)")
    parser.add_argument("--no-update", action="store_true", help="do not upgrade installed packages")
    parser.add_argument("--no-cleanup", action="store_true", help="do not remove orphans or prune the cache")
    parser.add_argument("--fail-fast", action="store_true", help="stop at the first failed step")
    parser.add_argument("--list", action="store_true", help="show groups, handlers and stages, then exit")
    parser.add_argument("-v", "--verbose", action="store_true", help="show debug output and command output")
    return parser.parse_args(argv)


def _split(values: list[str]) -> list[str]:
    return [v.strip() for value in values for v in value.split(",") if v.strip()]


def select_groups(config: infra.Config, only: list[str], skip: list[str]) -> list[infra.Group]:
    for name in (*only, *skip):
        config.group(name)  # raises ConfigError for unknown names
    groups = config.enabled_groups()
    if only:
        groups = [g for g in groups if g.name in only]
    return [g for g in groups if g.name not in skip]


def build_plan(ctx: infra.Context, args: argparse.Namespace, groups: list[infra.Group]):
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

    repo = [p for g in groups for p in g.packages]
    if repo:
        add("packages", "packages", partial(infra.install_packages, ctx, repo))

    aur = [p for g in groups for p in g.aur]
    if aur:
        def install_aur():
            infra.ensure_aur_helper(ctx)
            infra.install_packages(ctx, aur, aur=True)
        add("aur", "aur packages", install_aur)

    for g in groups:
        if g.services or g.user_groups:
            add("services", f"services: {g.name}", partial(infra.apply_group_services, ctx, g))

    for g in groups:
        for spec in g.handlers:
            add("handlers", f"{g.name}: {spec.ref}", partial(infra.run_handler, ctx, spec))

    add("shell", "shell aliases and scripts", partial(infra.setup_shell, ctx))
    add("hotkeys", "hotkeys", partial(infra.apply_hotkeys, ctx))
    add("cleanup", "cleanup", partial(infra.cleanup, ctx))
    return plan


def print_list(config: infra.Config) -> None:
    print(f"Config: {config.path}\n\nGroups:")
    for g in config.groups:
        state = "" if g.enabled else "  (disabled)"
        print(f"  {g.name:<22} {len(g.packages):>3} pkg  {len(g.aur):>2} aur{state}"
              + (f"  - {g.description}" if g.description else ""))
        for spec in g.handlers:
            print(f"      handler {spec.ref:<28} {infra.handler_status(spec)}")
    print(f"\nStages (in order): preflight, {', '.join(STAGES)}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    log_path = infra.setup_logging(args.verbose)

    try:
        config = infra.load_config(args.config)
        if args.list:
            print_list(config)
            return 0
        groups = select_groups(config, _split(args.only), _split(args.skip))
    except infra.ConfigError as error:
        log.error("%s", error)
        return 2

    ctx = infra.Context(config, dry_run=args.dry_run,
                        update=config.settings["update"] and not args.no_update and "update" not in args.skip_stage)
    log.info("arch-setup%s | config: %s | groups: %s", " (DRY RUN)" if ctx.dry_run else "",
             config.path, ", ".join(g.name for g in groups) or "none")
    log.info("log file: %s", log_path)

    if ctx.run_step("preflight", partial(infra.preflight, ctx)).status == Status.FAILED:
        infra.print_summary(ctx.results, ctx.dry_run, log_path)
        return 1

    fail_fast = args.fail_fast or config.settings["fail_fast"]
    try:
        for name, fn in build_plan(ctx, args, groups):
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
