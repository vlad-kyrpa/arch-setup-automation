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
from pathlib import Path

import infrastructure as infra

GTK_REPO = "https://github.com/vinceliuice/Colloid-gtk-theme.git"
ICON_REPO = "https://github.com/vinceliuice/Colloid-icon-theme.git"
CURSOR_URL = "https://github.com/ful1e5/Bibata_Cursor/releases/download/v{version}/{name}.tar.xz"
STAMP = ".arch-setup"


ACCENTS = ("purple", "pink", "red", "orange", "yellow", "green", "teal", "grey")


def suffix(value: str) -> str:
    return "" if value in ("default", "standard") else f"-{value.capitalize()}"


def parse_colloid(name: str) -> tuple[str, str, str] | None:
    """'Colloid-Orange-Dark' -> (accent, color, size) as the upstream installer
    spells them; None for a theme that isn't Colloid."""
    base, *parts = name.split("-")
    if base != "Colloid":
        return None
    accent, color, size = "default", "standard", "standard"
    for part in map(str.lower, parts):
        if part in ACCENTS:
            accent = part
        elif part in ("light", "dark"):
            color = part
        elif part == "compact":
            size = part
    if f"Colloid{suffix(accent)}{suffix(color)}{suffix(size)}" != name:
        raise infra.SetupError(f"unknown Colloid variant '{name}', expected Colloid[-Accent][-Light|-Dark][-Compact] "
                               f"with accent {', '.join(a.capitalize() for a in ACCENTS)}")
    return accent, color, size


class ThemeInstaller:
    def __init__(self, ctx: infra.Context, theme: dict, sources: dict):
        self.ctx = ctx
        self.theme = theme
        self.sources = sources

    def run(self):
        theme = self.theme
        jobs = [(self.gtk, "gtk", name) for name in dict.fromkeys((theme.get("gtk"), theme.get("xfwm4")))]
        jobs += [(self.icons, "icons", theme.get("icons")), (self.cursor, "cursor", (theme.get("cursor") or {}).get("name"))]
        # Independent downloads: one failing must not stop the others.
        errors = []
        for install, section, name in jobs:
            if not name:
                continue
            try:
                install(name, self.sources.get(section) or {})
            except KeyError as exc:
                errors.append(f"{name}: options.sources.{section} has no {exc}")
            except infra.SetupError as exc:
                errors.append(f"{name}: {exc}")
        if errors:
            raise infra.SetupError("; ".join(errors))

    def gtk(self, name: str, o: dict):
        variant = parse_colloid(name)
        if variant is None:
            return
        accent, color, size = variant
        source, tweaks = f"{GTK_REPO} {o['commit']}", ()
        buttons = o.get("buttons", "mac")
        if buttons not in ("normal", "mac"):
            raise infra.SetupError(f"buttons: expected normal or mac, got '{buttons}'")
        if buttons == "normal":
            # Not part of the theme's name, so it goes into the stamp.
            source, tweaks = f"{source} buttons=normal", ("--tweaks", "normal")
        if self.install(name, "~/.local/share/themes", source, lambda work, out: self.colloid(
                GTK_REPO, o["commit"], work, out, "-t", accent, "-c", color, "-s", size, *tweaks)):
            self.reload_borders(name)

    def reload_borders(self, name: str):
        """xfwm4 only rereads a theme when its name changes: switch away and back."""
        if self.ctx.dry_run or not (shutil.which("xfconf-query") and infra.has_desktop_session()):
            return
        query = ["xfconf-query", "-c", "xfwm4", "-p", "/general/theme"]
        if self.ctx.query(query).stdout.strip() != name:
            return
        self.ctx.run([*query, "-s", "Default"], track=False)
        time.sleep(1)  # xfwm4 picks the change up asynchronously
        self.ctx.run([*query, "-s", name], track=False)
        self.ctx.notice("Window theme rebuilt; restart open GTK apps to update buttons they draw themselves.")

    def icons(self, name: str, o: dict):
        variant = parse_colloid(name)
        if variant is None:
            return
        accent, _, size = variant
        if size != "standard":
            raise infra.SetupError("Colloid icons have no -Compact variant")
        # The installer always creates the plain, -Light and -Dark folders, and -Dark links into -Light.
        self.install(f"Colloid{suffix(accent)}-Dark", "~/.local/share/icons", f"{ICON_REPO} {o['commit']}",
                     lambda work, out: self.colloid(ICON_REPO, o["commit"], work, out, "-s", "default", "-t", accent))

    def cursor(self, name: str, o: dict):
        if not name.startswith("Bibata-"):
            return
        url = CURSOR_URL.format(name=name, version=o["version"])
        sha256 = (o.get("sha256") or {}).get(name)
        if not sha256:
            raise infra.SetupError(f"add the checksum of {url} to options.sources.cursor.sha256")
        self.install(name, "~/.icons", f"{url} {sha256}", lambda work, out: self.download(url, sha256, work, out))

    def install(self, name: str, dest: str, source: str, build) -> bool:
        """Build into a temporary directory, then swap the result into
        ``dest``, so an interrupted run never leaves half a theme behind.
        Returns whether anything was (or would be) installed."""
        target = infra.expand_path(dest)
        stamp = target / name / STAMP
        if stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == source:
            return False
        self.ctx.change(f"install {name} into {target}")
        if self.ctx.dry_run:
            return True
        with tempfile.TemporaryDirectory(prefix="arch-setup-theme-") as temp:
            work, out = Path(temp) / "work", Path(temp) / "out"
            work.mkdir()
            out.mkdir()
            build(work, out)
            if not (out / name).is_dir():
                raise infra.SetupError(f"the upstream installer did not create {name}")
            (out / name / STAMP).write_text(source + "\n", encoding="utf-8")
            target.mkdir(parents=True, exist_ok=True)
            # The stamped folder goes last: it marks the whole set as complete.
            for folder in sorted(out.iterdir(), key=lambda p: p.name == name):
                old = target / folder.name
                if old.is_symlink():
                    old.unlink()
                elif old.exists():
                    shutil.rmtree(old)
                shutil.move(folder, old)
        return True

    def colloid(self, repo: str, commit: str, work: Path, out: Path, *args: str):
        self.ctx.run(["git", "init", "-q", work], track=False)
        self.ctx.run(["git", "-C", work, "fetch", "-q", "--depth", "1", repo, commit], track=False)
        self.ctx.run(["git", "-C", work, "checkout", "-q", "FETCH_HEAD"], track=False)
        # The GTK installer restarts the panel, which the panel module handles.
        script = work / "install.sh"
        script.write_text(script.read_text(encoding="utf-8").replace("xfce4-panel -r", ":"), encoding="utf-8")
        self.ctx.run(["bash", script, "-d", out, *args], cwd=work, track=False)

    def download(self, url: str, sha256: str, work: Path, out: Path):
        archive = work / "cursor.tar.xz"
        self.ctx.run(["curl", "-fsSL", "-o", archive, url], track=False)
        actual = hashlib.sha256(archive.read_bytes()).hexdigest()
        if actual != sha256:
            raise infra.SetupError(f"{url}: checksum mismatch (got {actual})")
        self.ctx.run(["tar", "-xJf", archive, "-C", out], track=False)
