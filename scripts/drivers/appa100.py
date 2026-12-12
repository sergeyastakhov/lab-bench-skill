"""APPA 107N/109N multimeters: the WinDMM 100 protocol over the optical cable.

The meter has no SCPI and no identity query. It answers one five-byte request with
one nineteen-byte frame::

    request   55 55 00 00 AA
    answer    55 55 00 0E <mode:2> 00 <range> <value:3> <state> <flag>
              <sub value:3> <sub state> <sub flag> <checksum>

``mode`` is a two-byte code (``01 01`` is DC volts), ``range`` packs auto/manual in
its high nibble and the range index in its low nibble, ``value`` is a little-endian
signed 24-bit integer, and ``state`` carries the unit in its five high bits and the
decimal point position in its three low bits. The checksum is the eight-bit sum of
the first eighteen bytes.

Everything here was checked against the meter on the bench; what was not is marked
in ``references/appa-facts.md``. The frame layout matches the community
``appa-windmm-python`` driver, which is the source of the mode, range and unit
tables: the meter itself reports numbers, not names.

The meter is read-only over the wire: it measures what its panel is set to, and no
command changes the function, the range or the DC/AC mode. Reading a DC value while
the panel sits in AC is the classic way to get a wrong number, so the mode travels
with every reading and the CLI warns about it.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

from base import Instrument
from serial_link import SerialLink
from transport import InstrumentError

__all__ = [
    "FRAME_SIZE",
    "MODES",
    "RANGES",
    "REQUEST",
    "UNITS",
    "Appa100",
    "ModeInfo",
    "Reading",
    "parse_frame",
]

#: Request for one reading; the meter echoes the same header in its answer.
REQUEST = bytes((0x55, 0x55, 0x00, 0x00, 0xAA))

#: The answer is always nineteen bytes, checksum included.
FRAME_SIZE = 19
HEADER = b"\x55\x55"

#: Modes as the protocol codes them. Ranges are per mode: ``RANGES[mode][index]``.
MODES: dict[str, str] = {
    "0100": "V AC",
    "0101": "V DC",
    "0102": "V AC+DC",
    "0200": "mV AC",
    "0201": "mV DC",
    "0202": "mV AC+DC",
    "0300": "Ohm",
    "0301": "Ohm LV",
    "0400": "diode",
    "0401": "continuity",
    "0500": "mA AC",
    "0501": "mA DC",
    "0502": "mA AC+DC",
    "0600": "A AC",
    "0601": "A DC",
    "0602": "A AC+DC",
    "0700": "capacitance",
    "0800": "frequency",
    "0801": "duty cycle",
    "0900": "deg C",
    "0901": "deg F",
}

RANGES: dict[str, dict[str, str]] = {
    "0100": {"0": "2 V", "1": "20 V", "2": "200 V", "3": "750 V"},
    "0101": {"0": "2 V", "1": "20 V", "2": "200 V", "3": "1000 V"},
    "0102": {"0": "2 V", "1": "20 V", "2": "200 V", "3": "750 V"},
    "0200": {"0": "20 mV", "1": "200 mV"},
    "0201": {"0": "20 mV", "1": "200 mV"},
    "0202": {"0": "20 mV", "1": "200 mV"},
    "0300": {
        "0": "200 Ohm",
        "1": "2 kOhm",
        "2": "20 kOhm",
        "3": "200 kOhm",
        "4": "2 MOhm",
        "5": "20 MOhm",
        "6": "200 MOhm",
        "7": "2 GOhm",
    },
    "0301": {
        "0": "2 kOhm",
        "1": "20 kOhm",
        "2": "200 kOhm",
        "3": "2 MOhm",
        "4": "20 MOhm",
        "5": "200 MOhm",
        "6": "2 GOhm",
    },
    "0400": {"0": "2 V"},
    "0401": {"0": "200 Ohm"},
    "0500": {"0": "20 mA", "1": "200 mA"},
    "0501": {"0": "20 mA", "1": "200 mA"},
    "0502": {"0": "20 mA", "1": "200 mA"},
    "0600": {"0": "2 A", "1": "10 A"},
    "0601": {"0": "2 A", "1": "10 A"},
    "0602": {"0": "2 A", "1": "10 A"},
    "0700": {
        "0": "4 nF",
        "1": "40 nF",
        "2": "400 nF",
        "3": "4 uF",
        "4": "40 uF",
        "5": "400 uF",
        "6": "4 mF",
        "7": "40 mF",
    },
    "0800": {
        "0": "20 Hz",
        "1": "200 Hz",
        "2": "2 kHz",
        "3": "20 kHz",
        "4": "200 kHz",
        "5": "1 MHz",
    },
    "0900": {"0": "400 deg C", "1": "1200 deg C"},
    "0901": {"0": "400 deg F", "1": "2192 deg F"},
}

#: Unit code from the state byte. The meter names no units itself.
UNITS: dict[int, str] = {
    0: "",
    1: "V",
    2: "mV",
    3: "A",
    4: "mA",
    5: "dB",
    6: "dBm",
    7: "nF",
    8: "uF",
    9: "mF",
    10: "Ohm",
    11: "kOhm",
    12: "MOhm",
    13: "GOhm",
    14: "%",
    15: "Hz",
    16: "kHz",
    17: "MHz",
    18: "deg C",
    19: "deg F",
    20: "s",
    21: "ms",
    22: "ns",
}

#: Multiplier that turns the displayed value into the base SI unit. Units without a
#: scale (dB, dBm, %) stay as they are: a "1.5" there is not 1.5 of anything.
SI_SCALES: dict[str, float] = {
    "mV": 1e-3,
    "mA": 1e-3,
    "kOhm": 1e3,
    "MOhm": 1e6,
    "GOhm": 1e9,
    "nF": 1e-9,
    "uF": 1e-6,
    "mF": 1e-3,
    "kHz": 1e3,
    "MHz": 1e6,
    "ms": 1e-3,
    "ns": 1e-9,
}

MANUAL_RANGE_FLAG = 0x80


@dataclass(frozen=True, slots=True)
class ModeInfo:
    """What the meter is measuring, as the protocol names it."""

    code: str
    name: str
    ranges: dict[str, str] = field(default_factory=dict)

    @property
    def is_ac(self) -> bool:
        """True for an AC or AC+DC mode: a DC reading taken here is not a DC value."""
        return "AC" in self.name


@dataclass(frozen=True, slots=True)
class Reading:
    """One frame, decoded.

    ``value`` is the number the display shows, in ``unit``; ``value_si`` converts it
    to volts, amperes, ohms, farads or hertz. ``overload`` means the display shows
    OL (the meter sends the top of the range rather than a separate flag).
    """

    mode: ModeInfo
    unit: str
    value: float | None
    displayed: str
    range_name: str
    auto_range: bool
    sub_value: float | None = None
    sub_unit: str = ""
    sub_displayed: str = ""
    raw: bytes = b""

    @property
    def overload(self) -> bool:
        return self.value is None

    @property
    def value_si(self) -> float | None:
        """The reading in base units: V, A, Ohm, F, Hz, s, deg."""
        if self.value is None:
            return None
        return _clean(self.value * SI_SCALES.get(self.unit, 1.0))

    @property
    def sub_value_si(self) -> float | None:
        if self.sub_value is None:
            return None
        return _clean(self.sub_value * SI_SCALES.get(self.sub_unit, 1.0))

    def as_dict(self) -> dict[str, Any]:
        """Plain numbers and names, for ``--json`` and CSV logs."""
        return {
            "mode": self.mode.name,
            "mode_code": self.mode.code,
            "unit": self.unit,
            "value": self.value,
            "value_si": self.value_si,
            "displayed": self.displayed,
            "overload": self.overload,
            "range": self.range_name,
            "auto_range": self.auto_range,
            "sub_value": self.sub_value,
            "sub_unit": self.sub_unit,
            "raw": self.raw.hex(" "),
        }


def _signed24(chunk: bytes) -> int:
    raw = chunk[0] | (chunk[1] << 8) | (chunk[2] << 16)
    return raw - (1 << 24) if raw & 0x800000 else raw


def _clean(value: float) -> float:
    """Drop the tail that binary floats leave behind: 0.18 mV is 0.00018 V, not 1.7999e-4."""
    return float(f"{value:.12g}")


def _decode_side(chunk: bytes, state: int) -> tuple[float, str, str]:
    """Decode the value, unit and displayed text of one half of the frame.

    The low three bits of the state byte are the decimal point position, the five
    high bits are the unit code.
    """
    unit_code = state >> 3
    point = state & 0x07
    raw = _signed24(chunk)
    scale = 10**point
    value = raw / scale if point else float(raw)
    if point:
        text = f"{value:.{point}f}"
    else:
        text = str(raw)
    return value, UNITS.get(unit_code, f"unit {unit_code}"), text


def _range_of(byte: int) -> tuple[str, bool]:
    """Range index and whether it is automatic, from the range byte."""
    auto = not byte & MANUAL_RANGE_FLAG
    return f"{byte & 0x0F:x}", auto


def _overload(displayed: str, range_name: str) -> bool:
    """The display shows OL when the digits reach the top of the range.

    The protocol carries no OL bit, so the reference implementation compares the
    integer part with the range name ("20 V" → "20"); the same rule is used here and
    the limitation is documented.
    """
    if not range_name:
        return False
    top = range_name.split(" ", 1)[0]
    integer = displayed.lstrip("-").split(".", 1)[0]
    return integer.lstrip("0") == top.lstrip("0")


def parse_frame(frame: bytes) -> Reading:
    """Decode one nineteen-byte answer, or explain why it is not one."""
    if len(frame) != FRAME_SIZE:
        raise InstrumentError(
            f"expected a {FRAME_SIZE}-byte frame, got {len(frame)}: {frame.hex(' ')}"
        )
    if not frame.startswith(HEADER):
        raise InstrumentError(f"frame does not start with 55 55: {frame.hex(' ')}")
    checksum = sum(frame[: FRAME_SIZE - 1]) & 0xFF
    if checksum != frame[-1]:
        raise InstrumentError(
            f"checksum {frame[-1]:#04x} does not match {checksum:#04x}: {frame.hex(' ')}"
        )

    mode_code = frame[4:6].hex()
    ranges = RANGES.get(mode_code, {})
    mode = ModeInfo(mode_code, MODES.get(mode_code, f"mode {mode_code}"), ranges)
    range_code, auto_range = _range_of(frame[7])
    range_name = ranges.get(range_code, "")

    value, unit, displayed = _decode_side(frame[8:11], frame[11])
    sub_value, sub_unit, sub_displayed = _decode_side(frame[13:16], frame[16])
    if _overload(displayed, range_name):
        value = None

    return Reading(
        mode=mode,
        unit=unit,
        value=value,
        displayed="OL" if value is None else displayed,
        range_name=range_name,
        auto_range=auto_range,
        sub_value=sub_value,
        sub_unit=sub_unit,
        sub_displayed=sub_displayed,
        raw=bytes(frame),
    )


class Appa100(Instrument):
    """APPA 107N/109N over the optical RS-232 cable.

    The port comes from the inventory (``COM8`` or ``ASRL8::INSTR``), and the link
    opens on the first reading. The meter answers in about half a second, so the
    default timeout is a little above that; it is a real wait, not a hang.
    """

    #: The meter is polled, not streamed: it sends nothing until asked.
    request = REQUEST
    #: The protocol has no identity query, so there is no version to record.
    reports_firmware = False

    def __init__(
        self,
        resource: str,
        model: str = "APPA 109N",
        timeout: float = 1.5,
        *,
        options: tuple[str, ...] = (),
        attempts: int = 2,
        link: SerialLink | None = None,
    ) -> None:
        self.model = model
        self.options = tuple(options)
        self.attempts = max(1, attempts)
        self.link = link or SerialLink(resource, baudrate=9600, timeout=timeout)
        self._lock = threading.RLock()

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self.link.close()

    @property
    def idn(self) -> str:
        """No identity query exists, so the description comes from the inventory."""
        return f"{self.model} on {self.link.port} (WinDMM 100 protocol)"

    # -- measurements ------------------------------------------------------
    def read(self, timeout: float | None = None) -> Reading:
        """Ask for one reading.

        A short answer is retried once: a half frame means the previous answer was
        still in the buffer, and a fresh request clears that.
        """
        with self._lock:
            last: bytes = b""
            for _ in range(self.attempts):
                self.link.reset_input()
                self.link.write(self.request)
                last = self.link.read_exactly(FRAME_SIZE, timeout)
                if len(last) == FRAME_SIZE:
                    return parse_frame(last)
            raise InstrumentError(
                f"no complete {FRAME_SIZE}-byte frame from {self.link.port}: "
                f"{last.hex(' ') or 'nothing'}"
            )


DRIVER = Appa100
