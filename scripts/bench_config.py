"""Load the bench inventory from a JSON file.

The driver code does not know which instrument sits at which address, and it does not
know which instruments make up a particular bench.  Both live in
``config/instruments.json``: the ``instruments`` section is the machine inventory, the
``bench`` section describes this physical bench - its name, the equipment that has no
driver (multimeter, probes, adapters) and notes about how it is wired.  A second bench
is then a second copy of the file, without touching the Python modules.

Shape::

    {
      "bench": {
        "name": "Стенд разработки",
        "description": "optional",
        "updated": "2026-12-08",
        "equipment": [
          {"role": "dmm", "model": "APPA 109N", "notes": "optional", "channel": 2}
        ],
        "notes": ["optional"]
      },
      "defaults": {"psu": "dp832", "load": "dl3031a"},
      "instruments": {
        "dp832": {
          "driver": "dp800",
          "model": "DP832",
          "resource": "TCPIP0::192.168.1.90::5555::SOCKET",
          "timeout": 3.0,
          "role": "optional, what this instrument does on this bench",
          "firmware": "optional",
          "serial": "optional",
          "description": "optional"
        }
      }
    }

``driver`` names a module in ``scripts/drivers``; ``resource`` is any PyVISA resource string
(raw socket, VXI-11, USB, serial).  ``timeout`` is in seconds.  ``options`` lists installed
features when the instrument does not report them reliably (e.g. MSO5000 AWG/PLA2216).
``bench`` and every field inside it are optional: a minimal inventory without a bench
description still loads.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

__all__ = [
    "BenchConfig",
    "BenchInfo",
    "EquipmentItem",
    "InstrumentConfig",
    "default_config_path",
    "load_bench_config",
]

DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config" / "instruments.json"


@dataclass(frozen=True, slots=True)
class InstrumentConfig:
    """One instrument from the inventory."""

    name: str
    driver: str
    model: str
    resource: str
    timeout: float = 3.0
    description: str = ""
    options: tuple[str, ...] = ()
    role: str = ""
    firmware: str = ""
    serial: str = ""


@dataclass(frozen=True, slots=True)
class EquipmentItem:
    """Equipment on the bench that has no driver: a meter, a probe, an adapter, a standard."""

    role: str
    model: str
    notes: str = ""
    resource: str = ""
    channel: int | None = None
    values: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BenchInfo:
    """What this particular bench consists of."""

    name: str = ""
    description: str = ""
    updated: str = ""
    equipment: tuple[EquipmentItem, ...] = ()
    notes: tuple[str, ...] = field(default=())

    def describe(self) -> str:
        """One line for logs and `list`: name plus the drivers and the extra equipment."""
        parts = [self.name or "unnamed bench"]
        if self.equipment:
            parts.append(", ".join(item.model for item in self.equipment))
        return " | ".join(parts)


@dataclass(frozen=True, slots=True)
class BenchConfig:
    """The whole bench: instruments, the bench description and the role defaults."""

    instruments: Mapping[str, InstrumentConfig]
    defaults: Mapping[str, str]
    source: Path
    bench: BenchInfo = field(default_factory=BenchInfo)

    def instrument(self, name: str) -> InstrumentConfig:
        """Return one instrument by name, with a helpful error."""
        try:
            return self.instruments[name]
        except KeyError as exc:
            available = ", ".join(sorted(self.instruments)) or "none"
            raise ValueError(
                f"instrument {name!r} is not configured; available: {available}"
            ) from exc

    def default_for(self, role: str) -> str:
        """Return the instrument name configured for a role."""
        try:
            return self.defaults[role]
        except KeyError as exc:
            raise ValueError(
                f"no default instrument for role {role!r}; "
                f"configured defaults: {sorted(self.defaults)}"
            ) from exc


def default_config_path() -> Path:
    """The inventory next to this skill."""
    return DEFAULT_CONFIG


def load_bench_config(path: str | Path | None = None) -> BenchConfig:
    """Read and validate the bench inventory."""
    source = Path(path) if path is not None else default_config_path()
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"bench config not found: {source}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON in {source}: {exc}") from exc
    if not isinstance(raw, dict):
        raise TypeError(f"{source}: top level must be an object")

    raw_instruments = raw.get("instruments")
    if not isinstance(raw_instruments, dict) or not raw_instruments:
        raise ValueError(f"{source}: 'instruments' must be a non-empty object")

    instruments: dict[str, InstrumentConfig] = {}
    for name, entry in raw_instruments.items():
        if not isinstance(name, str) or not name:
            raise ValueError(f"{source}: instrument name must be a non-empty string")
        if not isinstance(entry, dict):
            raise TypeError(f"{source}: instrument {name!r} must be an object")
        driver = entry.get("driver")
        model = entry.get("model")
        resource = entry.get("resource")
        timeout = entry.get("timeout", 3.0)
        description = entry.get("description", "")
        raw_options = entry.get("options", [])
        if not isinstance(driver, str):
            raise TypeError(f"{source}: instrument {name!r} driver must be a string")
        if not driver:
            raise ValueError(f"{source}: instrument {name!r} needs a driver name")
        if not isinstance(model, str):
            raise TypeError(f"{source}: instrument {name!r} model must be a string")
        if not model:
            raise ValueError(f"{source}: instrument {name!r} needs a model")
        if not isinstance(resource, str) or not resource.strip():
            raise ValueError(f"{source}: instrument {name!r} needs a resource string")
        if (
            not isinstance(timeout, (int, float))
            or isinstance(timeout, bool)
            or timeout <= 0
        ):
            raise ValueError(f"{source}: instrument {name!r} timeout must be positive")
        if not isinstance(description, str):
            raise TypeError(
                f"{source}: instrument {name!r} description must be a string"
            )
        extras: dict[str, str] = {}
        for extra in ("role", "firmware", "serial"):
            value = entry.get(extra, "")
            if not isinstance(value, str):
                raise TypeError(
                    f"{source}: instrument {name!r} {extra} must be a string"
                )
            extras[extra] = value
        if not isinstance(raw_options, list):
            raise TypeError(f"{source}: instrument {name!r} options must be a list")
        options: list[str] = []
        for option in raw_options:
            if not isinstance(option, str) or not option.strip():
                raise TypeError(
                    f"{source}: instrument {name!r} options must be non-empty strings"
                )
            options.append(option.strip().upper())
        instruments[name] = InstrumentConfig(
            name=name,
            driver=driver,
            model=model,
            resource=resource.strip(),
            timeout=float(timeout),
            description=description,
            options=tuple(options),
            **extras,
        )

    raw_defaults = raw.get("defaults", {})
    if not isinstance(raw_defaults, dict):
        raise TypeError(f"{source}: 'defaults' must be an object")
    defaults: dict[str, str] = {}
    for role, name in raw_defaults.items():
        if not isinstance(role, str) or not isinstance(name, str):
            raise TypeError(f"{source}: default role and name must be strings")
        if name not in instruments:
            raise ValueError(
                f"{source}: default {role!r} points at unknown instrument {name!r}"
            )
        defaults[role] = name

    return BenchConfig(
        instruments=instruments,
        defaults=defaults,
        source=source,
        bench=_load_bench_info(raw.get("bench"), source),
    )


def _load_bench_info(raw: object, source: Path) -> BenchInfo:
    """The optional bench description: what this physical bench consists of."""
    if raw is None:
        return BenchInfo()
    if not isinstance(raw, dict):
        raise TypeError(f"{source}: 'bench' must be an object")
    name = raw.get("name", "")
    if not isinstance(name, str):
        raise TypeError(f"{source}: bench name must be a string")
    description = raw.get("description", "")
    updated = raw.get("updated", "")
    for label, value in (("description", description), ("updated", updated)):
        if not isinstance(value, str):
            raise TypeError(f"{source}: bench {label} must be a string")

    raw_equipment = raw.get("equipment", [])
    if not isinstance(raw_equipment, list):
        raise TypeError(f"{source}: bench equipment must be a list")
    equipment: list[EquipmentItem] = []
    for entry in raw_equipment:
        if not isinstance(entry, dict):
            raise TypeError(f"{source}: bench equipment entries must be objects")
        role = entry.get("role")
        model = entry.get("model")
        if not isinstance(role, str) or not role.strip():
            raise ValueError(f"{source}: bench equipment needs a role")
        if not isinstance(model, str) or not model.strip():
            raise ValueError(f"{source}: bench equipment {role!r} needs a model")
        notes = entry.get("notes", "")
        resource = entry.get("resource", "")
        channel = entry.get("channel")
        raw_values = entry.get("values", [])
        if not isinstance(notes, str) or not isinstance(resource, str):
            raise TypeError(
                f"{source}: bench equipment {role!r} text fields must be strings"
            )
        if channel is not None and (
            not isinstance(channel, int) or isinstance(channel, bool)
        ):
            raise TypeError(
                f"{source}: bench equipment {role!r} channel must be an integer"
            )
        if not isinstance(raw_values, list) or any(
            not isinstance(value, str) or not value.strip() for value in raw_values
        ):
            raise TypeError(
                f"{source}: bench equipment {role!r} values must be non-empty strings"
            )
        equipment.append(
            EquipmentItem(
                role=role.strip(),
                model=model.strip(),
                notes=notes,
                resource=resource.strip(),
                channel=channel,
                values=tuple(value.strip() for value in raw_values),
            )
        )

    raw_notes = raw.get("notes", [])
    if not isinstance(raw_notes, list) or any(
        not isinstance(note, str) for note in raw_notes
    ):
        raise TypeError(f"{source}: bench notes must be a list of strings")

    return BenchInfo(
        name=name,
        description=description,
        updated=updated,
        equipment=tuple(equipment),
        notes=tuple(raw_notes),
    )
