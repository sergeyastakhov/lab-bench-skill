"""Offline tests for the SCPI drivers against a fake SCPI socket.

Run from this folder::

    python -m unittest discover -s . -p "test_*.py"

No hardware, no pytest, no network outside localhost. The fake server mimics the
bench instruments closely enough to cover the driver's error paths: unknown
queries stay silent, writes never answer, ranges are enforced.
"""

from __future__ import annotations

import contextlib
import re
import socket
import threading
import unittest
from unittest.mock import patch

from bench import power_cycle, sweep_supply
from drivers.dl3000 import Dl3000
from drivers.dp800 import Dp800
from transport import InstrumentError, ScpiTimeout

LONG_MODES = {"CURR": "CURRENT", "VOLT": "VOLTAGE", "RES": "RESISTANCE", "POW": "POWER"}


class FakeInstrument:
    """Minimal SCPI server with the same quirks as the real hardware."""

    def __init__(self, idn: str) -> None:
        self.idn = idn
        self.volts = {1: 0.0, 2: 0.0, 3: 0.0}
        self.amps = {1: 0.0, 2: 0.0, 3: 0.0}
        self.output_on = {1: False, 2: False, 3: False}
        self.function = "CC"
        self.function_mode = "FIX"
        self.input_on = False
        self.level = 0.0
        self.limits = {
            "CC": (155.0, 70.0),
            "CV": (155.0, 70.0),
            "CR": (155.0, 70.0),
            "CW": (155.0, 70.0),
        }
        self.von = 0.0
        self.received: list[str] = []

        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(8)
        self.port = self._server.getsockname()[1]
        self._stop = threading.Event()
        threading.Thread(target=self._serve, daemon=True).start()

    # -- server ------------------------------------------------------------
    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _handle(self, client: socket.socket) -> None:
        with client:
            buffer = b""
            while not self._stop.is_set():
                try:
                    chunk = client.recv(4096)
                except OSError:
                    return
                if not chunk:
                    return
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    answer = self._dispatch(line.decode().strip())
                    if answer is not None:
                        client.sendall(answer.encode() + b"\n")

    # -- protocol ----------------------------------------------------------
    def _dispatch(self, command: str) -> str | None:
        self.received.append(command)
        if not command:
            return None
        if command == "*IDN?":
            return self.idn
        if command == "*OPT?":
            return "DP8-LAN" if "DP8" in self.idn else "DL3-LAN"
        if command == "*RST":
            return None
        if "?" in command:
            return self._query(command)
        self._write(command)
        return None

    def _query(self, command: str) -> str | None:
        key = re.sub(r"[?\s]", "", command).upper()
        if key.startswith((":SYSTEM:ERROR", ":SYST:ERR")):
            return '0,"No error"'
        match = re.fullmatch(r":OUTPUT:STATECH(\d)", key)
        if match:
            return "ON" if self.output_on[int(match.group(1))] else "OFF"
        match = re.fullmatch(r":SOURCE(\d):VOLTAGE", key)
        if match:
            return f"{self.volts[int(match.group(1))]:.3f}"
        match = re.fullmatch(r":SOURCE(\d):CURRENT", key)
        if match:
            return f"{self.amps[int(match.group(1))]:.3f}"
        match = re.fullmatch(r":MEASURE:ALLCH(\d)", key)
        if match:
            return "1.0000,2.0000,2.000"
        if key == ":SOURCE:FUNCTION":
            return self.function
        if key == ":SOURCE:FUNCTION:MODE":
            return self.function_mode
        if key in {":INPUT", ":INP"}:
            return "ON" if self.input_on else "OFF"
        match = re.fullmatch(r":SOURCE:(CURRENT|VOLTAGE|RESISTANCE|POWER):LEVEL", key)
        if match:
            return f"{self.level:.4f}"
        match = re.fullmatch(
            r":SOURCE:(CURRENT|VOLTAGE|RESISTANCE|POWER):(VLIM|ILIM)", key
        )
        if match:
            index = 0 if match.group(2) == "VLIM" else 1
            return f"{self.limits[self.function][index]:.4f}"
        if key == ":SOURCE:CURRENT:VON":
            return f"{self.von:.3f}"
        return None

    def _write(self, command: str) -> None:
        key = command.upper()
        if (match := re.fullmatch(r":OUTPUTCH(\d),(ON|OFF)", key.replace(" ", ""))) or (
            match := re.fullmatch(r":OUTPCH(\d),(ON|OFF)", key.replace(" ", ""))
        ):
            self.output_on[int(match.group(1))] = match.group(2) == "ON"
        elif match := re.fullmatch(
            r":APPLYCH(\d),([\d.]+),([\d.]+)", key.replace(" ", "")
        ):
            self.volts[int(match.group(1))] = float(match.group(2))
            self.amps[int(match.group(1))] = float(match.group(3))
        elif match := re.fullmatch(r":SOURCE(\d):VOLTAGE\s+([\d.]+)", key):
            self.volts[int(match.group(1))] = float(match.group(2))
        elif match := re.fullmatch(r":SOURCE(\d):CURRENT\s+([\d.]+)", key):
            self.amps[int(match.group(1))] = float(match.group(2))
        elif match := re.fullmatch(r":SOURCE:FUNCTION\s+(\w+)", key):
            self.function = {
                "CURRENT": "CC",
                "VOLTAGE": "CV",
                "RESISTANCE": "CR",
                "POWER": "CW",
            }[LONG_MODES.get(match.group(1)[:4], match.group(1))]
        elif match := re.fullmatch(r":SOURCE:FUNCTION:MODE\s+(\w+)", key):
            self.function_mode = match.group(1)[:3]
        elif match := re.fullmatch(r":INPUT\s+(ON|OFF)", key):
            self.input_on = match.group(1) == "ON"
        elif match := re.fullmatch(r":SOURCE:(\w+):LEVEL\s+([\d.]+)", key):
            self.level = float(match.group(2))
        elif match := re.fullmatch(r":SOURCE:(\w+):(VLIM|ILIM)\s+([\d.]+)", key):
            index = 0 if match.group(2) == "VLIM" else 1
            values = list(self.limits[self.function])
            values[index] = float(match.group(3))
            self.limits[self.function] = (values[0], values[1])
        elif match := re.fullmatch(r":SOURCE:CURRENT:VON\s+([\d.]+)", key):
            self.von = float(match.group(1))

    def close(self) -> None:
        self._stop.set()
        self._server.close()
        with contextlib.suppress(OSError):
            socket.create_connection(("127.0.0.1", self.port), timeout=0.1).close()


class TransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = FakeInstrument("RIGOL TECHNOLOGIES,DP832,SN-TEST,00.01.14")
        self.psu = Dp800("127.0.0.1", "DP832", port=self.fake.port, timeout=0.2)

    def tearDown(self) -> None:
        self.psu.close()
        self.fake.close()

    def test_identity(self) -> None:
        self.assertEqual(self.psu.model, "DP832")
        self.assertEqual(self.psu.serial, "SN-TEST")
        self.assertEqual(self.psu.firmware, "00.01.14")

    def test_wrong_model_is_refused(self) -> None:
        with self.assertRaises(InstrumentError):
            Dl3000(
                "127.0.0.1",
                "DL3031A",
                port=self.fake.port,
                timeout=0.2,
            )

    def test_roundtrip(self) -> None:
        self.psu.set_voltage(1, 5.0)
        self.assertAlmostEqual(self.psu.voltage(1), 5.0, places=3)
        self.assertFalse(self.psu.output_state(1))

    def test_unknown_query_times_out_and_recovers(self) -> None:
        with self.assertRaises(ScpiTimeout):
            self.psu.query(":BOGUS?")
        self.assertEqual(self.psu.model, "DP832")

    def test_range_guard_sends_nothing(self) -> None:
        before = list(self.fake.received)
        with self.assertRaises(ValueError):
            self.psu.set_voltage(1, 40.0)
        with self.assertRaises(ValueError):
            self.psu.set_current(1, 5.0)
        after = [cmd for cmd in self.fake.received if cmd not in before]
        self.assertEqual(after, [])

    def test_apply_sets_both(self) -> None:
        volts, amps = self.psu.apply(2, 12.0, 0.25)
        self.assertAlmostEqual(volts, 12.0, places=3)
        self.assertAlmostEqual(amps, 0.25, places=3)

    def test_sweep_leaves_outputs_off(self) -> None:
        rows = sweep_supply(self.psu, 1, [0.0, 1.0, 2.0], settle=0.0)
        self.assertEqual([row.setpoint for row in rows], [0.0, 1.0, 2.0])
        self.assertFalse(self.psu.output_state(1))
        self.assertAlmostEqual(rows[0].measured.voltage, 1.0)


class LoadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = FakeInstrument("RIGOL TECHNOLOGIES,DL3031A,SN-LOAD,00.01.05")
        self.load = Dl3000("127.0.0.1", "DL3031A", port=self.fake.port, timeout=0.2)

    def tearDown(self) -> None:
        self.load.close()
        self.fake.close()

    def test_mode_and_level(self) -> None:
        self.load.set_mode("CR")
        self.assertEqual(self.load.mode(), "CR")
        self.assertAlmostEqual(self.load.set_level(100.0, "CR"), 100.0, places=3)

    def test_level_guard(self) -> None:
        with self.assertRaises(ValueError):
            self.load.set_level(80.0, "CC")

    def test_limits_roundtrip(self) -> None:
        volts, amps = self.load.set_limits(30.0, 5.0, "CC")
        self.assertAlmostEqual(volts, 30.0, places=3)
        self.assertAlmostEqual(amps, 5.0, places=3)

    def test_fixed_mode(self) -> None:
        self.assertEqual(self.load.ensure_fixed_mode(), "FIX")

    def test_von_only_in_cc(self) -> None:
        self.assertAlmostEqual(self.load.set_von(1.5, "CC"), 1.5, places=3)
        with self.assertRaises(ValueError):
            self.load.set_von(1.5, "CV")


