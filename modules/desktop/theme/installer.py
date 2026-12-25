"""Install only the theme variants in use, into your home directory.

The AUR packages for Colloid build every color scheme, accent and size (over
300 GTK themes, 30+ minutes). This runs the upstream installers for a single
variant instead, and downloads one prebuilt Bibata cursor.

The variants come from the names in the global theme:

    gtk, xfwm4   Colloid[-Accent][-Light|-Dark][-Compact]  -> ~/.local/share/themes
    icons        Colloid[-Accent][-Light|-Dark]            -> ~/.local/share/icons
    cursor.name  Bibata-*                                  -> ~/.icons

Other names are left alone: install those with a package. The pinned upstream
versions are in ``options.sources``.

Each installed theme holds a stamp file with
the options it was built from, so reruns do nothing until you change them.
"""

import hashlib
import shutil
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import infrastructure as infra

GTK_REPO = "https://github.com/vinceliuice/Colloid-gtk-theme.git"
ICON_REPO = "https://github.com/vinceliuice/Colloid-icon-theme.git"
CURSOR_URL = "https://github.com/ful1e5/Bibata_Cursor/releases/download/v{version}/{name}.tar.xz"
STAMP_FILE = ".arch-setup"


ACCENTS = ("purple", "pink", "red", "orange", "yellow", "green", "teal", "grey")


# -- theme names -------------------------------------------------------------------
@dataclass
class ColloidVariant:
    """Values as the upstream installer spells them."""
    accent: str = "default"
    color: str = "standard"
    size: str = "standard"


def parse_colloid_name(name: str) -> ColloidVariant | None:
    """'Colloid-Orange-Dark' -> its variant; None for a theme that isn't Colloid."""
    base, *parts = name.split("-")
    if base != "Colloid":
        return None
    variant = ColloidVariant()
    for part in map(str.lower, parts):
        if part in ACCENTS:
            variant.accent = part
        elif part in ("light", "dark"):
            variant.color = part
        elif part == "compact":
            variant.size = part
    if format_colloid_name(variant) != name:
        raise infra.SetupError(
            f"unknown Colloid variant '{name}', expected "
            "Colloid[-Accent][-Light|-Dark][-Compact] "
            f"with accent {', '.join(accent.capitalize() for accent in ACCENTS)}")
    return variant


def format_colloid_name(variant: ColloidVariant) -> str:
    parts = [variant.accent, variant.color, variant.size]
    return "-".join(["Colloid", *(part.capitalize() for part in parts
                                  if part not in ("default", "standard"))])


