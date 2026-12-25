"""Neovim / LazyVim configuration from a git repository.

No ``repository`` (or an empty one) means the default LazyVim setup: the
official starter, copied once and detached from git. With a repository, the
mode is chosen with ``track``:

track: true   (default) your own config repo. It is cloned *with* its git history into
              ``path``, so you can edit, commit and push from ~/.config/nvim.
              Every run (unless --no-update) pulls new commits with a
              fast-forward; local changes or unpushed commits are never
              touched, you get a note under "Next steps" instead.
track: false  use the repository as a template: cloned once into an empty
              ``path`` and detached from git (.git removed), then left alone.

After a clone or pull the plugins are installed headlessly: pinned versions
from lazy-lock.json when the repo has one, otherwise the latest.

An existing config at ``path`` that came from somewhere else is not replaced
unless ``replace_existing: true``; it is then moved to a timestamped backup.

    options:
      repository: https://github.com/<you>/nvim-config   # public: no auth needed to fetch
      branch: main                                     # default: the repo's default branch
      track: true
      push_url: git@github.com:<you>/nvim-config.git    # optional: push over SSH
      path: ~/.config/nvim                              # default
      replace_existing: false                           # default
      sync_plugins: true                                # default
"""

import re
import shutil
from pathlib import Path

import infrastructure as infra
from infrastructure.files import backup_path

STARTER = "https://github.com/LazyVim/starter"
DEFAULT_PATH = "~/.config/nvim"
LAZY = "lua/config/lazy.lua"


def normalize_url(url: str) -> str:
    """'git@github.com:u/r.git', 'https://github.com/u/r/' -> 'github.com/u/r'."""
    url = url.strip().rstrip("/")
    url = re.sub(r"\.git$", "", url)
    url = re.sub(r"^[a-z+]+://", "", url)   # scheme
    url = re.sub(r"^[^@/]+@", "", url)      # user / token
    return url.replace(":", "/", 1)         # scp-style host:path


class Module(infra.Module):
    steps = ("config", "colors")
    requires = ("neovim", "git")

    @property
    def path(self) -> Path:
        return infra.expand_path(self.options.get("path", DEFAULT_PATH))

    def colors(self):
        """Colors from the global palette (mini.base16), as a LazyVim plugin spec."""
        # Don't create a half config that would make the config step refuse
        # the folder later.
        if not self.dry_run and not (self.path / LAZY).exists():
            raise infra.Skip(f"{self.path / LAZY} does not exist yet")
        self.render("templates/colorscheme.lua", self.path / "lua/plugins/colorscheme.lua")

    def config(self):
        # No (or an empty) repository: default LazyVim setup from the starter,
        # detached from git, whatever `track` says.
        own_repo = (self.options.get("repository") or "").strip()
        self.repository = own_repo or STARTER
        self.branch = self.options.get("branch") if own_repo else None
        self.track = bool(own_repo) and bool(self.options.get("track", True))

        if not self.path.exists() or not any(self.path.iterdir()):
            self.clone()
            return

        origin = self.origin()
        if origin and normalize_url(origin) == normalize_url(self.repository):
            if self.track:
                self.set_push_url()
                if self.ctx.update:
                    self.pull()
            return
        if not self.track and origin is None and (self.path / LAZY).is_file():
            return  # the starter was installed earlier and detached from git

        found = f"origin {origin}" if origin else "not from this repository"
        if not self.options.get("replace_existing", False):
            raise infra.Skip(f"{self.path} holds a different config ({found}); move it away "
                             "or set replace_existing: true to back it up and replace it")
        backup = backup_path(self.path)
        self.ctx.change(f"move existing {self.path} to {backup.name}")
        if not self.dry_run:
            self.path.rename(backup)
        self.ctx.notice(f"Your previous Neovim config was moved to {backup}.")
        self.clone()

    # -- git -------------------------------------------------------------------
    def git(self, *args) -> list[str]:
        return ["git", "-C", str(self.path), *args]

    def origin(self) -> str | None:
        if not (self.path / ".git").exists():
            return None
        result = self.ctx.query(self.git("remote", "get-url", "origin"))
        return result.stdout.strip() if result.returncode == 0 else None

    def clone(self) -> None:
        cmd = ["git", "clone"]
        if self.branch:
            cmd += ["--branch", self.branch]
        if not self.track:
            cmd += ["--depth", "1"]
        self.ctx.run([*cmd, self.repository, str(self.path)],
                     describe=f"clone {self.repository} into {self.path}")
        if self.dry_run:
            return
        if self.track:
            self.set_push_url()
        else:
            shutil.rmtree(self.path / ".git")
        self.install_plugins()

    def set_push_url(self) -> None:
        push_url = self.options.get("push_url")
        if not push_url:
            return
        current = self.ctx.query(self.git("remote", "get-url", "--push", "origin")).stdout.strip()
        if current != push_url:
            self.ctx.run(self.git("remote", "set-url", "--push", "origin", push_url),
                         describe=f"push {self.path} to {push_url}")

    def pull(self) -> None:
        """Fast-forward to the remote branch. Never merges, rebases or
        discards anything: other situations become a notice."""
        branch = self.branch or self.ctx.query(self.git("rev-parse", "--abbrev-ref", "HEAD")).stdout.strip()
        remote = self.ctx.query(self.git("ls-remote", "origin", f"refs/heads/{branch}")).stdout.split()
        if not remote:
            self.log.warning("could not read branch '%s' from %s", branch, self.repository)
            return
        remote_sha = remote[0]
        head = self.ctx.query(self.git("rev-parse", "HEAD")).stdout.strip()
        if remote_sha == head:
            return
        if self.ctx.query(self.git("merge-base", "--is-ancestor", remote_sha, "HEAD")).returncode == 0:
            self.ctx.notice(f"{self.path} has commits that are not pushed yet; push them to {self.repository}.")
            return
        if self.ctx.query(self.git("status", "--porcelain")).stdout.strip():
            self.ctx.notice(f"{self.path} has uncommitted changes, so new commits from {self.repository} "
                            "were not pulled. Commit or stash them, then rerun.")
            return

        if self.dry_run:
            self.ctx.change(f"pull new commits from {self.repository} into {self.path}")
            return
        self.ctx.run(self.git("fetch", "origin", branch), track=False)
        if self.ctx.query(self.git("merge-base", "--is-ancestor", "HEAD", "FETCH_HEAD")).returncode != 0:
            self.ctx.notice(f"{self.path} and {self.repository} have diverged; merge or rebase by hand.")
            return
        self.ctx.run(self.git("merge", "--ff-only", "FETCH_HEAD"),
                     describe=f"pull new commits from {self.repository} into {self.path}")
        self.install_plugins()

    # -- plugins ---------------------------------------------------------------
    def install_plugins(self) -> None:
        if not self.options.get("sync_plugins", True):
            return
        # restore = exact versions from lazy-lock.json (does not rewrite the
        # lockfile, so your repo stays clean); sync = latest versions.
        command = "+Lazy! restore" if (self.path / "lazy-lock.json").is_file() else "+Lazy! sync"
        self.log.info("  installing plugins (nvim --headless \"%s\" +qa)", command)
        result = self.ctx.run(["nvim", "--headless", command, "+qa"], track=False, check=False)
        if result is not None and result.returncode != 0:
            self.ctx.notice("Neovim plugin install failed; it runs again when you start nvim.")
