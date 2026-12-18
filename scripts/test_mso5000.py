"""Offline tests for the MSO5000 family driver."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from drivers.mso5000 import Mso5000


class FakeTransport:
    def __init__(self) -> None:
        self.writes: list[str] = []
        self.resource = "TCPIP0::127.0.0.1::1::SOCKET"
        self.values = {
            ":CHANnel1:DISPlay?": "1",
            ":CHANnel1:SCALe?": "0.5",
            ":CHANnel1:OFFSet?": "0.1",
            ":CHANnel1:COUPling?": "DC",
            ":CHANnel1:PROBe?": "10",
            ":TIMebase:MAIN:SCALe?": "1e-6",
            ":TIMebase:MAIN:OFFSet?": "0",
            ":TRIGger:STATus?": "AUTO",
            ":ACQuire:TYPE?": "NORM",
            ":ACQuire:SRATe?": "8e9",
            ":ACQuire:MDEPth?": "1000",
            ":WAVeform:XINCrement?": "1e-8",
            ":WAVeform:XORigin?": "-5e-6",
            ":WAVeform:XREFerence?": "0",
            ":WAVeform:YINCrement?": "0.1",
            ":WAVeform:YORigin?": "0",
            ":WAVeform:YREFerence?": "128",
            ":SOURce1:FUNCtion?": "SIN",
            ":SOURce1:FREQuency?": "1000",
            ":SOURce1:VOLTage?": "0.5",
            ":SOURce1:VOLTage:OFFSet?": "0",
            ":SOURce1:OUTPut?": "0",
            ":LA:STATe?": "0",
            ":LA:SIZE?": "MED",
            ":LA:POD1:THReshold?": "3.3",
            ":LA:DIGital:DISPlay? D0": "1",
            ":LA:DIGital:LABel? D0": "ACK",
            ":LA:DIGital:POSition? D0": "3",
            ":BUS1:MODE?": "PAR",
            ":BUS1:DISPlay?": "0",
            ":SYSTem:OPTion:STATus? AWG": "0",
        }

    def close(self) -> None:
        pass

    def write(self, command: str) -> None:
        self.writes.append(command)

    def query(self, command: str, timeout: float | None = None) -> str:
        if command.upper() == ":MEASURE:ITEM? VPP,CHANNEL1":
            return "1.2"
        if command.upper() == ":MEASURE:ITEM? FREQUENCY,CHANNEL1":
            return "9.9E+37"
        return self.values[command]

    def query_float(self, command: str) -> float:
        return float(self.query(command))

    def query_bool(self, command: str) -> bool:
        return self.query(command) in {"1", "ON"}

    def query_int(self, command: str) -> int:
        return round(self.query_float(command))

    def query_binary(self, command: str, **kwargs: object) -> bytes:
        if command == ":DISPlay:DATA?":
            return b"BMfake"
        return b"\x80\x81"


class MsoTests(unittest.TestCase):
    def test_model_table(self) -> None:
        scope = Mso5000(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "MSO5074",
            verify_model=False,
        )
        self.assertEqual(scope.channel_count, 4)
        with self.assertRaises(ValueError):
            Mso5000("TCPIP0::127.0.0.1::1::SOCKET", "MSO9999", verify_model=False)

    def test_channel_and_measurement_commands(self) -> None:
        scope = Mso5000(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "MSO5074",
            verify_model=False,
        )
        fake = FakeTransport()
        scope.transport = fake  # type: ignore[assignment]
        state = scope.set_channel(1, display=True, scale=0.5, offset=0.1, probe=10)
        self.assertEqual(state.channel, 1)
        self.assertEqual(state.scale, 0.5)
        self.assertIn(":CHANnel1:SCALe 0.5", fake.writes)
        self.assertEqual(scope.measure("VPP", 1), 1.2)
        self.assertIsNone(scope.measure("FREQuency", 1))

    def test_channel_scale_allows_probe_attenuation(self) -> None:
        scope = Mso5000(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "MSO5074",
            verify_model=False,
        )
        fake = FakeTransport()
        scope.transport = fake  # type: ignore[assignment]
        scope.set_channel(1, scale=100.0, probe=100.0)
        probe_index = fake.writes.index(":CHANnel1:PROBe 100")
        scale_index = fake.writes.index(":CHANnel1:SCALe 100")
        self.assertLess(probe_index, scale_index)

    def test_options_and_awg(self) -> None:
        scope = Mso5000(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "MSO5074",
            options=("AWG", "PLA2216"),
            verify_model=False,
        )
        fake = FakeTransport()
        scope.transport = fake  # type: ignore[assignment]
        self.assertTrue(scope.has_option("awg"))
        self.assertTrue(scope.has_option("PLA2216"))
        self.assertFalse(scope.has_option("PWR"))
        state = scope.awg_state(1)
        self.assertEqual(state.function, "SIN")
        self.assertEqual(state.frequency, 1000.0)
        scope.set_awg_output(1, True)
        self.assertIn(":SOURce1:OUTPut ON", fake.writes)

    def test_logic_analyzer_and_bus(self) -> None:
        scope = Mso5000(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "MSO5074",
            verify_model=False,
        )
        fake = FakeTransport()
        scope.transport = fake  # type: ignore[assignment]
        channel = scope.digital_channel(0)
        self.assertEqual(channel.label, "ACK")
        self.assertEqual(channel.position, 3)
        scope.set_logic_analyzer(True)
        scope.set_digital_channel(0, display=False, label="NACK")
        self.assertIn(":LA:DIGital:DISPlay D0,OFF", fake.writes)
        self.assertIn(':LA:DIGital:LABel D0,"NACK"', fake.writes)
        self.assertEqual(scope.bus_mode(1), "PAR")

    def test_waveform_and_screenshot(self) -> None:
        scope = Mso5000(
            "TCPIP0::127.0.0.1::1::SOCKET",
            "MSO5074",
            verify_model=False,
        )
        fake = FakeTransport()
        scope.transport = fake  # type: ignore[assignment]
        wave = scope.waveform(1)
        self.assertEqual(len(wave.voltage), 2)
        self.assertAlmostEqual(wave.voltage[0], (0x80 - 128) * 0.1)
        self.assertAlmostEqual(wave.time[0], -5e-6)
        with tempfile.TemporaryDirectory() as folder:
            target = scope.screenshot(Path(folder) / "shot.bmp")
            self.assertEqual(target.read_bytes(), b"BMfake")


if __name__ == "__main__":
    unittest.main()
