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


def _lines(output: str) -> list[str]:
    return [line.strip() for line in output.splitlines() if line.strip()]


# -- queries ---------------------------------------------------------------------
def installed_packages(ctx: Context) -> set[str]:
    return ctx.cached("pkg:installed", lambda: set(_lines(ctx.query(["pacman", "-Qq"], check=True).stdout)))


def dependency_packages(ctx: Context) -> set[str]:
    """Installed packages marked as 'installed as a dependency'."""
    return ctx.cached("pkg:deps", lambda: set(_lines(ctx.query(["pacman", "-Qdq"]).stdout)))


def repo_packages(ctx: Context) -> set[str]:
    return ctx.cached("pkg:repo", lambda: set(_lines(ctx.query(["pacman", "-Slq"], check=True).stdout)))


def repo_groups(ctx: Context) -> dict[str, set[str]]:
    """Package groups (e.g. 'xfce4') mapped to their member packages."""
    def compute():
        groups: dict[str, set[str]] = {}
        for line in _lines(ctx.query(["pacman", "-Sg"]).stdout):
            group, _, member = line.partition(" ")
            groups.setdefault(group, set()).add(member)
        return groups
    return ctx.cached("pkg:groups", compute)


def expand_groups(ctx: Context, names: list[str]) -> list[str]:
    groups = repo_groups(ctx)
    expanded: list[str] = []
    for name in names:
        expanded.extend(sorted(groups[name]) if name in groups else [name])
    return list(dict.fromkeys(expanded))


def is_installed(ctx: Context, name: str) -> bool:
    return name in installed_packages(ctx)


def _invalidate(ctx: Context) -> None:
    ctx.invalidate("pkg:installed", "pkg:deps")


# -- installing ------------------------------------------------------------------
def mark_explicit(ctx: Context, names: list[str]) -> None:
    """Mark configured packages as explicitly installed, so a package that was
    first pulled in as a dependency is never removed as an orphan."""
    deps = [n for n in names if n in dependency_packages(ctx)]
    if deps:
        ctx.run(["pacman", "-D", "--asexplicit", *deps], sudo=True,
                describe=f"mark {len(deps)} package(s) as explicitly installed: {' '.join(deps)}")
        _invalidate(ctx)


def install_packages(ctx: Context, names: list[str], *, aur: bool = False) -> None:
    """Install whatever is missing from ``names`` in one transaction. Repo
    names are validated first; unknown ones are skipped and reported as a
    failure after the rest has been installed."""
    names = list(dict.fromkeys(names))
    unknown: list[str] = []
    if aur:
        targets = names
    else:
        known, groups = repo_packages(ctx), repo_groups(ctx)
        unknown = [n for n in names if n not in known and n not in groups]
        targets = expand_groups(ctx, [n for n in names if n not in unknown])

    missing = [n for n in targets if not is_installed(ctx, n)]
    log.debug("%d target(s), %d missing", len(targets), len(missing))
    if missing:
        if aur:
            helper = ctx.config.settings["aur_helper"]
            cmd, sudo = [helper, "-S", "--needed", "--noconfirm", *missing], False
        else:
            cmd, sudo = ["pacman", "-S", "--needed", "--noconfirm", *missing], True
        ctx.run(cmd, sudo=sudo, describe=f"install {len(missing)} package(s): {' '.join(missing)}")
        _invalidate(ctx)
    mark_explicit(ctx, targets)

    if unknown:
        raise SetupError(f"not found in the repositories: {', '.join(unknown)} "
                         "(misspelled, or an AUR package that belongs under 'aur:')")


def ensure_aur_helper(ctx: Context) -> None:
    """Build and install the AUR helper from its -bin AUR package if missing."""
    helper = ctx.config.settings["aur_helper"]
    if shutil.which(helper):
        return
    if helper not in ("yay", "paru"):
        raise SetupError(f"settings.aur_helper must be 'yay' or 'paru', not '{helper}'")
    install_packages(ctx, ["base-devel", "git"])
    with tempfile.TemporaryDirectory(prefix="arch-setup-aur-") as temp:
        checkout = Path(temp) / f"{helper}-bin"
        ctx.run(["git", "clone", "--depth", "1", f"https://aur.archlinux.org/{helper}-bin.git", checkout],
                describe=f"bootstrap {helper} from the AUR")
        ctx.run(["makepkg", "-si", "--noconfirm", "--needed"], cwd=checkout, track=False)
    _invalidate(ctx)


