"""Keep the pre-0.0.2 module names importable inside a source checkout.

Before 0.0.2 the gateway lived in top-level packages (`dataplane`, `trust`, `cli`,
`mcp_servers`, and four modules of `control`). Experiment harnesses, shell drivers and tests
still use those names, e.g. `uvicorn dataplane.proxy:app` or `python -m control.qpc_controller`.

The repository keeps small alias packages under the old names. They call `install()`, which puts
a finder at the front of `sys.meta_path` that resolves an old name to the *same module object*
as its new name, so there is one copy of each module and its state (one `app`, one scheduler).
`python -m old.name` also works: the loader hands runpy the new module's code.

The alias packages are not shipped in the wheel; this module is, but nothing in the installed
package calls it.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys

# Whole packages: old prefix -> new package.
PACKAGES = {
    "dataplane": "mcpqos.dataplane",
    "trust": "mcpqos.trust",
    "cli": "mcpqos.cli",
    "mcp_servers": "mcpqos.mcp_servers",
}
# Single modules whose old package still exists in the repository (control/ keeps research code).
MODULES = {
    "control.qpc_controller": "mcpqos.control.qpc_controller",
    "control.estimator": "mcpqos.control.estimator",
    "control.optimizer": "mcpqos.control.optimizer",
    "control.qnetwork_model": "mcpqos.control.qnetwork_model",
}


def target_of(fullname: str) -> str | None:
    """The new module name for an old one, or None if `fullname` is not an alias."""
    if fullname in MODULES:
        return MODULES[fullname]
    head, dot, rest = fullname.partition(".")
    if dot and head in PACKAGES:
        return f"{PACKAGES[head]}.{rest}"
    return None


class _AliasLoader(importlib.abc.Loader):
    def __init__(self, target: str, real_spec):
        self.target = target
        self.real_spec = real_spec
        self._real_module_spec = None

    def create_module(self, spec):
        module = importlib.import_module(self.target)
        self._real_module_spec = module.__spec__
        return module

    def exec_module(self, module) -> None:
        # The import system overwrote __spec__ with the alias spec; restore the real one so
        # importlib.reload() and introspection keep seeing the module's true name.
        if self._real_module_spec is not None:
            module.__spec__ = self._real_module_spec

    # runpy (`python -m old.name`) asks the loader for code instead of a module.
    def get_code(self, fullname):
        return self.real_spec.loader.get_code(self.real_spec.name)

    def is_package(self, fullname) -> bool:
        return self.real_spec.submodule_search_locations is not None

    def get_source(self, fullname):
        return self.real_spec.loader.get_source(self.real_spec.name)


class _AliasFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        new = target_of(fullname)
        if new is None:
            return None
        real = importlib.util.find_spec(new)
        if real is None:
            return None
        is_pkg = real.submodule_search_locations is not None
        spec = importlib.util.spec_from_loader(fullname, _AliasLoader(new, real),
                                               origin=real.origin, is_package=is_pkg)
        if is_pkg:
            spec.submodule_search_locations = list(real.submodule_search_locations)
        spec.has_location = real.has_location
        return spec


_FINDER = _AliasFinder()


def install() -> None:
    """Put the alias finder first on sys.meta_path (idempotent)."""
    if _FINDER not in sys.meta_path:
        sys.meta_path.insert(0, _FINDER)


def alias_package(old: str) -> None:
    """Make `import old` return the new package object itself (called from the alias package)."""
    install()
    sys.modules[old] = importlib.import_module(PACKAGES[old])
