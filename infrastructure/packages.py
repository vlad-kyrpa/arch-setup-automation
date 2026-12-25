"""Package management: system upgrade, pacman/AUR installs and cleanup."""

import shutil
import tempfile
from pathlib import Path

from .context import Context
from .errors import SetupError
from .logger import log

# Never reported or removed as "unlisted" by the cleanup stage.
ALWAYS_KEEP = {
    "base", "base-devel", "linux", "linux-lts", "linux-zen", "linux-hardened", "linux-firmware",
    "linux-headers", "linux-lts-headers", "intel-ucode", "amd-ucode", "sudo", "grub", "efibootmgr",
    "btrfs-progs", "e2fsprogs", "dosfstools", "python", "python-yaml", "git", "pacman-contrib",
}


# Upgrading these needs a reboot before the new version is in use.
REBOOT_PACKAGES = {
    "linux", "linux-lts", "linux-zen", "linux-hardened", "systemd", "glibc",
    "intel-ucode", "amd-ucode", "nvidia", "nvidia-lts", "nvidia-open",
}


def _non_empty_lines(output: str) -> list[str]:
    return [line.strip() for line in output.splitlines() if line.strip()]


# -- queries ---------------------------------------------------------------------
def _read_package_names(ctx: Context, pacman_option: str, check: bool = False) -> set[str]:
    return set(_non_empty_lines(ctx.query(["pacman", pacman_option], check=check).stdout))


def read_installed_packages(ctx: Context) -> set[str]:
    return ctx.cached("pkg:installed", lambda: _read_package_names(ctx, "-Qq", check=True))


def read_dependency_packages(ctx: Context) -> set[str]:
    """Installed packages marked as 'installed as a dependency'."""
    return ctx.cached("pkg:deps", lambda: _read_package_names(ctx, "-Qdq"))


def read_repo_packages(ctx: Context) -> set[str]:
    return ctx.cached("pkg:repo", lambda: _read_package_names(ctx, "-Slq", check=True))


def read_package_groups(ctx: Context) -> dict[str, set[str]]:
    """Package groups (e.g. 'xfce4') mapped to their member packages."""
    def compute():
        groups: dict[str, set[str]] = {}
        for line in _non_empty_lines(ctx.query(["pacman", "-Sg"]).stdout):
            group, _, member = line.partition(" ")
            groups.setdefault(group, set()).add(member)
        return groups
    return ctx.cached("pkg:groups", compute)


def expand_package_groups(ctx: Context, names: list[str]) -> list[str]:
    groups = read_package_groups(ctx)
    expanded: list[str] = []
    for name in names:
        expanded.extend(sorted(groups[name]) if name in groups else [name])
    return list(dict.fromkeys(expanded))


def is_package_installed(ctx: Context, name: str) -> bool:
    return name in read_installed_packages(ctx)


def _forget_installed_packages(ctx: Context) -> None:
    ctx.invalidate("pkg:installed", "pkg:deps")


# -- installing ------------------------------------------------------------------
def mark_as_explicitly_installed(ctx: Context, names: list[str]) -> None:
    """Mark configured packages as explicitly installed, so a package that was
    first pulled in as a dependency is never removed as an orphan."""
    deps = [n for n in names if n in read_dependency_packages(ctx)]
    if deps:
        ctx.run(["pacman", "-D", "--asexplicit", *deps], sudo=True,
                describe=f"mark {len(deps)} package(s) as explicitly installed: {' '.join(deps)}")
        _forget_installed_packages(ctx)


def install_missing_packages(ctx: Context, names: list[str], *, aur: bool = False) -> None:
    """Install whatever is missing from ``names`` in one transaction. Repo
    names are validated first; unknown ones are skipped and reported as a
    failure after the rest has been installed."""
    names = list(dict.fromkeys(names))
    unknown = [] if aur else _find_names_not_in_repos(ctx, names)
    known = [name for name in names if name not in unknown]
    targets = known if aur else expand_package_groups(ctx, known)

    missing = [name for name in targets if not is_package_installed(ctx, name)]
    log.debug("%d target(s), %d missing", len(targets), len(missing))
    if missing:
        installer = ctx.config.settings["aur_helper"] if aur else "pacman"
        ctx.run([installer, "-S", "--needed", "--noconfirm", *missing], sudo=not aur,
                describe=f"install {len(missing)} package(s): {' '.join(missing)}")
        _forget_installed_packages(ctx)
    mark_as_explicitly_installed(ctx, targets)

    if unknown:
        raise SetupError(f"not found in the repositories: {', '.join(unknown)} "
                         "(misspelled, or an AUR package that belongs under 'aur:')")


def _find_names_not_in_repos(ctx: Context, names: list[str]) -> list[str]:
    packages, groups = read_repo_packages(ctx), read_package_groups(ctx)
    return [name for name in names if name not in packages and name not in groups]


def install_aur_helper_if_missing(ctx: Context) -> None:
    """Build and install the AUR helper from its -bin AUR package."""
    helper = ctx.config.settings["aur_helper"]
    if shutil.which(helper):
        return
    if helper not in ("yay", "paru"):
        raise SetupError(f"settings.aur_helper must be 'yay' or 'paru', not '{helper}'")
    install_missing_packages(ctx, ["base-devel", "git"])
    url = f"https://aur.archlinux.org/{helper}-bin.git"
    with tempfile.TemporaryDirectory(prefix="arch-setup-aur-") as temp:
        checkout = Path(temp) / f"{helper}-bin"
        ctx.run(["git", "clone", "--depth", "1", url, checkout],
                describe=f"bootstrap {helper} from the AUR")
        ctx.run(["makepkg", "-si", "--noconfirm", "--needed"], cwd=checkout, track=False)
    _forget_installed_packages(ctx)


