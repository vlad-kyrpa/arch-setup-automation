"""Install only the theme variants in use, into your home directory.

The AUR packages for Colloid build every color scheme, accent and size (over
300 GTK themes, 30+ minutes). This runs the upstream installers for a single
variant instead, and downloads one prebuilt Bibata cursor.

    handlers:
      - ref: appearance/theme-files
        requires: [git, sassc]
        options:
          gtk:                      # -> ~/.local/share/themes/Colloid[-Accent][-Color][-Compact]
            accent: orange          # default purple pink red orange yellow green teal grey
            color: dark             # standard (follows light/dark) | light | dark
            size: standard          # standard | compact
            buttons: normal         # window buttons: normal (icons) | mac (colored dots)
            commit: <sha>           # pinned upstream version
          icons:                    # -> ~/.local/share/icons/Colloid[-Accent]{,-Light,-Dark}
            accent: orange
            commit: <sha>
          cursor:                   # -> ~/.icons/<name>
            name: Bibata-Modern-Classic
            version: 2.0.7
            sha256: <sha256 of <name>.tar.xz>

Leave out a section to skip it. Each installed theme holds a stamp file with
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


def suffix(value: str) -> str:
    return "" if value in ("default", "standard") else f"-{value.capitalize()}"


class Handler(infra.Handler):
    description = "install single Colloid / Bibata theme variants"
    requires = ("git", "sassc")

    def apply(self):
        # Independent downloads: one failing must not stop the others.
        errors = []
        for section, install in (("gtk", self.gtk), ("icons", self.icons), ("cursor", self.cursor)):
            options = self.options.get(section)
            if not options:
                continue
            try:
                install(options)
            except KeyError as exc:
                errors.append(f"{section}: missing option {exc}")
            except infra.SetupError as exc:
                errors.append(f"{section}: {exc}")
        if errors:
            raise infra.SetupError("; ".join(errors))

    def gtk(self, o: dict):
        accent, color, size = o.get("accent", "default"), o.get("color", "dark"), o.get("size", "standard")
        name = f"Colloid{suffix(accent)}{suffix(color)}{suffix(size)}"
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
        if self.dry_run or not (shutil.which("xfconf-query") and infra.has_desktop_session()):
            return
        query = ["xfconf-query", "-c", "xfwm4", "-p", "/general/theme"]
        if self.ctx.query(query).stdout.strip() != name:
            return
        self.ctx.run([*query, "-s", "Default"], track=False)
        time.sleep(1)  # xfwm4 picks the change up asynchronously
        self.ctx.run([*query, "-s", name], track=False)
        self.ctx.notice("Window theme rebuilt; restart open GTK apps to update buttons they draw themselves.")

    def icons(self, o: dict):
        accent = o.get("accent", "default")
        # The -Dark theme links into -Light, so the installer's three folders stay together.
        self.install(f"Colloid{suffix(accent)}-Dark", "~/.local/share/icons", f"{ICON_REPO} {o['commit']}",
                     lambda work, out: self.colloid(ICON_REPO, o["commit"], work, out, "-s", "default", "-t", accent))

    def cursor(self, o: dict):
        name, url = o["name"], CURSOR_URL.format(**o)
        self.install(name, "~/.icons", f"{url} {o['sha256']}",
                     lambda work, out: self.download(url, o["sha256"], work, out))

    def install(self, name: str, dest: str, source: str, build) -> bool:
        """Build into a temporary directory, then swap the result into
        ``dest``, so an interrupted run never leaves half a theme behind.
        Returns whether anything was (or would be) installed."""
        target = infra.expand_path(dest)
        stamp = target / name / STAMP
        if stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == source:
            return False
        self.ctx.change(f"install {name} into {target}")
        if self.dry_run:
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
        # The GTK installer restarts the panel, which appearance/xfce-panel handles.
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
