"""Rigol DP800 family power supplies: DP831, DP832, DP821, DP811 and A variants."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass

from base import ScpiDevice
from transport import InstrumentError, Measurement, ScpiError

__all__ = ["ChannelRange", "ChannelSpec", "Dp800", "Dp800Model"]


@dataclass(frozen=True, slots=True)
class ChannelRange:
    """One selectable output range (DP811/DP811A)."""

    key: str
    max_voltage: float
    max_current: float


@dataclass(frozen=True, slots=True)
class ChannelSpec:
    """Electrical limits of one channel."""

    min_voltage: float
    max_voltage: float
    max_current: float
    ranges: tuple[ChannelRange, ...] = ()


@dataclass(frozen=True, slots=True)
class Dp800Model:
    """One model in the DP800 family."""

    name: str
    channels: tuple[ChannelSpec, ...]
    sense_channels: frozenset[int] = frozenset()


MODELS: dict[str, Dp800Model] = {
    "DP831": Dp800Model(
        "DP831",
        (
            ChannelSpec(0.0, 8.0, 5.0),
            ChannelSpec(0.0, 30.0, 2.0),
            ChannelSpec(-30.0, 0.0, 2.0),
        ),
    ),
    "DP831A": Dp800Model(
        "DP831A",
        (
            ChannelSpec(0.0, 8.0, 5.0),
            ChannelSpec(0.0, 30.0, 2.0),
            ChannelSpec(-30.0, 0.0, 2.0),
        ),
    ),
    "DP832": Dp800Model(
        "DP832",
        (
            ChannelSpec(0.0, 30.0, 3.0),
            ChannelSpec(0.0, 30.0, 3.0),
            ChannelSpec(0.0, 5.0, 3.0),
        ),
    ),
    "DP832A": Dp800Model(
        "DP832A",
        (
            ChannelSpec(0.0, 30.0, 3.0),
            ChannelSpec(0.0, 30.0, 3.0),
            ChannelSpec(0.0, 5.0, 3.0),
        ),
    ),
    "DP821": Dp800Model(
        "DP821",
        (ChannelSpec(0.0, 60.0, 1.0), ChannelSpec(0.0, 8.0, 10.0)),
        frozenset({2}),
    ),
    "DP821A": Dp800Model(
        "DP821A",
        (ChannelSpec(0.0, 60.0, 1.0), ChannelSpec(0.0, 8.0, 10.0)),
        frozenset({2}),
    ),
    "DP811": Dp800Model(
        "DP811",
        (
            ChannelSpec(
                0.0,
                20.0,
                10.0,
                (
                    ChannelRange("P20V", 20.0, 10.0),
                    ChannelRange("P40V", 40.0, 5.0),
                ),
            ),
        ),
        frozenset({1}),
    ),
    "DP811A": Dp800Model(
        "DP811A",
        (
            ChannelSpec(
                0.0,
                20.0,
                10.0,
                (
                    ChannelRange("P20V", 20.0, 10.0),
                    ChannelRange("P40V", 40.0, 5.0),
                ),
            ),
        ),
        frozenset({1}),
    ),
}


class Dp800(ScpiDevice):
    """Common driver for the DP800 family.

    The model selects the channel limits and the available options; the command
    set is shared by the family. Features without a dedicated method (timer,
    analyzer, monitor, trigger, display) are reachable through ``write`` and
    ``query`` with the documented SCPI command.
    """

    model_marker = "DP8"
    MODEL_NAMES = tuple(MODELS)
    VOLTAGE_RESOLUTION = 0.001
    CURRENT_RESOLUTION = 0.001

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
                f"unsupported DP800 model {model!r}; supported: {', '.join(MODELS)}"
            )
        self.model_name = model
        self._model = MODELS[model]
        self._range: str | None = None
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

    # -- helpers -----------------------------------------------------------
    @property
    def channels(self) -> dict[int, ChannelSpec]:
        """Channel number to electrical limits."""
        return {index + 1: spec for index, spec in enumerate(self._model.channels)}

    def _channel(self, channel: int) -> ChannelSpec:
        try:
            return self._model.channels[channel - 1]
        except (IndexError, TypeError) as exc:
            raise ValueError(
                f"{self.model_name} has channels 1..{len(self._model.channels)}, "
                f"got {channel}"
            ) from exc

    def _voltage_bounds(self, channel: int) -> tuple[float, float]:
        spec = self._channel(channel)
        if self._range is not None:
            for item in spec.ranges:
                if item.key == self._range:
                    return spec.min_voltage, item.max_voltage
        return spec.min_voltage, spec.max_voltage

    def limits(self, channel: int) -> tuple[float, float]:
        """(max volts, max amps) of the selected channel and range."""
        spec = self._channel(channel)
        if self._range is not None:
            for item in spec.ranges:
                if item.key == self._range:
                    return item.max_voltage, item.max_current
        return spec.max_voltage, spec.max_current

    @staticmethod
    def _ch(channel: int) -> str:
        return f"CH{channel}"

    # -- setpoints ---------------------------------------------------------
    def set_voltage(self, channel: int, volts: float, *, clamp: bool = False) -> float:
        low, high = self._voltage_bounds(channel)
        if not low <= volts <= high:
            if not clamp:
                raise ValueError(
                    f"CH{channel} voltage {volts} V outside {low}..{high} V"
                )
            volts = min(max(volts, low), high)
        self.write(f":SOURce{channel}:VOLTage {volts:.4f}")
        actual = self._read_back(f":SOURce{channel}:VOLTage?")
        if abs(actual - volts) > max(self.VOLTAGE_RESOLUTION, abs(volts) * 1e-4):
            raise InstrumentError(f"CH{channel} voltage asked {volts}, holds {actual}")
        return actual

    def set_current(self, channel: int, amps: float, *, clamp: bool = False) -> float:
        limit = self.limits(channel)[1]
        if not 0.0 <= amps <= limit:
            if not clamp:
                raise ValueError(f"CH{channel} current {amps} A outside 0..{limit} A")
            amps = min(max(amps, 0.0), limit)
        self.write(f":SOURce{channel}:CURRent {amps:.4f}")
        actual = self._read_back(f":SOURce{channel}:CURRent?")
        if abs(actual - amps) > max(self.CURRENT_RESOLUTION, amps * 1e-4):
            raise InstrumentError(f"CH{channel} current asked {amps}, holds {actual}")
        return actual

    def apply(self, channel: int, volts: float, amps: float) -> tuple[float, float]:
        """Set voltage and current in one ``:APPLy`` command, then read back."""
        low, high = self._voltage_bounds(channel)
        i_limit = self.limits(channel)[1]
        if not low <= volts <= high:
            raise ValueError(f"CH{channel} voltage {volts} V outside {low}..{high} V")
        if not 0.0 <= amps <= i_limit:
            raise ValueError(f"CH{channel} current {amps} A outside 0..{i_limit} A")
        self.write(f":APPLy {self._ch(channel)},{volts:.4f},{amps:.4f}")
        return (self.voltage(channel), self.current(channel))

    def _read_back(self, query: str) -> float:
        return self.transport.query_float(query)

    def voltage(self, channel: int) -> float:
        return self.transport.query_float(f":SOURce{channel}:VOLTage?")

    def current(self, channel: int) -> float:
        return self.transport.query_float(f":SOURce{channel}:CURRent?")

    def setpoint(self, channel: int) -> tuple[float, float]:
        return (self.voltage(channel), self.current(channel))

    # -- output ------------------------------------------------------------
    def output(self, channel: int, on: bool) -> None:
        """Switch the channel and confirm it.

        A latched OVP/OCP flag makes the instrument ignore ``ON`` and leave the
        channel off without an error in the queue, so the command alone proves
        nothing: the readback does. ``clear_protection`` drops the flag without
        switching the output on.
        """
        self.write(f":OUTPut {self._ch(channel)},{'ON' if on else 'OFF'}")
        state = self.output_state(channel)
        if state != on:
            raise InstrumentError(
                f"{self._ch(channel)} did not switch {'on' if on else 'off'}: "
                f"the instrument reports {'on' if state else 'off'}; "
                "a latched OVP/OCP flag blocks the output (see clear_protection)"
            )

    def output_state(self, channel: int) -> bool:
        return self.transport.query_bool(f":OUTPut:STATe? {self._ch(channel)}")

    def outputs_off(self) -> None:
        """Turn every channel off — call this in ``finally`` of any test."""
        for channel in self.channels:
            self.output(channel, False)

    def mode(self, channel: int) -> str:
        """``CV`` or ``CC``: the loop that currently regulates the output."""
        return self.query(f":OUTPut:MODE? {self._ch(channel)}").upper()

    def output_range(self) -> str | None:
        """The selected range key (``P20V``/``P40V``), or ``None``."""
        if not self._channel(1).ranges:
            return None
        return self._range

    def set_output_range(self, key: str) -> str:
        """Select a DP811/DP811A range (``P20V`` or ``P40V``)."""
        spec = self._channel(1)
        if not spec.ranges:
            raise ValueError(f"{self.model_name} has no selectable output range")
        normalised = key.upper()
        known = {item.key: item for item in spec.ranges}
        if normalised not in known:
            raise ValueError(f"range must be one of {sorted(known)}, got {key!r}")
        self.write(f":OUTPut:RANGe {normalised}")
        self._range = normalised
        return normalised

    # -- protection --------------------------------------------------------
    def set_ovp(self, channel: int, volts: float, *, enable: bool = True) -> None:
        _, high = self._voltage_bounds(channel)
        ceiling = max(abs(high), abs(self._channel(channel).min_voltage)) * 1.1
        if not 0.0 < volts <= ceiling:
            raise ValueError(f"CH{channel} OVP {volts} V outside 0..{ceiling:.2f} V")
        self.write(f":OUTPut:OVP:VALue {self._ch(channel)},{volts:.4f}")
        self.write(f":OUTPut:OVP:STATe {self._ch(channel)},{'ON' if enable else 'OFF'}")

    def ovp_level(self, channel: int) -> float:
        return self.transport.query_float(f":OUTPut:OVP:VALue? {self._ch(channel)}")

    def set_ocp(self, channel: int, amps: float, *, enable: bool = True) -> None:
        limit = self.limits(channel)[1]
        if not 0.0 < amps <= limit * 1.1:
            raise ValueError(f"CH{channel} OCP {amps} A outside 0..{limit * 1.1:.2f} A")
        self.write(f":OUTPut:OCP:VALue {self._ch(channel)},{amps:.4f}")
        self.write(f":OUTPut:OCP:STATe {self._ch(channel)},{'ON' if enable else 'OFF'}")

    def ocp_level(self, channel: int) -> float:
        return self.transport.query_float(f":OUTPut:OCP:VALue? {self._ch(channel)}")

    def ovp_enabled(self, channel: int) -> bool:
        return self.transport.query_bool(f":OUTPut:OVP:STATe? {self._ch(channel)}")

    def ocp_enabled(self, channel: int) -> bool:
        return self.transport.query_bool(f":OUTPut:OCP:STATe? {self._ch(channel)}")

    def protection_tripped(self, channel: int) -> tuple[bool, bool]:
        """(ovp, ocp) latched flags of the channel."""
        ch = self._ch(channel)
        ovp = self.query(f":OUTPut:OVP:QUES? {ch}").upper() == "YES"
        ocp = self.query(f":OUTPut:OCP:QUES? {ch}").upper() == "YES"
        return (ovp, ocp)

    def clear_protection(self, channel: int) -> None:
        ch = self._ch(channel)
        self.write(f":OUTPut:OVP:CLEAR {ch}")
        self.write(f":OUTPut:OCP:CLEAR {ch}")

    # -- measurement -------------------------------------------------------
    def measure(self, channel: int) -> Measurement:
        raw = self.query(f":MEASure:ALL? {self._ch(channel)}")
        parts = [float(part) for part in raw.replace(",", " ").split()]
        if len(parts) < 3:
            raise InstrumentError(f"unexpected :MEASure:ALL? reply: {raw!r}")
        return Measurement(*parts[:3])

    def measure_voltage(self, channel: int) -> float:
        return self.transport.query_float(f":MEASure:VOLTage? {self._ch(channel)}")

    def measure_current(self, channel: int) -> float:
        return self.transport.query_float(f":MEASure:CURRent? {self._ch(channel)}")

    # -- sense -------------------------------------------------------------
    def sense(self, channel: int, on: bool) -> None:
        if channel not in self._model.sense_channels:
            raise ValueError(f"{self.model_name} has no remote sense on CH{channel}")
        self.write(f":OUTPut:SENSe {self._ch(channel)},{'ON' if on else 'OFF'}")

    # -- safety ------------------------------------------------------------
    @contextlib.contextmanager
    def outputs_disabled(self) -> Iterator[Dp800]:
        """Guarantee that all outputs are off when the block exits."""
        try:
            yield self
        finally:
            with contextlib.suppress(ScpiError):
                self.outputs_off()


DRIVER = Dp800