# -- installing --------------------------------------------------------------------
class ThemeInstaller:
    def __init__(self, ctx: infra.Context, theme: dict, sources: dict):
        self.ctx = ctx
        self.theme = theme
        self.sources = sources

    def run(self):
        """Independent downloads: one failing does not stop the others."""
        errors = []
        for section, install, name in self.list_themes_to_install():
            try:
                install(name, self.sources.get(section) or {})
            except KeyError as error:
                errors.append(f"{name}: options.sources.{section} has no {error}")
            except infra.SetupError as error:
                errors.append(f"{name}: {error}")
        if errors:
            raise infra.SetupError("; ".join(errors))

    def list_themes_to_install(self) -> list[tuple[str, Callable, str]]:
        """[(section in options.sources, install method, theme name)]"""
        gtk, window_borders = self.theme.get("gtk"), self.theme.get("xfwm4")
        cursor = (self.theme.get("cursor") or {}).get("name")
        themes = [("gtk", self.install_gtk_theme, gtk)]
        if window_borders != gtk:
            themes.append(("gtk", self.install_gtk_theme, window_borders))
        themes.append(("icons", self.install_icon_theme, self.theme.get("icons")))
        themes.append(("cursor", self.install_cursor_theme, cursor))
        return [theme for theme in themes if theme[2]]

    # -- one method per kind of theme ------------------------------------------------
    def install_gtk_theme(self, name: str, source: dict):
        variant = parse_colloid_name(name)
        if variant is None:
            return
        commit = source["commit"]
        buttons = source.get("buttons", "mac")
        if buttons not in ("normal", "mac"):
            raise infra.SetupError(f"buttons: expected normal or mac, got '{buttons}'")
        options = ["-t", variant.accent, "-c", variant.color, "-s", variant.size]
        stamp = f"{GTK_REPO} {commit}"
        if buttons == "normal":
            options += ["--tweaks", "normal"]
            stamp += " buttons=normal"  # not part of the theme's name

        def build(work: Path, out: Path):
            self.run_colloid_installer(GTK_REPO, commit, work, out, options)
        if self.build_and_install(name, "~/.local/share/themes", stamp, build):
            self.reload_window_borders(name)

    def install_icon_theme(self, name: str, source: dict):
        variant = parse_colloid_name(name)
        if variant is None:
            return
        if variant.size != "standard":
            raise infra.SetupError("Colloid icons have no -Compact variant")
        commit = source["commit"]

        def build(work: Path, out: Path):
            self.run_colloid_installer(ICON_REPO, commit, work, out,
                                       ["-s", "default", "-t", variant.accent])
        # The installer always creates the plain, -Light and -Dark folders,
        # and -Dark links into -Light.
        dark_name = format_colloid_name(ColloidVariant(accent=variant.accent, color="dark"))
        self.build_and_install(dark_name, "~/.local/share/icons", f"{ICON_REPO} {commit}", build)

    def install_cursor_theme(self, name: str, source: dict):
        if not name.startswith("Bibata-"):
            return
        url = CURSOR_URL.format(name=name, version=source["version"])
        sha256 = (source.get("sha256") or {}).get(name)
        if not sha256:
            raise infra.SetupError(
                f"add the checksum of {url} to options.sources.cursor.sha256")

        def build(work: Path, out: Path):
            self.download_and_unpack(url, sha256, work, out)
        self.build_and_install(name, "~/.icons", f"{url} {sha256}", build)

    # -- building --------------------------------------------------------------------
    def build_and_install(self, name: str, target_dir: str, stamp: str,
                          build: Callable[[Path, Path], None]) -> bool:
        """Build into a temporary directory, then swap the result into
        ``target_dir``, so an interrupted run never leaves half a theme behind.
        ``stamp`` identifies what it was built from: same stamp, nothing to do.
        Returns whether anything was (or would be) installed."""
        target = infra.expand_path(target_dir)
        if infra.read_text_or_empty(target / name / STAMP_FILE).strip() == stamp:
            return False
        self.ctx.record_change(f"install {name} into {target}")
        if self.ctx.dry_run:
            return True
        with tempfile.TemporaryDirectory(prefix="arch-setup-theme-") as temp:
            work, out = Path(temp) / "work", Path(temp) / "out"
            work.mkdir()
            out.mkdir()
            build(work, out)
            if not (out / name).is_dir():
                raise infra.SetupError(f"the upstream installer did not create {name}")
            (out / name / STAMP_FILE).write_text(stamp + "\n", encoding="utf-8")
            target.mkdir(parents=True, exist_ok=True)
            # The stamped folder goes last: it marks the whole set as complete.
            for folder in sorted(out.iterdir(), key=lambda path: path.name == name):
                replace_folder(folder, target / folder.name)
        return True

    def run_colloid_installer(self, repo: str, commit: str, work: Path, out: Path,
                              options: list[str]):
        infra.download_single_commit(self.ctx, repo, commit, work)
        # The GTK installer restarts the panel, which the panel module handles.
        script = work / "install.sh"
        text = script.read_text(encoding="utf-8")
        script.write_text(text.replace("xfce4-panel -r", ":"), encoding="utf-8")
        self.ctx.run(["bash", script, "-d", out, *options], cwd=work, track=False)

    def download_and_unpack(self, url: str, sha256: str, work: Path, out: Path):
        archive = work / "cursor.tar.xz"
        self.ctx.run(["curl", "-fsSL", "-o", archive, url], track=False)
        actual = hashlib.sha256(archive.read_bytes()).hexdigest()
        if actual != sha256:
            raise infra.SetupError(f"{url}: checksum mismatch (got {actual})")
        self.ctx.run(["tar", "-xJf", archive, "-C", out], track=False)

    # -- after a rebuild -------------------------------------------------------------
    def reload_window_borders(self, name: str):
        """xfwm4 only rereads a theme when its name changes: switch away and back."""
        if self.ctx.dry_run or not infra.is_xfconf_available():
            return
        if infra.read_xfconf_property(self.ctx, "xfwm4", "/general/theme") != name:
            return
        command = ["xfconf-query", "-c", "xfwm4", "-p", "/general/theme", "-s"]
        self.ctx.run([*command, "Default"], track=False)
        time.sleep(1)  # xfwm4 picks the change up asynchronously
        self.ctx.run([*command, name], track=False)
        self.ctx.notice("Window theme rebuilt; restart open GTK apps to update buttons "
                        "they draw themselves.")


def replace_folder(source: Path, target: Path) -> None:
    if target.is_symlink():
        target.unlink()
    elif target.exists():
        shutil.rmtree(target)
    shutil.move(source, target)
