"""Command line access to the bench instruments.

The instrument inventory lives in ``../config/instruments.json``; select an
entry by name with ``--psu`` / ``--load`` or rely on the configured defaults.

Examples::

    python lab_bench.py list
    python lab_bench.py id
    python lab_bench.py state
    python lab_bench.py psu-set --channel 1 --volts 5 --amps 0.5 --on
    python lab_bench.py psu-off
    python lab_bench.py load-set --mode CC --level 1 --on
    python lab_bench.py sweep --channel 1 --start 0 --stop 5 --step 1 --load-level 0.5
    python lab_bench.py limits --channel 1 --volts 5 --amps 0.5 --ovp 5.5 --ocp 0.6
    python lab_bench.py scope-state
    python lab_bench.py scope-waveform --channel 1 --csv scope.csv
    python lab_bench.py scope-screenshot --path scope.bmp
    python lab_bench.py lcr-state
    python lab_bench.py lcr-read --primary C --secondary D --freq 1k --level 1 --speed FAST
    python lab_bench.py dmm-read
    python lab_bench.py dmm-log --seconds 30 --interval 1 --csv dmm.csv

Every subcommand that energises something switches it off on exit, including on
errors and Ctrl+C.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from bench import sweep_supply
from bench_config import BenchConfig, load_bench_config
from drivers import available_drivers, load_driver
from drivers.appa100 import Appa100, Reading
from drivers.dl3000 import Dl3000
from drivers.dp800 import Dp800
from drivers.mso5000 import Mso5000
from drivers.ut622 import RANGES, Ut622
from transport import LinkError, ScpiError


def open_instrument(
    config: BenchConfig, name: str, timeout: float | None = None
) -> Any:
    """Build the driver selected by the inventory entry."""
    entry = config.instrument(name)
    driver = load_driver(entry.driver)
    return driver(
        entry.resource,
        model=entry.model,
        timeout=timeout or entry.timeout,
        options=entry.options,
    )


def psu_for(args: argparse.Namespace) -> Dp800:
    return open_instrument(args.bench, args.psu, args.timeout)


def load_for(args: argparse.Namespace) -> Dl3000:
    return open_instrument(args.bench, args.load, args.timeout)


def scope_for(args: argparse.Namespace) -> Mso5000:
    return open_instrument(args.bench, args.scope, args.timeout)


def lcr_for(args: argparse.Namespace) -> Ut622:
    return open_instrument(args.bench, args.lcr, args.timeout)


def dmm_for(args: argparse.Namespace) -> Appa100:
    return open_instrument(args.bench, args.dmm, args.timeout)


def emit(payload: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, default=str, ensure_ascii=False))
        return
    if isinstance(payload, dict):
        for key, value in payload.items():
            print(f"{key}: {value}")


def psu_state(psu: Dp800) -> dict[str, Any]:
    channels = {}
    for channel in psu.channels:
        volts, amps = psu.setpoint(channel)
        reading = psu.measure(channel)
        channels[f"ch{channel}"] = {
            "output": psu.output_state(channel),
            "set_voltage": volts,
            "set_current": amps,
            "measured_voltage": reading.voltage,
            "measured_current": reading.current,
            "measured_power": reading.power,
            "mode": psu.mode(channel),
            "ovp": psu.ovp_level(channel),
            "ocp": psu.ocp_level(channel),
            "tripped": psu.protection_tripped(channel),
        }
    return {"idn": psu.idn, "channels": channels}


def load_state(load: Dl3000) -> dict[str, Any]:
    reading = load.measure()
    return {
        "idn": load.idn,
        "input": load.input_state(),
        "mode": load.mode(),
        "level": load.level(),
        "function_mode": load.function_mode(),
        "limits": load.limits(),
        "measured_voltage": reading.voltage,
        "measured_current": reading.current,
        "measured_power": reading.power,
        "questionable": load.questionable(),
    }


def lcr_state(meter: Ut622) -> dict[str, Any]:
    reading = meter.trigger()
    return {
        "idn": meter.idn,
        "model": meter.model_name,
        "primary": meter.primary(),
        "secondary": meter.secondary(),
        "frequency_hz": meter.frequency(),
        "level_v": meter.level(),
        "speed": meter.speed(),
        "range_ohm": meter.range_ohm(),
        "auto_range": meter.auto_range(),
        "equivalent": meter.equivalent(),
        "trigger": meter.trigger_source(),
        "compare": meter.compare_state(),
        "tolerance_percent": meter.tolerance(),
        "nominal": meter.nominal(),
        "alarm": meter.alarm(),
        "counter": meter.counter(),
        "primary_value": reading.primary,
        "secondary_value": reading.secondary,
        "verdict": reading.compare,
    }


def cmd_lcr_id(args: argparse.Namespace) -> int:
    with lcr_for(args) as meter:
        emit(
            {
                "idn": meter.idn,
                "model": meter.model,
                "model_name": meter.model_name,
                "serial": meter.serial,
                "firmware": meter.firmware,
                "frequencies_hz": list(meter.frequencies),
                "supports_dcr": meter.supports_dcr,
                "ranges_ohm": list(RANGES),
            },
            args.json,
        )
    return 0


def cmd_lcr_state(args: argparse.Namespace) -> int:
    with lcr_for(args) as meter:
        emit(lcr_state(meter), args.json)
    return 0


def cmd_lcr_read(args: argparse.Namespace) -> int:
    with lcr_for(args) as meter:
        reading = meter.measure(
            primary=args.primary,
            secondary=args.secondary,
            frequency=args.freq,
            level=args.level,
            speed=args.speed,
            range_index=args.range,
            auto_range=False if args.hold else (True if args.auto else None),
            equivalent=args.equivalent,
        )
        emit(
            {
                "primary": meter.primary(),
                "secondary": meter.secondary(),
                "frequency_hz": meter.frequency(),
                "level_v": meter.level(),
                "speed": meter.speed(),
                "primary_value": reading.primary,
                "secondary_value": reading.secondary,
                "verdict": reading.compare,
            },
            args.json,
        )
    return 0


def dmm_payload(reading: Reading) -> dict[str, Any]:
    return reading.as_dict()


def warn_if_ac(reading: Reading) -> None:
    """The meter measures AC until the blue key selects DC.

    A DC value read in AC is the trap this bench already ran into, so the driver
    reports the mode and the CLI says it out loud.
    """
    if reading.mode.is_ac:
        print(
            f"warning: the meter is in {reading.mode.name}, not DC; "
            "press the blue key until the display shows DC",
            file=sys.stderr,
        )


def cmd_dmm_read(args: argparse.Namespace) -> int:
    with dmm_for(args) as dmm:
        reading = dmm.read()
        warn_if_ac(reading)
        emit(dmm_payload(reading), args.json)
    return 0


def cmd_dmm_log(args: argparse.Namespace) -> int:
    rows: list[dict[str, Any]] = []
    warned = False
    with dmm_for(args) as dmm:
        deadline = time.monotonic() + args.seconds
        while not rows or time.monotonic() < deadline:
            started = time.monotonic()
            reading = dmm.read()
            if not warned:
                warn_if_ac(reading)
                warned = True
            rows.append(
                {
                    "time": datetime.now().isoformat(timespec="milliseconds"),
                    "mode": reading.mode.name,
                    "value": reading.value,
                    "unit": reading.unit,
                    "value_si": reading.value_si,
                    "overload": reading.overload,
                }
            )
            pause = args.interval - (time.monotonic() - started)
            if pause > 0:
                time.sleep(pause)
    target = Path(args.csv) if args.csv else None
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=("time", "mode", "value", "unit", "value_si", "overload"),
            )
            writer.writeheader()
            writer.writerows(rows)
    emit({"rows": rows, "csv": str(target) if target else None}, args.json)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    config = args.bench
    payload = {
        "config": str(config.source),
        "bench": {
            "name": config.bench.name,
            "description": config.bench.description,
            "updated": config.bench.updated,
            "equipment": [
                {
                    "role": item.role,
                    "model": item.model,
                    "channel": item.channel,
                    "resource": item.resource,
                    "values": list(item.values),
                    "notes": item.notes,
                }
                for item in config.bench.equipment
            ],
            "notes": list(config.bench.notes),
        },
        "defaults": dict(config.defaults),
        "available_drivers": available_drivers(),
        "instruments": {
            name: {
                "driver": entry.driver,
                "model": entry.model,
                "resource": entry.resource,
                "timeout": entry.timeout,
                "role": entry.role,
                "firmware": entry.firmware,
                "serial": entry.serial,
                "description": entry.description,
            }
            for name, entry in config.instruments.items()
        },
    }
    emit(payload, args.json)
    return 0


def cmd_id(args: argparse.Namespace) -> int:
    with psu_for(args) as psu, load_for(args) as load:
        emit(
            {
                "psu": psu.idn,
                "psu_resource": psu.transport.resource,
                "psu_options": list(psu.options),
                "load": load.idn,
                "load_resource": load.transport.resource,
                "load_options": list(load.options),
            },
            args.json,
        )
    return 0


def cmd_state(args: argparse.Namespace) -> int:
    with psu_for(args) as psu, load_for(args) as load:
        emit({"psu": psu_state(psu), "load": load_state(load)}, args.json)
    return 0


def cmd_psu_set(args: argparse.Namespace) -> int:
    with psu_for(args) as psu:
        try:
            if args.volts is not None:
                psu.set_voltage(args.channel, args.volts)
            if args.amps is not None:
                psu.set_current(args.channel, args.amps)
            if args.ovp is not None:
                psu.set_ovp(args.channel, args.ovp)
            if args.ocp is not None:
                psu.set_ocp(args.channel, args.ocp)
            if args.on:
                psu.output(args.channel, True)
            emit({"channels": psu_state(psu)["channels"]}, args.json)
        finally:
            if args.on and not args.keep_on:
                psu.output(args.channel, False)
    return 0


def cmd_psu_off(args: argparse.Namespace) -> int:
    with psu_for(args) as psu:
        psu.outputs_off()
        emit({"outputs": {ch: psu.output_state(ch) for ch in psu.channels}}, args.json)
    return 0


def cmd_load_set(args: argparse.Namespace) -> int:
    with load_for(args) as load:
        try:
            if load.function_mode() != "FIX":
                print(
                    f"warning: the load reports function mode {load.function_mode()}, "
                    "the front panel is probably on the waveform screen",
                    file=sys.stderr,
                )
            if not load.input_state():
                load.set_mode(args.mode)
                load.set_level(args.level, args.mode)
                if args.vlim is not None or args.ilim is not None:
                    volts, amps = load.limits(args.mode)
                    load.set_limits(
                        args.vlim if args.vlim is not None else volts,
                        args.ilim if args.ilim is not None else amps,
                        args.mode,
                    )
            else:
                print(
                    "error: switch the input off before changing mode", file=sys.stderr
                )
                return 2
            if args.on:
                load.input(True)
            emit(load_state(load), args.json)
        finally:
            if args.on and not args.keep_on:
                with contextlib.suppress(ScpiError):
                    load.input(False)
    return 0


def cmd_load_off(args: argparse.Namespace) -> int:
    with load_for(args) as load:
        load.input(False)
        emit({"input": load.input_state()}, args.json)
    return 0


def cmd_sweep(args: argparse.Namespace) -> int:
    points: list[float] = []
    value = args.start
    while value <= args.stop + 1e-9:
        points.append(round(value, 6))
        value += args.step
    rows: list[dict[str, Any]] = []
    with psu_for(args) as psu:
        try:
            if args.load_level is not None:
                with load_for(args) as load:
                    if not load.input_state():
                        load.set_mode("CC")
                        load.set_level(args.load_level, "CC")
                    load.input(True)
                    rows = _run_sweep(psu, args, points)
                    load.input(False)
            else:
                rows = _run_sweep(psu, args, points)
        finally:
            with contextlib.suppress(ScpiError):
                psu.outputs_off()
    emit({"rows": rows}, args.json)
    return 0


def _run_sweep(
    psu: Dp800, args: argparse.Namespace, points: list[float]
) -> list[dict[str, Any]]:
    rows = []
    for row in sweep_supply(psu, args.channel, points, settle=args.settle):
        rows.append(
            {
                "set_voltage": row.setpoint,
                "voltage": row.measured.voltage,
                "current": row.measured.current,
                "power": row.measured.power,
            }
        )
    return rows


def cmd_limits(args: argparse.Namespace) -> int:
    """Raise the current limit until the supply leaves CV, then report."""
    with psu_for(args) as psu:
        try:
            psu.set_voltage(args.channel, args.volts)
            psu.set_current(args.channel, args.amps)
            if args.ovp is not None:
                psu.set_ovp(args.channel, args.ovp)
            if args.ocp is not None:
                psu.set_ocp(args.channel, args.ocp)
            psu.output(args.channel, True)
            emit(
                {
                    "channel": args.channel,
                    "mode": psu.mode(args.channel),
                    "setpoint": psu.setpoint(args.channel),
                    "measured": psu.measure(args.channel),
                    "tripped": psu.protection_tripped(args.channel),
                },
                args.json,
            )
        finally:
            psu.outputs_off()
    return 0


def cmd_scope_id(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        emit(
            {
                "idn": scope.idn,
                "model": scope.model,
                "serial": scope.serial,
                "firmware": scope.firmware,
                "channels": scope.channel_count,
                "options": list(scope.options),
            },
            args.json,
        )
    return 0


def cmd_scope_state(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        tb = scope.timebase()
        payload = {
            "idn": scope.idn,
            "channels": scope.channel_count,
            "trigger": scope.trigger_status(),
            "acquire": scope.acquire_type(),
            "sample_rate": scope.sample_rate(),
            "memory_depth": scope.memory_depth(),
            "timebase": asdict(tb),
            "channel_state": {
                f"ch{ch}": asdict(scope.channel(ch))
                for ch in range(1, scope.channel_count + 1)
            },
        }
        emit(payload, args.json)
    return 0


def cmd_scope_run(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        scope.run()
        emit({"running": scope.trigger_status()}, args.json)
    return 0


def cmd_scope_stop(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        scope.stop()
        emit({"trigger": scope.trigger_status()}, args.json)
    return 0


def cmd_scope_single(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        scope.single()
        emit({"trigger": scope.trigger_status()}, args.json)
    return 0


def cmd_scope_autoscale(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        scope.autoscale()
        emit({"trigger": scope.trigger_status()}, args.json)
    return 0


def cmd_scope_measure(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        value = scope.measure(args.item, args.channel)
        emit(
            {"channel": args.channel, "item": args.item.upper(), "value": value},
            args.json,
        )
    return 0


def cmd_scope_waveform(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        wave = scope.waveform(args.channel)
        target = Path(args.csv) if args.csv else None
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(("time_s", "voltage_v"))
                writer.writerows(zip(wave.time, wave.voltage, strict=True))
        emit(
            {
                "channel": args.channel,
                "points": len(wave.voltage),
                "x_increment": wave.x_increment,
                "x_origin": wave.x_origin,
                "y_increment": wave.y_increment,
                "y_origin": wave.y_origin,
                "y_reference": wave.y_reference,
                "csv": str(target) if target else None,
            },
            args.json,
        )
    return 0


def cmd_scope_screenshot(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        target = scope.screenshot(args.path)
        emit({"screenshot": str(target)}, args.json)
    return 0


def cmd_scope_options(args: argparse.Namespace) -> int:
    known = {
        "BW071",
        "BW072",
        "BW073",
        "BW12",
        "BW13",
        "BW23",
        "RL2",
        "4CH",
        "BND",
        "COMP",
        "EMBD",
        "AUTO",
        "FLEX",
        "AUDIO",
        "AERO",
        "AWG",
        "PWR",
    }
    with scope_for(args) as scope:
        status = {}
        for option in scope.options:
            if option.upper() in known:
                with contextlib.suppress(ScpiError):
                    status[option] = scope.option_status(option)
        emit(
            {
                "configured": list(scope.options),
                "reported": list(scope.reported_options),
                "reported_status": status,
            },
            args.json,
        )
    return 0


def cmd_scope_awg(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        if any(
            value is not None
            for value in (
                args.function,
                args.frequency,
                args.amplitude,
                args.offset,
                args.on,
                args.off,
            )
        ):
            state = scope.set_awg(
                args.channel,
                function=args.function,
                frequency=args.frequency,
                amplitude=args.amplitude,
                offset=args.offset,
                output=True if args.on else (False if args.off else None),
            )
        else:
            state = scope.awg_state(args.channel)
        emit(asdict(state), args.json)
    return 0


def cmd_scope_la(args: argparse.Namespace) -> int:
    with scope_for(args) as scope:
        if args.on or args.off:
            scope.set_logic_analyzer(args.on)
        if args.digital is not None:
            scope.set_digital_channel(
                args.digital,
                display=True if args.display else (False if args.hide else None),
                label=args.label,
            )
        payload = {
            "state": scope.logic_analyzer_state(),
            "size": scope.logic_size(),
            "threshold_pod1": scope.logic_threshold(1),
            "digital": asdict(scope.digital_channel(args.digital or 0)),
        }
        emit(payload, args.json)
    return 0


def frequency_hz(text: str) -> float:
    """Parse a test frequency: ``100``, ``1k``, ``10kHz``."""
    value = text.strip().lower().removesuffix("hz")
    factor = 1.0
    if value.endswith("k"):
        value, factor = value[:-1], 1e3
    return float(value) * factor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Laboratory bench control")
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="instrument inventory (default: ../config/instruments.json)",
    )
    parser.add_argument("--psu", default=None, help="PSU entry name from the inventory")
    parser.add_argument(
        "--load", default=None, help="load entry name from the inventory"
    )
    parser.add_argument(
        "--scope", default=None, help="oscilloscope entry name from the inventory"
    )
    parser.add_argument(
        "--lcr", default=None, help="LCR meter entry name from the inventory"
    )
    parser.add_argument(
        "--dmm", default=None, help="multimeter entry name from the inventory"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="override the entry timeout, seconds",
    )
    parser.add_argument("--json", action="store_true", help="machine readable output")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="list configured instruments").set_defaults(
        func=cmd_list
    )
    sub.add_parser("id", help="print both identities").set_defaults(func=cmd_id)
    sub.add_parser("state", help="dump both instruments").set_defaults(func=cmd_state)

    sub.add_parser("scope-id", help="print oscilloscope identity").set_defaults(
        func=cmd_scope_id
    )
    sub.add_parser("scope-state", help="dump oscilloscope settings").set_defaults(
        func=cmd_scope_state
    )
    sub.add_parser("scope-run", help="start acquisition").set_defaults(
        func=cmd_scope_run
    )
    sub.add_parser("scope-stop", help="stop acquisition").set_defaults(
        func=cmd_scope_stop
    )
    sub.add_parser("scope-single", help="arm a single acquisition").set_defaults(
        func=cmd_scope_single
    )
    sub.add_parser("scope-autoscale", help="run autoscale").set_defaults(
        func=cmd_scope_autoscale
    )

    scope_measure = sub.add_parser("scope-measure", help="one scope measurement")
    scope_measure.add_argument("--channel", type=int, default=1, choices=(1, 2, 3, 4))
    scope_measure.add_argument("--item", default="VPP")
    scope_measure.set_defaults(func=cmd_scope_measure)

    scope_wave = sub.add_parser("scope-waveform", help="read a waveform to CSV")
    scope_wave.add_argument("--channel", type=int, default=1, choices=(1, 2, 3, 4))
    scope_wave.add_argument("--csv", type=Path, help="output CSV path")
    scope_wave.set_defaults(func=cmd_scope_waveform)

    scope_shot = sub.add_parser("scope-screenshot", help="save a BMP screenshot")
    scope_shot.add_argument("--path", type=Path, default=Path("scope.bmp"))
    scope_shot.set_defaults(func=cmd_scope_screenshot)

    sub.add_parser(
        "scope-options", help="show configured/reported options"
    ).set_defaults(func=cmd_scope_options)

    sub.add_parser("lcr-id", help="print the LCR meter identity").set_defaults(
        func=cmd_lcr_id
    )
    sub.add_parser(
        "lcr-state", help="dump the LCR meter settings and a reading"
    ).set_defaults(func=cmd_lcr_state)

    lcr_read = sub.add_parser("lcr-read", help="configure and read the LCR meter")
    lcr_read.add_argument("--primary", choices=("L", "C", "R", "Z", "DCR"))
    lcr_read.add_argument("--secondary", choices=("D", "Q", "X", "DEG", "RAD", "ESR"))
    lcr_read.add_argument(
        "--freq", type=frequency_hz, help="test frequency: 100, 120, 1k, 10k, 100k"
    )
    lcr_read.add_argument("--level", type=float, help="test level in V: 0.1, 0.3, 1.0")
    lcr_read.add_argument("--speed", choices=("FAST", "MEDIUM", "SLOW"))
    lcr_read.add_argument("--range", type=int, choices=range(len(RANGES)))
    lcr_read.add_argument("--auto", action="store_true", help="auto range")
    lcr_read.add_argument("--hold", action="store_true", help="hold the current range")
    lcr_read.add_argument("--equivalent", choices=("SER", "PAR"))
    lcr_read.set_defaults(func=cmd_lcr_read)

    sub.add_parser("dmm-read", help="read the multimeter once").set_defaults(
        func=cmd_dmm_read
    )

    dmm_log = sub.add_parser(
        "dmm-log", help="poll the multimeter and print or save the readings"
    )
    dmm_log.add_argument(
        "--seconds", type=float, default=10.0, help="how long to keep polling"
    )
    dmm_log.add_argument(
        "--interval", type=float, default=1.0, help="seconds between readings"
    )
    dmm_log.add_argument("--csv", type=Path, help="write the readings to this CSV")
    dmm_log.set_defaults(func=cmd_dmm_log)

    scope_awg = sub.add_parser("scope-awg", help="read or set the built-in AWG")
    scope_awg.add_argument("--channel", type=int, default=1, choices=(1, 2))
    scope_awg.add_argument("--function")
    scope_awg.add_argument("--frequency", type=float)
    scope_awg.add_argument("--amplitude", type=float)
    scope_awg.add_argument("--offset", type=float)
    scope_awg.add_argument("--on", action="store_true")
    scope_awg.add_argument("--off", action="store_true")
    scope_awg.set_defaults(func=cmd_scope_awg)

    scope_la = sub.add_parser("scope-la", help="read or set the logic analyzer")
    scope_la.add_argument("--on", action="store_true")
    scope_la.add_argument("--off", action="store_true")
    scope_la.add_argument("--digital", type=int, choices=range(16))
    scope_la.add_argument("--display", action="store_true")
    scope_la.add_argument("--hide", action="store_true")
    scope_la.add_argument("--label")
    scope_la.set_defaults(func=cmd_scope_la)

    psu_set = sub.add_parser("psu-set", help="set supply setpoints")
    psu_set.add_argument("--channel", type=int, default=1, choices=(1, 2, 3))
    psu_set.add_argument("--volts", type=float)
    psu_set.add_argument("--amps", type=float)
    psu_set.add_argument("--ovp", type=float)
    psu_set.add_argument("--ocp", type=float)
    psu_set.add_argument("--on", action="store_true", help="enable the output")
    psu_set.add_argument(
        "--keep-on", action="store_true", help="leave the output on after exit"
    )
    psu_set.set_defaults(func=cmd_psu_set)

    sub.add_parser("psu-off", help="turn all outputs off").set_defaults(
        func=cmd_psu_off
    )

    load_set = sub.add_parser("load-set", help="set the load mode and level")
    load_set.add_argument("--mode", default="CC", choices=("CC", "CV", "CR", "CW"))
    load_set.add_argument("--level", type=float, required=True)
    load_set.add_argument("--vlim", type=float)
    load_set.add_argument("--ilim", type=float)
    load_set.add_argument("--on", action="store_true", help="enable the input")
    load_set.add_argument("--keep-on", action="store_true")
    load_set.set_defaults(func=cmd_load_set)

    sub.add_parser("load-off", help="switch the load input off").set_defaults(
        func=cmd_load_off
    )

    sweep = sub.add_parser("sweep", help="voltage sweep with optional CC load")
    sweep.add_argument("--channel", type=int, default=1, choices=(1, 2, 3))
    sweep.add_argument("--start", type=float, default=0.0)
    sweep.add_argument("--stop", type=float, default=5.0)
    sweep.add_argument("--step", type=float, default=1.0)
    sweep.add_argument("--settle", type=float, default=0.3)
    sweep.add_argument(
        "--load-level", type=float, help="CC current for the electronic load"
    )
    sweep.set_defaults(func=cmd_sweep)

    limits = sub.add_parser(
        "limits", help="energise briefly and report mode/trip state"
    )
    limits.add_argument("--channel", type=int, default=1, choices=(1, 2, 3))
    limits.add_argument("--volts", type=float, required=True)
    limits.add_argument("--amps", type=float, required=True)
    limits.add_argument("--ovp", type=float)
    limits.add_argument("--ocp", type=float)
    limits.set_defaults(func=cmd_limits)

    return parser


def _resolve_names(args: argparse.Namespace, bench: BenchConfig) -> None:
    """Fill the role names from the inventory defaults."""
    args.bench = bench
    if args.command == "list":
        return
    if args.command in {"psu-set", "psu-off", "sweep", "limits", "id", "state"}:
        args.psu = args.psu or bench.default_for("psu")
    if args.command in {"load-set", "load-off", "sweep", "id", "state"}:
        args.load = args.load or bench.default_for("load")
    if args.command.startswith("scope-"):
        args.scope = args.scope or bench.default_for("scope")
    if args.command.startswith("lcr-"):
        args.lcr = args.lcr or bench.default_for("lcr")
    if args.command.startswith("dmm-"):
        args.dmm = args.dmm or bench.default_for("dmm")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        bench = load_bench_config(args.config)
        _resolve_names(args, bench)
        return int(args.func(args))
    except (LinkError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
