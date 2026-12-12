"""Driver registry: one module per instrument, loaded by name.

A new instrument is a module in this package exposing ``DRIVER`` (a subclass of
``Instrument``: ``ScpiDevice`` for a SCPI instrument, a plain ``Instrument`` for one
with its own framing). The inventory selects it by module name; no central list has
to be edited.
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

from base import Instrument

__all__ = ["available_drivers", "load_driver"]

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


def load_driver(name: str) -> type[Instrument]:
    """Import ``drivers.<name>`` and return its ``DRIVER`` class."""
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError(f"invalid driver name {name!r}")
    try:
        module = importlib.import_module(f"drivers.{name}")
    except ModuleNotFoundError as exc:
        if exc.name == f"drivers.{name}":
            raise ValueError(f"driver {name!r} is not installed") from exc
        raise
    driver = getattr(module, "DRIVER", None)
    if not isinstance(driver, type) or not issubclass(driver, Instrument):
        raise TypeError(
            f"driver {name!r} must expose DRIVER as a subclass of Instrument"
        )
    return driver


def available_drivers() -> list[str]:
    """Names of modules in this package (for diagnostics)."""
    return sorted(
        path.stem
        for path in Path(__file__).parent.glob("*.py")
        if path.stem != "__init__" and not path.stem.startswith("_")
    )
