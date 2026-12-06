"""UNI-T UT622 series LCR meters: UT622A, UT622C, UT622E.

The meter speaks a small SCPI subset over its USB serial port (9600 8N1 from the
factory); the inventory entry is an ``ASRL<n>::INSTR`` resource. Only the
documented commands are wrapped, and every limit is checked before the command is
sent: the meter silently ignores an unsupported frequency, level, range or
parameter, so a rejected setting must fail here instead of looking like a
measurement.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from base import ScpiDevice
from transport import InstrumentError

__all__ = ["RANGES", "Reading", "Ut622", "Ut622Model"]


@dataclass(frozen=True, slots=True)
class Ut622Model:
    """One model in the UT622 family."""

    name: str
    frequencies: tuple[float, ...]
    dcr: bool


MODELS: dict[str, Ut622Model] = {
    "UT622A": Ut622Model("UT622A", (100.0, 120.0, 1e3, 10e3), dcr=False),
    "UT622C": Ut622Model("UT622C", (100.0, 120.0, 1e3, 10e3, 100e3), dcr=False),
    "UT622E": Ut622Model("UT622E", (100.0, 120.0, 1e3, 10e3, 100e3), dcr=True),
}

#: Impedance ranges by index, as ``FUNCtion:RANGe`` numbers them: R0..R4.
RANGES: tuple[float, ...] = (100e3, 10e3, 1e3, 100.0, 10.0)

#: Test levels in volts; the meter accepts these tokens only (``1`` is ignored).
LEVELS: tuple[float, ...] = (0.1, 0.3, 1.0)
_LEVEL_TOKENS: dict[float, str] = {0.1: "0.1", 0.3: "0.3", 1.0: "1.0"}

_SPEEDS: dict[str, str] = {
    "FAST": "FAST",
    "MED": "MEDIUM",
    "MEDIUM": "MEDIUM",
    "SLOW": "SLOW",
}

_PRIMARY: dict[str, str] = {
    "L": "L",
    "C": "C",
    "R": "R",
    "Z": "Z",
    "DCR": "DCR",
}

_SECONDARY: dict[str, str] = {
    "D": "D",
    "Q": "Q",
    "X": "X",
    "DEG": "DEG",
    "RAD": "RAD",
    "ESR": "ESR",
}

_EQUIVALENT: dict[str, str] = {"SER": "SER", "PAR": "PAR"}


@dataclass(frozen=True, slots=True)
class Reading:
    """One measurement: primary value, secondary value and comparator flag.

    ``compare`` is ``"N"`` when the tolerance comparator is off, ``"0"`` for a
    failed part and ``"1"`` for a passed one.
    """

    primary: float
    secondary: float
    compare: str

    @property
    def compared(self) -> str:
        """The comparator verdict as the meter reports it."""
        return self.compare


def _parse_frequency(text: str) -> float:
    value = text.strip().upper()
    for suffix, factor in (("KHZ", 1e3), ("HZ", 1.0)):
        if value.endswith(suffix):
            return float(value[: -len(suffix)]) * factor
    return float(value)


def _parse_percent(text: str) -> float:
    return float(text.strip().rstrip("%").strip())


def _parse_bool(text: str) -> bool:
    answer = text.strip().upper()
    if answer in {"1", "ON"}:
        return True
    if answer in {"0", "OFF"}:
        return False
    raise InstrumentError(f"expected ON/OFF or 1/0, got {answer!r}")


class Ut622(ScpiDevice):
    """Common driver for the UT622 family.

    The model decides which test frequencies and parameters are legal: the
    UT622A stops at 10 kHz, and DCR is a UT622E feature. Everything documented
    is reachable through ``write``/``query`` as well.
    """

    model_marker = "UT622"
    #: The meter has no ``*OPT?``; asking would cost a timeout on every connect.
    supports_options_query = False

    MODEL_NAMES: ClassVar[tuple[str, ...]] = tuple(MODELS)

    def __init__(
        self,
        resource: str,
        model: str,
        port: int = 5555,
        timeout: float = 5.0,
        *,
        options: tuple[str, ...] = (),
        verify_model: bool = True,
        manager: object | None = None,
    ) -> None:
        if model not in MODELS:
            raise ValueError(
                f"unsupported UT622 model {model!r}; supported: {', '.join(MODELS)}"
            )
        self.model_name = model
        self._model = MODELS[model]
        super().__init__(
            resource,
            port,
            timeout,
            options=options,
            verify_model=verify_model,
            manager=manager,  # type: ignore[arg-type]
        )
        if verify_model and self.model.upper() != model.upper():
            raise InstrumentError(
                f"configured model {model!r}, instrument reports {self.model!r}"
            )

    # -- limits ------------------------------------------------------------
    @property
    def frequencies(self) -> tuple[float, ...]:
        """Test frequencies this model supports, Hz."""
        return self._model.frequencies

    @property
    def supports_dcr(self) -> bool:
        """Whether this model measures DC resistance."""
        return self._model.dcr

    def errors(self) -> list[tuple[int, str]]:
        """The meter has no error queue: unsupported commands are ignored."""
        return []

    # -- measurement -------------------------------------------------------
    @staticmethod
    def _reading(text: str) -> Reading:
        parts = [part.strip() for part in text.split(",")]
        if len(parts) != 3:
            raise InstrumentError(f"unexpected :FETC? reply: {text!r}")
        try:
            primary = float(parts[0])
            secondary = float(parts[1])
        except ValueError as exc:
            raise InstrumentError(f"unexpected :FETC? reply: {text!r}") from exc
        return Reading(primary, secondary, parts[2].upper())

    def reading(self) -> Reading:
        """The current measurement; a consumed reading waits for the next one."""
        return self._reading(self.query(":FETC?"))

    def trigger(self) -> Reading:
        """Force one measurement and return it (``*TRG``, about 300 ms)."""
        return self._reading(self.query("*TRG"))

    def measure(
        self,
        *,
        primary: str | None = None,
        secondary: str | None = None,
        frequency: float | None = None,
        level: float | None = None,
        speed: str | None = None,
        range_index: int | None = None,
        auto_range: bool | None = None,
        equivalent: str | None = None,
    ) -> Reading:
        """Apply the settings that are given and return one fresh reading.

        The order matters: the meter may reset frequency and level when the
        primary parameter changes, so parameters are set first, then limits.
        """
        if primary is not None:
            self.set_primary(primary)
        if secondary is not None:
            self.set_secondary(secondary)
        if equivalent is not None:
            self.set_equivalent(equivalent)
        if frequency is not None:
            self.set_frequency(frequency)
        if level is not None:
            self.set_level(level)
        if speed is not None:
            self.set_speed(speed)
        if range_index is not None:
            self.set_range(range_index)
        if auto_range is not None:
            self.set_auto_range(auto_range)
        return self.trigger()

    # -- parameters --------------------------------------------------------
    def primary(self) -> str:
        return self.query(":FUNC:IMPA?").strip().upper()

    def set_primary(self, value: str) -> None:
        key = value.strip().upper()
        if key not in _PRIMARY:
            raise ValueError(
                f"unsupported primary parameter {value!r}; "
                f"supported: {', '.join(_PRIMARY)}"
            )
        if key == "DCR" and not self._model.dcr:
            raise ValueError(f"{self.model_name} does not measure DCR; use the UT622E")
        self.write(f":FUNC:IMPA {_PRIMARY[key]}")

    def secondary(self) -> str:
        return self.query(":FUNC:IMPB?").strip().upper()

    def set_secondary(self, value: str) -> None:
        key = value.strip().upper()
        if key not in _SECONDARY:
            raise ValueError(
                f"unsupported secondary parameter {value!r}; "
                f"supported: {', '.join(_SECONDARY)}"
            )
        self.write(f":FUNC:IMPB {_SECONDARY[key]}")

    def equivalent(self) -> str:
        return self.query(":FUNC:EQU?").strip().upper()

    def set_equivalent(self, value: str) -> None:
        key = value.strip().upper()
        if key not in _EQUIVALENT:
            raise ValueError(f"unsupported equivalent mode {value!r}; use SER or PAR")
        self.write(f":FUNC:EQU {_EQUIVALENT[key]}")

    # -- test signal -------------------------------------------------------
    def frequency(self) -> float:
        """Test frequency in Hz."""
        return _parse_frequency(self.query(":FREQ?"))

    def set_frequency(self, hertz: float) -> None:
        supported = self._model.frequencies
        if round(hertz, 6) not in {round(value, 6) for value in supported}:
            allowed = ", ".join(f"{value:.0f}" for value in supported)
            raise ValueError(
                f"{self.model_name} does not support {hertz:g} Hz; supported: {allowed} Hz"
            )
        self.write(f":FREQ {hertz:.0f}")

    def level(self) -> float:
        """Test level in volts."""
        return float(self.query(":VOLT?").strip().upper().rstrip("V"))

    def set_level(self, volts: float) -> None:
        rounded = round(volts, 6)
        if rounded not in _LEVEL_TOKENS:
            allowed = ", ".join(_LEVEL_TOKENS[value] for value in LEVELS)
            raise ValueError(
                f"unsupported test level {volts:g} V; supported: {allowed} V"
            )
        # The token must be exact: the meter ignores a bare "1".
        self.write(f":VOLT {_LEVEL_TOKENS[rounded]}")

    def speed(self) -> str:
        return self.query(":APER?").strip().upper()

    def set_speed(self, value: str) -> None:
        key = value.strip().upper()
        if key not in _SPEEDS:
            raise ValueError(f"unsupported speed {value!r}; use FAST, MEDIUM or SLOW")
        self.write(f":APER {_SPEEDS[key]}")

    # -- range -------------------------------------------------------------
    def range_index(self) -> int:
        """Current range as the meter numbers it: 0 is 100 kOhm, 4 is 10 Ohm."""
        answer = self.query(":FUNC:RANG?").strip().upper()
        try:
            return int(answer.lstrip("R"))
        except ValueError as exc:
            raise InstrumentError(f"unexpected range reply: {answer!r}") from exc

    def range_ohm(self) -> float:
        """Current range in ohms."""
        return RANGES[self.range_index()]

    def set_range(self, index: int) -> None:
        """Hold one range; a range that does not match the DUT reads garbage.

        The meter has no out-of-range flag in SCPI: on a 120 Ohm resistor the
        1 kOhm range reports 179 Ohm without any error, so keep auto range on
        unless the expected value is known.
        """
        if not 0 <= index < len(RANGES):
            allowed = ", ".join(
                f"{position}={value:g}" for position, value in enumerate(RANGES)
            )
            raise ValueError(f"unsupported range {index}; use {allowed} Ohm")
        self.write(f":FUNC:RANG {index}")

    def auto_range(self) -> str:
        return self.query(":FUNC:RANG:AUTO?").strip().upper()

    def set_auto_range(self, enabled: bool) -> None:
        self.write(f":FUNC:RANG:AUTO {'ON' if enabled else 'OFF'}")

    # -- trigger -----------------------------------------------------------
    def trigger_source(self) -> str:
        return self.query(":TRIG:SOUR?").strip().upper()

    def set_trigger_source(self, value: str) -> None:
        key = value.strip().upper()
        if key in {"AUTO", "INT", "INTERNAL"}:
            self.write(":TRIG:SOUR AUTO")
        elif key in {"MAN", "MANUAL", "BUS"}:
            self.write(":TRIG:SOUR MAN")
        else:
            raise ValueError(f"unsupported trigger source {value!r}; use AUTO or MAN")

    # -- tolerance comparator ---------------------------------------------
    def compare_state(self) -> bool:
        return _parse_bool(self.query(":COMP?"))

    def set_compare(self, enabled: bool) -> None:
        self.write(f":COMP {'ON' if enabled else 'OFF'}")

    def nominal(self) -> float:
        return self.transport.query_float(":COMP:NOM?")

    def set_nominal(self, value: float) -> None:
        self.write(f":COMP:NOM {value:.6e}")

    def tolerance(self) -> float:
        """Tolerance in percent."""
        return _parse_percent(self.query(":COMP:TOL?"))

    def set_tolerance(self, percent: float) -> None:
        if not 1 <= round(percent) <= 20:
            raise ValueError(f"tolerance is 1..20 percent, got {percent:g}")
        self.write(f":COMP:TOL {round(percent)}")

    def alarm(self) -> str:
        return self.query(":COMP:ALAR?").strip().upper()

    def set_alarm(self, value: str) -> None:
        key = value.strip().upper()
        if key not in {"OFF", "PASS", "FAIL"}:
            raise ValueError(f"unsupported alarm mode {value!r}; use OFF, PASS or FAIL")
        self.write(f":COMP:ALAR {key}")

    def alarm_sound(self) -> str:
        return self.query(":COMP:ALAR:SOUN?").strip().upper()

    def set_alarm_sound(self, value: str) -> None:
        key = value.strip().upper()
        if key not in {"SHORT", "LONG", "DUAL"}:
            raise ValueError(
                f"unsupported alarm sound {value!r}; use SHORT, LONG or DUAL"
            )
        self.write(f":COMP:ALAR:SOUN {key}")

    def counter(self) -> bool:
        return _parse_bool(self.query(":COMP:COUN?"))

    def set_counter(self, enabled: bool) -> None:
        self.write(f":COMP:COUN {'ON' if enabled else 'OFF'}")


DRIVER = Ut622
