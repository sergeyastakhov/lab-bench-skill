"""Bench helpers that combine a supply and a sequence of setpoints."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from drivers.dp800 import Dp800
from transport import Measurement, ScpiError

__all__ = ["SweepPoint", "power_cycle", "sweep_supply"]


@dataclass
class SweepPoint:
    """One row of a supply sweep."""

    setpoint: float
    measured: Measurement
    timestamp: float = field(default_factory=time.time)


def power_cycle(
    psu: Dp800,
    channel: int = 1,
    volts: float = 12.0,
    amps: float = 0.1,
    *,
    off_seconds: float = 3.0,
    on_seconds: float = 2.5,
) -> None:
    """Drive a device through a controlled power cycle and leave it running.

    The off time is measured from the moment the output is switched off. Many
    DIN-rail modules need 2-3 s of decay before the next boot, and their first
    Modbus answer can take another 100 ms after power is applied. The defaults
    are the conservative timings used on the bench; ``on_seconds`` is a hold
    time after switching the output on, not a boot delay imposed by the PSU.
    """
    psu.limits(channel)
    psu.output(channel, False)
    time.sleep(off_seconds)
    try:
        psu.set_voltage(channel, volts)
        psu.set_current(channel, amps)
        psu.output(channel, True)
        time.sleep(on_seconds)
    except BaseException:
        with contextlib.suppress(ScpiError):
            psu.output(channel, False)
        raise


def sweep_supply(
    psu: Dp800,
    channel: int,
    voltages: Sequence[float],
    *,
    settle: float = 0.3,
    output_on: bool = True,
) -> list[SweepPoint]:
    """Step the supply through ``voltages`` and record what the channel reports.

    The caller is responsible for the load condition (an electronic load, a
    resistor, or the device under test). Every step waits ``settle`` seconds
    before the reading, which is enough for the supply metering to follow.

    The output is switched off between points. Do not use this helper for a
    device that resets on power loss; use an explicit loop with the output kept
    on instead.
    """
    rows: list[SweepPoint] = []
    with psu.outputs_disabled():
        for volts in voltages:
            psu.set_voltage(channel, volts)
            psu.output(channel, True)
            time.sleep(settle)
            rows.append(SweepPoint(setpoint=volts, measured=psu.measure(channel)))
            psu.output(channel, False)
    return rows
