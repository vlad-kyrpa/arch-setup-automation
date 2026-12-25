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

import shutil
from pathlib import Path

import infrastructure as infra

STARTER = "https://github.com/LazyVim/starter"
DEFAULT_PATH = "~/.config/nvim"
LAZYVIM_MARKER = "lua/config/lazy.lua"


class Module(infra.Module):
    steps = ("config", "colors")
    requires = ("neovim", "git")

    # -- options -------------------------------------------------------------------
    @property
    def path(self) -> Path:
        return infra.expand_path(self.options.get("path", DEFAULT_PATH))

    @property
    def own_repository(self) -> str:
        return (self.options.get("repository") or "").strip()

    @property
    def repository(self) -> str:
        return self.own_repository or STARTER

    @property
    def branch(self) -> str | None:
        return self.options.get("branch") if self.own_repository else None

    @property
    def keeps_git_history(self) -> bool:
        """The starter is always detached from git, whatever ``track`` says."""
        return bool(self.own_repository) and bool(self.options.get("track", True))

    # -- steps ---------------------------------------------------------------------
    def config(self):
        if is_missing_or_empty(self.path):
            self.clone_config()
        elif self.is_cloned_from_repository():
            if self.keeps_git_history:
                self.update_clone()
        elif not self.is_detached_starter():
            self.replace_foreign_config()

    def colors(self):
        """Colors from the global palette (mini.base16), as a LazyVim plugin spec."""
        # Don't create a half config that would make the config step refuse the folder later.
        marker = self.path / LAZYVIM_MARKER
        if not self.dry_run and not marker.exists():
            raise infra.SkipStep(f"{marker} does not exist yet")
        self.write_file_from_palette_template("templates/colorscheme.lua",
                                              self.path / "lua/plugins/colorscheme.lua")

    # -- what is at `path` now -------------------------------------------------------
    @property
    def clone(self) -> infra.GitRepository:
        return infra.GitRepository(self.ctx, self.path)

    def is_cloned_from_repository(self) -> bool:
        origin = self.clone.read_origin_url()
        return bool(origin) and infra.is_same_repository_url(origin, self.repository)

    def is_detached_starter(self) -> bool:
        """The starter was installed earlier and detached from git."""
        return (not self.keeps_git_history and self.clone.read_origin_url() is None
                and (self.path / LAZYVIM_MARKER).is_file())

    # -- installing ----------------------------------------------------------------
    def clone_config(self):
        infra.clone_repository(self.ctx, self.repository, self.path, branch=self.branch,
                               latest_commit_only=not self.keeps_git_history)
        if self.dry_run:
            return
        if self.keeps_git_history:
            self.set_push_url()
        else:
            shutil.rmtree(self.path / ".git")
        self.install_plugins()

    def replace_foreign_config(self):
        if not self.options.get("replace_existing", False):
            origin = self.clone.read_origin_url()
            found = f"origin {origin}" if origin else "not from this repository"
            raise infra.SkipStep(
                f"{self.path} holds a different config ({found}); move it away "
                "or set replace_existing: true to back it up and replace it")
        backup = infra.move_to_timestamped_backup(self.ctx, self.path)
        self.ctx.notice(f"Your previous Neovim config was moved to {backup}.")
        self.clone_config()

    def set_push_url(self):
        push_url = self.options.get("push_url")
        if push_url:
            self.clone.set_push_url_if_different(push_url)

    def install_plugins(self):
        if not self.options.get("sync_plugins", True):
            return
        # restore = exact versions from lazy-lock.json (does not rewrite the
        # lockfile, so your repo stays clean); sync = latest versions.
        has_lockfile = (self.path / "lazy-lock.json").is_file()
        command = "+Lazy! restore" if has_lockfile else "+Lazy! sync"
        self.log.info("  installing plugins (nvim --headless \"%s\" +qa)", command)
        result = self.ctx.run(["nvim", "--headless", command, "+qa"], track=False, check=False)
        if result is not None and result.returncode != 0:
            self.ctx.notice("Neovim plugin install failed; it runs again when you start nvim.")

    # -- updating ------------------------------------------------------------------
    def update_clone(self):
        self.set_push_url()
        if self.ctx.update:
            self.pull_new_commits()

    def pull_new_commits(self):
        """Fast-forward to the remote branch. Never merges, rebases or
        discards anything: other situations become a notice."""
        clone = self.clone
        branch = self.branch or clone.read_current_branch()
        newest_commit = clone.read_newest_commit_on_origin(branch)
        if newest_commit is None:
            self.log.warning("could not read branch '%s' from %s", branch, self.repository)
            return
        if newest_commit == clone.read_current_commit():
            return
        if clone.is_ancestor(newest_commit, "HEAD"):
            self.ctx.notice(f"{self.path} has commits that are not pushed yet; "
                            f"push them to {self.repository}.")
            return
        if clone.has_uncommitted_changes():
            self.ctx.notice(f"{self.path} has uncommitted changes, so new commits from "
                            f"{self.repository} were not pulled. "
                            "Commit or stash them, then rerun.")
            return
        self.fast_forward(branch)

    def fast_forward(self, branch: str):
        description = f"pull new commits from {self.repository} into {self.path}"
        if self.dry_run:
            self.ctx.record_change(description)
            return
        clone = self.clone
        clone.fetch_branch_from_origin(branch)
        if not clone.is_ancestor("HEAD", "FETCH_HEAD"):
            self.ctx.notice(f"{self.path} and {self.repository} have diverged; "
                            "merge or rebase by hand.")
            return
        clone.fast_forward_to_fetched_commit(describe=description)
        self.install_plugins()


def is_missing_or_empty(path: Path) -> bool:
    return not path.exists() or not any(path.iterdir())
