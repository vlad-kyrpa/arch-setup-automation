"""Git repositories: cloning, inspecting and fast-forwarding them."""

import re
from pathlib import Path

from .context import Context


def is_same_repository_url(first: str, second: str) -> bool:
    """True for the SSH and HTTPS spellings of the same repository."""
    return _normalize_repository_url(first) == _normalize_repository_url(second)


def _normalize_repository_url(url: str) -> str:
    """'git@github.com:u/r.git', 'https://github.com/u/r/' -> 'github.com/u/r'."""
    url = url.strip().rstrip("/")
    url = re.sub(r"\.git$", "", url)
    url = re.sub(r"^[a-z+]+://", "", url)   # scheme
    url = re.sub(r"^[^@/]+@", "", url)      # user / token
    return url.replace(":", "/", 1)         # scp-style host:path


def clone_repository(ctx: Context, url: str, path: Path, *, branch: str | None = None,
                     latest_commit_only: bool = False) -> None:
    options = []
    if branch:
        options += ["--branch", branch]
    if latest_commit_only:
        options += ["--depth", "1"]
    ctx.run(["git", "clone", *options, url, path], describe=f"clone {url} into {path}")


def download_single_commit(ctx: Context, url: str, commit: str, path: Path) -> None:
    """Check out exactly ``commit`` into ``path``, without any history."""
    ctx.run(["git", "init", "-q", path], track=False)
    ctx.run(["git", "-C", path, "fetch", "-q", "--depth", "1", url, commit], track=False)
    ctx.run(["git", "-C", path, "checkout", "-q", "FETCH_HEAD"], track=False)


class GitRepository:
    """An existing clone at ``path``."""

    def __init__(self, ctx: Context, path: Path):
        self.ctx = ctx
        self.path = path

    def _command(self, *args: str) -> list[str]:
        return ["git", "-C", str(self.path), *args]

    def _read(self, *args: str) -> str:
        return self.ctx.query(self._command(*args)).stdout.strip()

    # -- inspecting ------------------------------------------------------------------
    def read_origin_url(self) -> str | None:
        """None when the folder is not a git repository or has no origin."""
        if not (self.path / ".git").exists():
            return None
        result = self.ctx.query(self._command("remote", "get-url", "origin"))
        return result.stdout.strip() if result.returncode == 0 else None

    def read_current_branch(self) -> str:
        return self._read("rev-parse", "--abbrev-ref", "HEAD")

    def read_current_commit(self) -> str:
        return self._read("rev-parse", "HEAD")

    def read_newest_commit_on_origin(self, branch: str) -> str | None:
        output = self._read("ls-remote", "origin", f"refs/heads/{branch}").split()
        return output[0] if output else None

    def has_uncommitted_changes(self) -> bool:
        return bool(self._read("status", "--porcelain"))

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        command = self._command("merge-base", "--is-ancestor", ancestor, descendant)
        return self.ctx.query(command).returncode == 0

    # -- changing --------------------------------------------------------------------
    def set_push_url_if_different(self, push_url: str) -> None:
        if self._read("remote", "get-url", "--push", "origin") != push_url:
            self.ctx.run(self._command("remote", "set-url", "--push", "origin", push_url),
                         describe=f"push {self.path} to {push_url}")

    def fetch_branch_from_origin(self, branch: str) -> None:
        """The fetched commit is available as FETCH_HEAD."""
        self.ctx.run(self._command("fetch", "origin", branch), track=False)

    def fast_forward_to_fetched_commit(self, describe: str) -> None:
        self.ctx.run(self._command("merge", "--ff-only", "FETCH_HEAD"), describe=describe)
