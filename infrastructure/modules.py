"""Modules: everything about one app or topic in one folder.

    modules/<group>/<name>/config.yaml   what to install and configure (see config.py)
    modules/<group>/<name>/module.py     optional code, defines ``class Module(infra.Module)``
    modules/<group>/<name>/...           helpers (``from .utils import x``), templates, assets
"""

import importlib.util
import logging
import sys
from functools import partial
from pathlib import Path
from typing import Callable

from .config import ModuleConfig
from .context import Context
from .desktop import apply_autostart, apply_xfconf
from .errors import ConfigError, Skip
from .logger import log
from .packages import installed_packages
from .theme import render_template


class Module:
    """Base class for modules/<group>/<name>/module.py.

    Class attributes:
        steps: names of the methods to run, in order. Each is a separate step
            in the summary, and one failing does not stop the others.
        requires: packages every step needs. They must be in this module's own
            config.yaml (and, outside dry-run, installed), otherwise the steps
            are skipped. For a single step call ``self.require(...)`` instead.

    Available on the instance:
        self.ctx      the run Context (dry_run flag, run/query)
        self.options  the ``options:`` mapping from the module's config.yaml
        self.theme    the global ``theme:`` section
        self.dir      the module's folder, for bundled files
        self.log      a logger named after the module
    """

    steps: tuple[str, ...] = ("apply",)
    requires: tuple[str, ...] = ()

    def __init__(self, ctx: Context, config: ModuleConfig):
        self.ctx = ctx
        self.packages: set[str] = {*config.packages, *config.aur}
        self.options: dict = config.options
        self.theme: dict = ctx.config.theme
        self.dir: Path = config.dir
        self.log: logging.Logger = log.getChild(config.name)

    @property
    def dry_run(self) -> bool:
        return self.ctx.dry_run

    def apply(self) -> None:
        """Bring the system to the desired state. Must be idempotent and must
        change things only through Context/infrastructure helpers, so that
        dry-run and change tracking keep working."""
        raise NotImplementedError

    def require(self, *packages: str) -> None:
        """Skip the current step unless these packages are available."""
        not_configured = [p for p in packages if p not in self.packages]
        if not_configured:
            raise Skip(f"required package(s) not in the module's config.yaml: {', '.join(not_configured)}")
        if not self.dry_run:
            not_installed = [p for p in packages if p not in installed_packages(self.ctx)]
            if not_installed:
                raise Skip(f"required package(s) not installed: {', '.join(not_installed)}")

    def render(self, template: str, target) -> bool:
        """Write ``target`` from a template in this module, filled with the
        colors of the global palette (see theme.py)."""
        return render_template(self.ctx, self.dir / template, target)


def load_module_class(config: ModuleConfig) -> type[Module]:
    """Import modules/<group>/<name>/module.py as a package, so that it can import
    its siblings with ``from .utils import ...``."""
    path = config.dir / "module.py"
    import_name = "arch_setup_module_" + config.name.replace("-", "_")
    if import_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(import_name, path, submodule_search_locations=[str(config.dir)])
        if spec is None or spec.loader is None:
            raise ConfigError(f"cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[import_name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del sys.modules[import_name]
            raise
    cls = getattr(sys.modules[import_name], "Module", None)
    if not (isinstance(cls, type) and issubclass(cls, Module)):
        raise ConfigError(f"{path} must define 'class Module(infrastructure.Module)'")
    return cls


def _run_method(ctx: Context, config: ModuleConfig, cls: type[Module], method: str) -> None:
    module = cls(ctx, config)
    module.require(*cls.requires)
    getattr(module, method)()


def module_steps(ctx: Context, config: ModuleConfig) -> list[tuple[str, Callable]]:
    """[(step name, callable)]: the steps of module.py, then the module's
    ``autostart:`` and ``xfconf:`` sections."""
    steps: list[tuple[str, Callable]] = []
    if (config.dir / "module.py").is_file():
        try:
            cls = load_module_class(config)
        except Exception as error:  # a broken module fails its own step, not the run
            def fail(error=error):
                raise error
            steps.append((config.name, fail))
        else:
            for method in cls.steps:
                name = config.name if method == "apply" else f"{config.name}: {method.replace('_', ' ')}"
                steps.append((name, partial(_run_method, ctx, config, cls, method)))
    if config.autostart:
        steps.append((f"{config.name}: autostart", partial(apply_autostart, ctx, config)))
    if config.xfconf:
        steps.append((f"{config.name}: xfconf", partial(apply_xfconf, ctx, config)))
    return steps
