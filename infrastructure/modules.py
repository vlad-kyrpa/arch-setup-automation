"""Modules: everything about one app or topic in one folder.

    modules/<group>/<name>/config.yaml   what to install and configure (see module_config.py)
    modules/<group>/<name>/module.py     optional code, defines ``class Module(infra.Module)``
    modules/<group>/<name>/...           helpers (``from .utils import x``), templates, assets
"""

import importlib.util
import logging
import sys
from functools import partial
from pathlib import Path
from typing import Callable

from .context import Context
from .desktop_entries import apply_autostart_entries
from .errors import ConfigError, SkipStep
from .files import write_file_if_changed
from .logger import log
from .module_config import ModuleConfig
from .packages import read_installed_packages
from .templates import load_global_palette, render_template
from .xfconf import set_xfconf_property, skip_step_unless_xfconf_available

Step = tuple[str, Callable[[], None]]  # name in the summary, function to run


class Module:
    """Base class for modules/<group>/<name>/module.py.

    Class attributes:
        steps: names of the methods to run, in order. Each is a separate step
            in the summary, and one failing does not stop the others.
        requires: packages every step needs. They must be in this module's own
            config.yaml (and, outside dry-run, installed), otherwise the steps
            are skipped. For a single step call
            ``self.skip_step_unless_packages_installed(...)`` instead.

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
        change things only through Context/infrastructure functions, so that
        dry-run and change tracking keep working."""
        raise NotImplementedError

    def skip_step_unless_packages_installed(self, *packages: str) -> None:
        not_listed = [name for name in packages if name not in self.packages]
        if not_listed:
            raise SkipStep("required package(s) not in the module's config.yaml: "
                           f"{', '.join(not_listed)}")
        if self.dry_run:
            return
        not_installed = [name for name in packages
                         if name not in read_installed_packages(self.ctx)]
        if not_installed:
            raise SkipStep(f"required package(s) not installed: {', '.join(not_installed)}")

    def write_file_from_palette_template(self, template: str, target) -> bool:
        """Write ``target`` from a template in this module, filled with the
        colors of the global palette (see templates.py)."""
        content = render_template(self.dir / template, load_global_palette(self.ctx))
        return write_file_if_changed(self.ctx, target, content, mode=0o644)


# -- loading module.py -------------------------------------------------------------
def load_module_class(config: ModuleConfig) -> type[Module]:
    path = config.dir / "module.py"
    import_name = "arch_setup_module_" + config.name.replace("-", "_")
    if import_name not in sys.modules:
        _import_as_package(import_name, path)
    cls = getattr(sys.modules[import_name], "Module", None)
    if not (isinstance(cls, type) and issubclass(cls, Module)):
        raise ConfigError(f"{path} must define 'class Module(infrastructure.Module)'")
    return cls


def _import_as_package(import_name: str, path: Path) -> None:
    """As a package, so module.py can import its siblings with ``from .utils import ...``."""
    spec = importlib.util.spec_from_file_location(
        import_name, path, submodule_search_locations=[str(path.parent)])
    if spec is None or spec.loader is None:
        raise ConfigError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[import_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[import_name]
        raise


# -- steps -------------------------------------------------------------------------
def list_module_steps(ctx: Context, config: ModuleConfig) -> list[Step]:
    """The steps of module.py, then the module's ``autostart:`` and ``xfconf:`` sections."""
    steps: list[Step] = []
    if (config.dir / "module.py").is_file():
        steps += _list_code_steps(ctx, config)
    if config.autostart:
        steps.append((f"{config.name}: autostart", partial(apply_autostart_entries, ctx, config)))
    if config.xfconf:
        steps.append((f"{config.name}: xfconf", partial(_apply_xfconf_section, ctx, config)))
    return steps


def _list_code_steps(ctx: Context, config: ModuleConfig) -> list[Step]:
    try:
        cls = load_module_class(config)
    except Exception as error:  # a broken module fails its own step, not the run
        return [(config.name, partial(_raise, error))]
    return [(_get_step_name(config, method), partial(_run_code_step, ctx, config, cls, method))
            for method in cls.steps]


def _get_step_name(config: ModuleConfig, method: str) -> str:
    return config.name if method == "apply" else f"{config.name}: {method.replace('_', ' ')}"


def _run_code_step(ctx: Context, config: ModuleConfig, cls: type[Module], method: str) -> None:
    module = cls(ctx, config)
    module.skip_step_unless_packages_installed(*cls.requires)
    getattr(module, method)()


def _apply_xfconf_section(ctx: Context, config: ModuleConfig) -> None:
    skip_step_unless_xfconf_available()
    for entry in config.xfconf:
        set_xfconf_property(ctx, entry["channel"], entry["property"], entry["value"],
                            entry.get("type"))


def _raise(error: Exception) -> None:
    raise error
