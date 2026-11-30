"""Packing algorithms. Each is one module here that exposes

    run(engine: plateful.pack.Engine, *, time_budget: float, rng: random.Random) -> layout

and a one-line docstring saying what it does. Modules are found by name: adding a file is all it takes.
`pack` checks whatever an algorithm returns in exact geometry, so an algorithm cannot ship an invalid layout."""

import importlib
import pkgutil


def names() -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(__path__) if not m.name.startswith("_"))


def get(name: str):
    # callers check name against names(), this package's own modules
    # nosemgrep: python.lang.security.audit.non-literal-import.non-literal-import
    return importlib.import_module(f"{__name__}.{name}")


def describe(name: str) -> str:
    """The first line of the algorithm's docstring."""
    return (get(name).__doc__ or "").strip().splitlines()[0]