class TimeoutPolicyTests(unittest.TestCase):
    """A silent server must produce ScpiTimeout, not a wrong answer."""

    def test_silent_server(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        server.listen(2)
        port = server.getsockname()[1]
        accepted: list[socket.socket] = []

        def accept() -> None:
            while True:
                try:
                    client, _ = server.accept()
                except OSError:
                    return
                accepted.append(client)

        threading.Thread(target=accept, daemon=True).start()
        device = Dp800(
            "127.0.0.1",
            "DP832",
            port=port,
            timeout=0.2,
            verify_model=False,
        )
        try:
            with self.assertRaises(ScpiTimeout):
                device.query(":IDN?")
        finally:
            device.close()
            for client in accepted:
                client.close()
            server.close()


class OutputVerificationTests(unittest.TestCase):
    """A channel that stays off must be an error, not a quietly missing voltage."""

    class StubTransport:
        resource = "TCPIP0::stub::5555::SOCKET"

        def __init__(self, accept: bool) -> None:
            self.accept = accept
            self.state = False
            self.writes: list[str] = []

        def close(self) -> None:
            pass

        def write(self, command: str) -> None:
            self.writes.append(command)
            if self.accept and command.startswith(":OUTPut CH1,ON"):
                self.state = True

        def query_bool(self, command: str) -> bool:
            return self.state

    def supply(
        self, accept: bool
    ) -> tuple[Dp800, OutputVerificationTests.StubTransport]:
        psu = Dp800("TCPIP0::stub::5555::SOCKET", "DP832", verify_model=False)
        stub = self.StubTransport(accept)
        psu.transport = stub
        return psu, stub

    def test_a_channel_that_switches_on_is_accepted(self) -> None:
        psu, stub = self.supply(accept=True)

        psu.output(1, True)

        self.assertTrue(stub.state)
        self.assertEqual(stub.writes, [":OUTPut CH1,ON"])

    def test_a_channel_that_stays_off_names_the_protections(self) -> None:
        """A latched OVP/OCP flag leaves the output off without an SCPI error."""
        psu, stub = self.supply(accept=False)

        with self.assertRaises(InstrumentError) as caught:
            psu.output(1, True)

        self.assertIn("did not switch on", str(caught.exception))
        self.assertIn("OVP/OCP", str(caught.exception))
        self.assertFalse(stub.state)


class PowerCycleTests(unittest.TestCase):
    class FakePsu:
        def __init__(self) -> None:
            self.calls: list[tuple] = []

        def limits(self, channel: int) -> tuple[float, float]:
            self.calls.append(("limits", channel))
            return (30.0, 3.0)

        def output(self, channel: int, on: bool) -> None:
            self.calls.append(("output", channel, on))

        def set_voltage(self, channel: int, volts: float) -> float:
            self.calls.append(("set_voltage", channel, volts))
            return volts

        def set_current(self, channel: int, amps: float) -> float:
            self.calls.append(("set_current", channel, amps))
            return amps

    def test_power_cycle_switches_off_before_setpoints(self) -> None:
        psu = self.FakePsu()
        with patch("bench.time.sleep") as sleep:
            power_cycle(psu, channel=1, volts=12.0, amps=0.1)
        self.assertEqual(
            psu.calls,
            [
                ("limits", 1),
                ("output", 1, False),
                ("set_voltage", 1, 12.0),
                ("set_current", 1, 0.1),
                ("output", 1, True),
            ],
        )
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [3.0, 2.5])


class ModelTests(unittest.TestCase):
    """The family driver keeps model-specific limits without touching hardware."""

    def test_dp831_negative_channel(self) -> None:
        psu = Dp800(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "DP831",
            timeout=0.2,
            verify_model=False,
        )
        self.assertEqual(psu.limits(3), (0.0, 2.0))
        self.assertEqual(psu.channels[3].min_voltage, -30.0)
        self.assertEqual(len(psu.channels), 3)

    def test_dp811_dual_range(self) -> None:
        psu = Dp800(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "DP811A",
            timeout=0.2,
            verify_model=False,
        )
        self.assertEqual(psu.limits(1), (20.0, 10.0))
        self.assertEqual(psu.channels[1].ranges[1].key, "P40V")

    def test_dl3021_limits(self) -> None:
        load = Dl3000(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "DL3021",
            timeout=0.2,
            verify_model=False,
        )
        self.assertEqual(load.max_current, 40.0)
        self.assertEqual(load.max_power, 200.0)
        self.assertEqual(load.current_ranges, (4.0, 40.0))

    def test_unsupported_model_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            Dp800("TCPIP0::127.0.0.1::1::SOCKET", "DP999", verify_model=False)


if __name__ == "__main__":
    unittest.main()
