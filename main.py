#!/usr/bin/env python3
"""Orchestrator: reads the configuration, builds the list of steps and runs them.

Infrastructure lives in ./infrastructure, everything specific to one app or
topic in ./modules/<group>/<name>/. Start it through ./setup.sh.
"""

import argparse
import sys
from functools import partial
from pathlib import Path
from typing import Callable

import infrastructure as infra
from infrastructure import Status, log

Step = tuple[str, Callable[[], None]]  # name in the summary, function to run

# Stages in execution order. Each produces one or more steps.
STAGES = ["update", "packages", "aur", "services", "modules", "shell", "hotkeys", "cleanup"]


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="setup.sh",
        description="Idempotent Arch Linux desktop setup built from modules.",
    )
    add = parser.add_argument
    add("-n", "--dry-run", action="store_true",
        help="inspect the system and show what would change, without changing anything")
    add("-c", "--config", type=Path, default=infra.DEFAULT_CONFIG,
        help="global configuration file (default: config.yaml)")
    add("--only", action="append", default=[], metavar="MODULE[,MODULE]",
        help="process only these modules or groups (repeatable)")
    add("--skip", action="append", default=[], metavar="MODULE[,MODULE]",
        help="leave these modules or groups out (repeatable)")
    add("--skip-stage", action="append", default=[], choices=STAGES, metavar="STAGE",
        help=f"leave out a stage: {', '.join(STAGES)} (repeatable)")
    add("--no-update", action="store_true",
        help="do not upgrade installed packages")
    add("--no-cleanup", action="store_true",
        help="do not remove orphans or prune the cache")
    add("--fail-fast", action="store_true",
        help="stop at the first failed step")
    add("--list", action="store_true",
        help="show modules, their steps and stages, then exit")
    add("-v", "--verbose", action="store_true",
        help="show debug output and command output")
    return parser.parse_args(argv)


# -- selecting what runs -----------------------------------------------------------
def split_comma_separated(values: list[str]) -> list[str]:
    return [name.strip() for value in values for name in value.split(",") if name.strip()]


def select_modules(config: infra.Config, only: list[str],
                   skip: list[str]) -> list[infra.ModuleConfig]:
    """Apply --only and --skip; both take module and group names."""
    groups = {module.group for module in config.modules}
    for name in (*only, *skip):
        if name not in groups:
            config.get_enabled_module(name)  # raises ConfigError for unknown names

    def is_named_in(module: infra.ModuleConfig, names: list[str]) -> bool:
        return module.name in names or module.group in names

    return [module for module in config.modules
            if (not only or is_named_in(module, only)) and not is_named_in(module, skip)]


def list_skipped_stages(settings: dict, args: argparse.Namespace) -> set[str]:
    skipped = set(args.skip_stage)
    if args.no_update or not settings["update"]:
        skipped.add("update")
    if args.no_cleanup or not settings["cleanup"]:
        skipped.add("cleanup")
    return skipped


# -- plan --------------------------------------------------------------------------
def build_plan(ctx: infra.Context, modules: list[infra.ModuleConfig],
               skipped_stages: set[str]) -> list[Step]:
    """All steps in execution order."""
    steps_by_stage: dict[str, list[Step]] = {
        "update": [("system update", partial(infra.upgrade_system, ctx))],
        "packages": list_package_steps(ctx, modules),
        "aur": list_aur_steps(ctx, modules),
        "services": [(f"{module.name}: services", partial(infra.apply_module_services, ctx, module))
                     for module in modules if module.services or module.user_groups],
        "modules": [step for module in modules for step in infra.list_module_steps(ctx, module)],
        "shell": [("shell aliases and scripts", partial(infra.install_aliases_and_scripts, ctx))],
        "hotkeys": [("hotkeys", partial(infra.apply_hotkeys, ctx))],
        "cleanup": [("cleanup", partial(infra.clean_up_packages, ctx))],
    }
    return [step for stage in STAGES if stage not in skipped_stages
            for step in steps_by_stage[stage]]


def list_package_steps(ctx: infra.Context, modules: list[infra.ModuleConfig]) -> list[Step]:
    packages = [package for module in modules for package in module.packages]
    if not packages:
        return []
    return [("packages", partial(infra.install_missing_packages, ctx, packages))]


def list_aur_steps(ctx: infra.Context, modules: list[infra.ModuleConfig]) -> list[Step]:
    packages = [package for module in modules for package in module.aur]
    if not packages:
        return []

    def install_aur_packages():
        infra.install_aur_helper_if_missing(ctx)
        infra.install_missing_packages(ctx, packages, aur=True)
    return [("aur packages", install_aur_packages)]


# -- running -----------------------------------------------------------------------
def run_steps(ctx: infra.Context, steps: list[Step], fail_fast: bool) -> None:
    try:
        for number, (name, function) in enumerate(steps, 1):
            position = f"[{number:>{len(str(len(steps)))}}/{len(steps)}] "
            result = ctx.run_step(name, function, position)
            if result.status == Status.FAILED and fail_fast:
                log.error("stopping after failed step (fail-fast)")
                return
    except KeyboardInterrupt:
        log.error("interrupted")


def print_modules_and_stages(config: infra.Config) -> None:
    ctx = infra.Context(config, dry_run=True)
    print(f"Config: {config.path}\n\nEnabled modules (in order):")
    group = None
    for module in config.modules:
        if module.group != group:
            group = module.group
            print(f"\n{group}")
        counts = f"{len(module.packages):>3} pkg  {len(module.aur):>2} aur"
        description = f"  - {module.description}" if module.description else ""
        print(f"  {module.name:<20} {counts}{description}")
        for step_name, _ in infra.list_module_steps(ctx, module):
            print(f"      step {step_name}")

    enabled = {module.name for module in config.modules}
    not_enabled = [f"{directory.parent.name}/{name}"
                   for name, directory in infra.find_all_modules().items() if name not in enabled]
    print(f"\nNot enabled: {', '.join(not_enabled) or 'none'}")
    print(f"Stages (in order): preflight, {', '.join(STAGES)}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    log_path = infra.setup_logging(args.verbose)

    try:
        config = infra.load_config(args.config)
        if args.list:
            print_modules_and_stages(config)
            return 0
        modules = select_modules(config, split_comma_separated(args.only),
                                 split_comma_separated(args.skip))
    except infra.ConfigError as error:
        log.error("%s", error)
        return 2

    skipped_stages = list_skipped_stages(config.settings, args)
    ctx = infra.Context(config, dry_run=args.dry_run, update="update" not in skipped_stages)
    log.info("arch-setup%s | config: %s | modules: %s", " (DRY RUN)" if ctx.dry_run else "",
             config.path, ", ".join(module.name for module in modules) or "none")
    log.info("log file: %s", log_path)

    if ctx.run_step("preflight", partial(infra.preflight, ctx)).status == Status.FAILED:
        infra.print_summary(ctx.results, ctx.dry_run, log_path)
        return 1
    run_steps(ctx, build_plan(ctx, modules, skipped_stages),
              fail_fast=args.fail_fast or config.settings["fail_fast"])

    infra.print_summary(ctx.results, ctx.dry_run, log_path)
    infra.print_notices(ctx.notices, ctx.results, ctx.dry_run, log_path)
    return 1 if any(result.status == Status.FAILED for result in ctx.results) else 0


if __name__ == "__main__":
    sys.exit(main())