# -- system upgrade --------------------------------------------------------------
def upgrade_system(ctx: Context) -> None:
    """Upgrade all repo packages (and AUR packages if the helper is present).
    In dry-run mode only lists pending upgrades."""
    pending = _read_pending_upgrades(ctx)
    if pending:
        _upgrade_repo_packages(ctx, pending)
    _upgrade_aur_packages(ctx)


def _read_pending_upgrades(ctx: Context) -> list[str]:
    """Lines like "name 1.0-1 -> 1.1-1"."""
    if ctx.dry_run and shutil.which("checkupdates"):
        # Fresh results without touching the system database.
        pending = _non_empty_lines(ctx.query(["checkupdates"]).stdout)
    else:
        if ctx.dry_run:
            log.info("  (pacman-contrib not installed: "
                     "pending list is based on the last database sync)")
        else:
            ctx.run(["pacman", "-Sy"], sudo=True, track=False)
        pending = _non_empty_lines(ctx.query(["pacman", "-Qu"]).stdout)
    for line in pending:
        log.debug("  pending: %s", line)
    return pending


def _upgrade_repo_packages(ctx: Context, pending: list[str]) -> None:
    names = {line.split()[0] for line in pending}
    # An outdated keyring makes the upgrade fail on signature checks.
    if "archlinux-keyring" in names:
        ctx.run(["pacman", "-S", "--noconfirm", "archlinux-keyring"], sudo=True,
                describe="upgrade archlinux-keyring first")
    ctx.run(["pacman", "-Su", "--noconfirm"], sudo=True,
            describe=f"upgrade {len(pending)} repo package(s)")
    _forget_installed_packages(ctx)

    needs_reboot = sorted(names & REBOOT_PACKAGES)
    if needs_reboot:
        ctx.notice(f"Reboot: {', '.join(needs_reboot)} upgraded and only takes effect "
                   "after a restart.")


def _upgrade_aur_packages(ctx: Context) -> None:
    helper = ctx.config.settings["aur_helper"]
    if not shutil.which(helper):
        return
    pending = _non_empty_lines(ctx.query([helper, "-Qua"]).stdout)
    if pending:
        ctx.run([helper, "-Sua", "--noconfirm"],
                describe=f"upgrade {len(pending)} AUR package(s)")
        _forget_installed_packages(ctx)


# -- cleanup ---------------------------------------------------------------------
def remove_orphaned_packages(ctx: Context) -> None:
    """Remove packages that were installed as dependencies and are no longer
    required by anything. Repeats because removing one can orphan others."""
    for _ in range(5):
        orphans = _non_empty_lines(ctx.query(["pacman", "-Qdtq"]).stdout)
        if not orphans:
            return
        ctx.run(["pacman", "-Rns", "--noconfirm", *orphans], sudo=True,
                describe=f"remove {len(orphans)} orphaned package(s): {' '.join(orphans)}")
        _forget_installed_packages(ctx)
        if ctx.dry_run:
            return


def report_unlisted_packages(ctx: Context, names: list[str]) -> None:
    log.info("  not in the config: %s", " ".join(names))
    ctx.notice(f"{len(names)} installed package(s) are not in any enabled module: "
               f"{' '.join(names)}. Add them to a module or cleanup.keep, "
               "or set cleanup.remove_unlisted: true to remove them.")


def remove_unlisted_packages(ctx: Context, names: list[str]) -> None:
    ctx.run(["pacman", "-Rns", "--noconfirm", *names], sudo=True,
            describe=f"remove {len(names)} package(s) not in the config: {' '.join(names)}")
    _forget_installed_packages(ctx)


def find_unlisted_packages(ctx: Context) -> list[str]:
    """Explicitly installed packages that no enabled module lists."""
    helper = ctx.config.settings["aur_helper"]
    keep = ALWAYS_KEEP | set(ctx.config.cleanup["keep"]) | {helper, f"{helper}-bin"}
    listed = set(expand_package_groups(ctx, sorted(ctx.config.desired_packages())))
    return sorted(_read_package_names(ctx, "-Qeq") - listed - keep)


def prune_package_cache(ctx: Context, keep: int) -> None:
    """Keep only the newest ``keep`` versions of each package in the cache."""
    if not shutil.which("paccache"):
        log.info("  paccache not found (pacman-contrib), skipping cache cleanup")
        return
    preview = ctx.query(["paccache", "-d", "-k", str(keep)]).stdout
    if "no candidate packages found" in preview:
        return
    ctx.run(["paccache", "-r", "-k", str(keep)], sudo=True,
            describe=f"prune package cache (keep {keep} versions)")


def clean_up_packages(ctx: Context) -> None:
    """The cleanup stage, configured by ``cleanup:`` in the global config."""
    settings = ctx.config.cleanup
    if settings["orphans"]:
        remove_orphaned_packages(ctx)

    unlisted = find_unlisted_packages(ctx)
    if unlisted and settings["remove_unlisted"]:
        remove_unlisted_packages(ctx, unlisted)
    elif unlisted:
        report_unlisted_packages(ctx, unlisted)

    if settings["cache_keep"] is not None:
        prune_package_cache(ctx, int(settings["cache_keep"]))
