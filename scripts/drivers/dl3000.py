"""Rigol DL3000 family electronic loads: DL3021, DL3031 and A variants."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import ClassVar

from base import ScpiDevice
from transport import InstrumentError, Measurement, ScpiError

__all__ = ["Dl3000", "Dl3000Model"]


@dataclass(frozen=True, slots=True)
class Dl3000Model:
    """One model in the DL3000 family."""

    name: str
    max_voltage: float
    max_current: float
    max_power: float
    current_ranges: tuple[float, ...]


MODELS: dict[str, Dl3000Model] = {
    "DL3021": Dl3000Model("DL3021", 150.0, 40.0, 200.0, (4.0, 40.0)),
    "DL3021A": Dl3000Model("DL3021A", 150.0, 40.0, 200.0, (4.0, 40.0)),
    "DL3031": Dl3000Model("DL3031", 150.0, 60.0, 350.0, (6.0, 60.0)),
    "DL3031A": Dl3000Model("DL3031A", 150.0, 60.0, 350.0, (6.0, 60.0)),
}


class Dl3000(ScpiDevice):
    """Common driver for the DL3000 family.

    The model selects voltage/current/power ceilings and current ranges. All
    documented modes (CC/CV/CR/CW), LIST, battery and transient are reachable;
    the high-level helpers cover static regulation and measurements, while
    ``write``/``query`` reach the rest with the documented SCPI commands.
    """

    model_marker = "DL3"
    MODEL_NAMES = tuple(MODELS)

    MODES: ClassVar[dict[str, str]] = {
        "CC": "CURRent",
        "CV": "VOLTage",
        "CR": "RESistance",
        "CW": "POWEr",
    }

    def __init__(
        self,
        resource: str,
        model: str,
        port: int = 5555,
        timeout: float = 3.0,
        *,
        options: tuple[str, ...] = (),
        verify_model: bool = True,
        manager: object | None = None,
    ) -> None:
        if model not in MODELS:
            raise ValueError(
                f"unsupported DL3000 model {model!r}; supported: {', '.join(MODELS)}"
            )
        self.model_name = model
        self._model = MODELS[model]
        super().__init__(
            resource,
            port,
            timeout,
            options=options,
            verify_model=verify_model,
            manager=manager,
        )
        if verify_model and self.model.upper() != model.upper():
            raise InstrumentError(
                f"configured model {model!r}, instrument reports {self.model!r}"
            )

    @property
    def max_voltage(self) -> float:
        return self._model.max_voltage

    @property
    def max_current(self) -> float:
        return self._model.max_current

    @property
    def max_power(self) -> float:
        return self._model.max_power

    @property
    def current_ranges(self) -> tuple[float, ...]:
        return self._model.current_ranges

    @classmethod
    def _prefix(cls, mode: str) -> str:
        try:
            return cls.MODES[mode.upper()]
        except KeyError as exc:
            raise ValueError(
                f"mode must be one of {sorted(cls.MODES)}, got {mode!r}"
            ) from exc

    # -- input -------------------------------------------------------------
    def input(self, on: bool) -> None:
        self.write(f":INPut {'ON' if on else 'OFF'}")

    def input_state(self) -> bool:
        return self.transport.query_bool(":INPut?")

    # -- mode --------------------------------------------------------------
    def mode(self) -> str:
        raw = self.query(":SOURce:FUNCtion?").strip().upper()
        for short, long in self.MODES.items():
            if raw.startswith(long.upper()):
                return short
        return raw

    def function_mode(self) -> str:
        """What currently drives the input: ``FIX``, ``LIST``, ``WAV``, ``BATT``, ``OCP``, ``OPP``."""
        return self.query(":SOURce:FUNCtion:MODE?").strip().upper()

    def ensure_fixed_mode(self) -> str:
        """Ask for fixed regulation and report what the instrument says."""
        self.write(":SOURce:FUNCtion:MODE FIXed")
        return self.function_mode()

    def set_mode(self, mode: str) -> None:
        """Switch CC/CV/CR/CW. Range changes on this firmware need the input off."""
        key = mode.upper()
        if key not in self.MODES:
            raise ValueError(f"mode must be one of {sorted(self.MODES)}, got {mode!r}")
        self.write(f":SOURce:FUNCtion {self.MODES[key]}")
        actual = self.mode()
        if actual != key:
            raise InstrumentError(f"asked for mode {key}, instrument reports {actual}")

    # -- ranges ------------------------------------------------------------
    def set_current_range(self, amps: float) -> float:
        """Select the low/high CC current range by its full-scale value."""
        if amps not in self.current_ranges:
            raise ValueError(
                f"current range must be one of {self.current_ranges}, got {amps}"
            )
        self.write(f":SOURce:CURRent:RANGe {amps:.4f}")
        actual = self.transport.query_float(":SOURce:CURRent:RANGe?")
        return actual

    def current_range(self) -> float:
        return self.transport.query_float(":SOURce:CURRent:RANGe?")

    def set_voltage_range(self, volts: float) -> float:
        if not 0.0 < volts <= self.max_voltage:
            raise ValueError(f"voltage range {volts} outside 0..{self.max_voltage}")
        self.write(f":SOURce:VOLTage:RANGe {volts:.4f}")
        return self.transport.query_float(":SOURce:VOLTage:RANGe?")

    def voltage_range(self) -> float:
        return self.transport.query_float(":SOURce:VOLTage:RANGe?")

    # -- levels ------------------------------------------------------------
    def set_level(
        self, value: float, mode: str | None = None, *, clamp: bool = False
    ) -> float:
        key = (mode or self.mode()).upper()
        self._prefix(key)
        ceiling = {
            "CC": self.max_current,
            "CV": self.max_voltage,
            "CR": 15000.0,
            "CW": self.max_power,
        }[key]
        if not 0.0 <= value <= ceiling:
            if not clamp:
                raise ValueError(f"{key} level {value} outside 0..{ceiling}")
            value = min(max(value, 0.0), ceiling)
        self.write(f":SOURce:{self._prefix(key)}:LEVel {value:.4f}")
        self.raise_on_error(f"{key} level {value}")
        return self.level(key)

    def level(self, mode: str | None = None) -> float:
        key = (mode or self.mode()).upper()
        return self.transport.query_float(f":SOURce:{self._prefix(key)}:LEVel?")

    # -- measurement -------------------------------------------------------
    def measure(self) -> Measurement:
        volts = self.transport.query_float(":MEASure:VOLTage?")
        amps = self.transport.query_float(":MEASure:CURRent?")
        watts = self.transport.query_float(":MEASure:POWEr?")
        return Measurement(voltage=volts, current=amps, power=watts)

    def measure_voltage(self) -> float:
        return self.transport.query_float(":MEASure:VOLTage?")

    def measure_current(self) -> float:
        return self.transport.query_float(":MEASure:CURRent?")

    def measure_power(self) -> float:
        return self.transport.query_float(":MEASure:POWEr?")

    # -- limits and protections -------------------------------------------
    def set_limits(
        self, volts: float, amps: float, mode: str | None = None
    ) -> tuple[float, float]:
        """Set the mode's voltage and current limits (the real trip points)."""
        key = (mode or self.mode()).upper()
        if not 0.0 <= volts <= 155.0:
            raise ValueError(f"voltage limit {volts} V outside 0..155 V")
        if not 0.0 <= amps <= self.max_current * 1.15:
            raise ValueError(
                f"current limit {amps} A outside 0..{self.max_current * 1.15:.2f} A"
            )
        prefix = self._prefix(key)
        self.write(f":SOURce:{prefix}:VLIM {volts:.4f}")
        self.write(f":SOURce:{prefix}:ILIM {amps:.4f}")
        return self.limits(key)

    def limits(self, mode: str | None = None) -> tuple[float, float]:
        prefix = self._prefix((mode or self.mode()).upper())
        volts = self.transport.query_float(f":SOURce:{prefix}:VLIM?")
        amps = self.transport.query_float(f":SOURce:{prefix}:ILIM?")
        return (volts, amps)

    def set_von(self, volts: float, mode: str | None = None) -> float:
        """Start voltage (CC only): below it the load draws no current at all."""
        key = (mode or self.mode()).upper()
        if key != "CC":
            raise ValueError(
                f"Von exists only in CC mode on this firmware, not in {key}"
            )
        if not 0.0 <= volts <= self.max_voltage:
            raise ValueError(f"Von {volts} V outside 0..{self.max_voltage} V")
        self.write(f":SOURce:CURRent:VON {volts:.4f}")
        return self.von("CC")

    def von(self, mode: str | None = None) -> float:
        key = (mode or self.mode()).upper()
        if key != "CC":
            raise ValueError(
                f"Von exists only in CC mode on this firmware, not in {key}"
            )
        return self.transport.query_float(":SOURce:CURRent:VON?")

    def questionable(self) -> int:
        """Condition register; bit ``8192`` means protection shutdown."""
        return self.transport.query_int(":STATus:QUEStionable:CONDition?")

    def events(self) -> int:
        """Event register (reading clears the latched bits)."""
        return self.transport.query_int(":STATus:QUEStionable:EVENt?")

    # -- safety ------------------------------------------------------------
    @contextlib.contextmanager
    def input_disabled(self) -> Iterator[Dl3000]:
        """Guarantee that the input is off when the block exits."""
        try:
            yield self
        finally:
            with contextlib.suppress(ScpiError):
                self.input(False)


DRIVER = Dl3000