# -- system upgrade --------------------------------------------------------------
def system_update(ctx: Context) -> None:
    """Upgrade all repo packages (and AUR packages if the helper is present).
    In dry-run mode only lists pending upgrades (``checkupdates`` gives fresh
    results without touching the system database when pacman-contrib is installed)."""
    helper = ctx.config.settings["aur_helper"]
    if ctx.dry_run:
        if shutil.which("checkupdates"):
            pending = _lines(ctx.query(["checkupdates"]).stdout)
        else:
            log.info("  (pacman-contrib not installed: pending list is based on the last database sync)")
            pending = _lines(ctx.query(["pacman", "-Qu"]).stdout)
    else:
        ctx.run(["pacman", "-Sy"], sudo=True, track=False)
        pending = _lines(ctx.query(["pacman", "-Qu"]).stdout)

    for line in pending:
        log.debug("  pending: %s", line)
    if pending:
        # An outdated keyring makes the upgrade fail on signature checks.
        if any(line.startswith("archlinux-keyring ") for line in pending):
            ctx.run(["pacman", "-S", "--noconfirm", "archlinux-keyring"], sudo=True,
                    describe="upgrade archlinux-keyring first")
        ctx.run(["pacman", "-Su", "--noconfirm"], sudo=True, describe=f"upgrade {len(pending)} repo package(s)")
        _invalidate(ctx)
        upgraded = {line.split()[0] for line in pending}
        reboot_for = sorted(upgraded & REBOOT_PACKAGES)
        if reboot_for:
            ctx.notice(f"Reboot: {', '.join(reboot_for)} upgraded and only takes effect after a restart.")

    if shutil.which(helper):
        aur_pending = _lines(ctx.query([helper, "-Qua"]).stdout)
        if aur_pending:
            ctx.run([helper, "-Sua", "--noconfirm"], describe=f"upgrade {len(aur_pending)} AUR package(s)")
            _invalidate(ctx)


# -- cleanup ---------------------------------------------------------------------
def remove_orphans(ctx: Context) -> None:
    """Remove packages that were installed as dependencies and are no longer
    required by anything. Repeats because removing one can orphan others."""
    for _ in range(5):
        orphans = _lines(ctx.query(["pacman", "-Qdtq"]).stdout)
        if not orphans:
            return
        ctx.run(["pacman", "-Rns", "--noconfirm", *orphans], sudo=True,
                describe=f"remove {len(orphans)} orphaned package(s): {' '.join(orphans)}")
        _invalidate(ctx)
        if ctx.dry_run:
            return


def handle_unlisted(ctx: Context, remove: bool, keep: list[str]) -> None:
    """Find explicitly installed packages that no enabled module lists. They are
    only reported unless ``cleanup.remove_unlisted`` is true."""
    desired = set(expand_groups(ctx, sorted(ctx.config.desired_packages())))
    keep_set = ALWAYS_KEEP | set(keep) | {ctx.config.settings["aur_helper"], f"{ctx.config.settings['aur_helper']}-bin"}
    explicit = set(_lines(ctx.query(["pacman", "-Qeq"]).stdout))
    unlisted = sorted(explicit - desired - keep_set)
    if not unlisted:
        return
    if remove:
        ctx.run(["pacman", "-Rns", "--noconfirm", *unlisted], sudo=True,
                describe=f"remove {len(unlisted)} package(s) not in the config: {' '.join(unlisted)}")
        _invalidate(ctx)
    else:
        log.info("  not in the config: %s", " ".join(unlisted))
        ctx.notice(f"{len(unlisted)} installed package(s) are not in any enabled module: {' '.join(unlisted)}. "
                   "Add them to a module or cleanup.keep, or set cleanup.remove_unlisted: true to remove them.")


def clean_package_cache(ctx: Context, keep: int) -> None:
    """Keep only the newest ``keep`` versions of each package in the cache."""
    if not shutil.which("paccache"):
        log.info("  paccache not found (pacman-contrib), skipping cache cleanup")
        return
    preview = ctx.query(["paccache", "-d", "-k", str(keep)]).stdout
    if "no candidate packages found" in preview:
        return
    ctx.run(["paccache", "-r", "-k", str(keep)], sudo=True, describe=f"prune package cache (keep {keep} versions)")


def cleanup(ctx: Context) -> None:
    cfg = ctx.config.cleanup
    if cfg["orphans"]:
        remove_orphans(ctx)
    handle_unlisted(ctx, bool(cfg["remove_unlisted"]), cfg["keep"])
    if cfg["cache_keep"] is not None:
        clean_package_cache(ctx, int(cfg["cache_keep"]))
