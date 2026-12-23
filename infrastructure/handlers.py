"""Module handlers: per-package / per-stage configuration code.

A handler is a Python file under ``modules/<module>/<name>.py`` (or any .py
file given by path, a "preset") that defines a class named ``Handler``
derived from ``infrastructure.Handler``. config.yaml references it from a
group's ``handlers:`` list; files that are not referenced never run.
"""

import importlib.util
import logging
import sys
from pathlib import Path

from .config import HandlerSpec
from .context import Context, Status
from .errors import ConfigError, Skip
from .logger import log
from .packages import installed_packages
from .paths import MODULES_DIR, REPO_DIR, expand_path


class Handler:
    """Base class for module handlers.

    Class attributes:
        requires: packages that must be listed in an enabled group of
            config.yaml (and, outside dry-run, installed) for this handler to
            run. Otherwise it is skipped. config.yaml may override it.
        description: one line shown by ``--list``.

    Available on the instance:
        self.ctx      the run Context (dry_run flag, config, run/query)
        self.options  the ``options:`` mapping from config.yaml
        self.dir      the handler's directory, for bundled config files
        self.log      a logger named after the handler
    """

    requires: tuple[str, ...] = ()
    description: str = ""

    def __init__(self, ctx: Context, spec: HandlerSpec, directory: Path):
        self.ctx = ctx
        self.spec = spec
        self.options: dict = spec.options
        self.dir = directory
        self.log: logging.Logger = log.getChild(spec.ref)

    @property
    def dry_run(self) -> bool:
        return self.ctx.dry_run

    def check(self) -> bool | None:
        """Optional fast path: return True if everything is already in place
        (apply() is then not called), False if not, None if unknown."""
        return None

    def apply(self) -> None:
        """Bring the system to the desired state. Must be idempotent and must
        change things only through Context/infrastructure helpers, so that
        dry-run and change tracking keep working."""
        raise NotImplementedError


def resolve_handler_path(ref: str) -> Path:
    """'module/name' -> modules/module/name.py; 'module' -> modules/module/module.py;
    anything ending in .py -> that file (relative to the repository)."""
    if ref.endswith(".py"):
        path = expand_path(ref)
        return path if path.is_absolute() else REPO_DIR / path
    module, _, name = ref.partition("/")
    return MODULES_DIR / module / f"{name or module}.py"


def load_handler_class(path: Path) -> type[Handler]:
    try:
        rel = path.resolve().relative_to(REPO_DIR)
    except ValueError:
        rel = Path(path.name)
    module_name = "arch_setup_handlers." + "_".join(rel.with_suffix("").parts).replace("-", "_")
    if module_name in sys.modules:
        module = sys.modules[module_name]
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ConfigError(f"cannot load handler {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
    cls = getattr(module, "Handler", None)
    if not (isinstance(cls, type) and issubclass(cls, Handler)):
        raise ConfigError(f"{path} must define 'class Handler(infrastructure.Handler)'")
    return cls


def handler_status(spec: HandlerSpec) -> str:
    """'implemented' or 'missing', for --list and preflight."""
    return "implemented" if resolve_handler_path(spec.ref).is_file() else Status.MISSING


def run_handler(ctx: Context, spec: HandlerSpec) -> str | None:
    path = resolve_handler_path(spec.ref)
    if not path.is_file():
        raise Skip(f"not implemented yet: create {path.relative_to(REPO_DIR) if path.is_relative_to(REPO_DIR) else path}",
                   status=Status.MISSING)
    cls = load_handler_class(path)

    requires = spec.requires if spec.requires is not None else list(cls.requires)
    not_configured = [p for p in requires if p not in ctx.config.desired_packages()]
    if not_configured:
        raise Skip(f"required package(s) not in config: {', '.join(not_configured)}")
    if not ctx.dry_run:
        not_installed = [p for p in requires if p not in installed_packages(ctx)]
        if not_installed:
            raise Skip(f"required package(s) not installed: {', '.join(not_installed)}")

    handler = cls(ctx, spec, path.parent)
    if handler.check() is True:
        return "already applied"
    handler.apply()
    return None
