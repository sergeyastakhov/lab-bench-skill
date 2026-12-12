"""Offline tests for the APPA 100 family driver and its serial link.

The frames used here are real ones: the meter was polled on the bench and the
answers were copied byte for byte. What is worth testing without hardware is the
decoding (units, decimal point, sign, overload, sub-display), the checksum, the
request that goes out, and the CH340 wake fallback in the link.
"""

from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import patch

from drivers.appa100 import FRAME_SIZE, REQUEST, Appa100, parse_frame
from serial_link import SerialLink, port_from_resource
from transport import InstrumentError, LinkError

#: DC volts, 4.997 V on the 20 V range, taken from the bench.
VOLTAGE_DC = bytes.fromhex("55 55 00 0e 01 01 00 01 85 13 00 0b 01 00 00 00 00 00 5f")
#: AC volts on the 2 V range with the probes open: 0.0389 V and 0.0 Hz.
VOLTAGE_AC = bytes.fromhex("55 55 00 0e 01 00 00 00 85 01 00 0c 01 00 00 00 79 02 c7")
#: Same frame after the reading dropped to 0.0386 V: only the digits changed.
VOLTAGE_AC_OLD = bytes.fromhex(
    "55 55 00 0e 01 00 00 00 82 01 00 0c 01 00 00 00 79 02 c4"
)
#: Ohms with the probes open: the meter sends the top of the 20 MOhm range.
OHMS_OPEN = bytes.fromhex("55 55 00 0e 03 00 00 05 20 4e 00 63 01 00 00 00 00 00 92")
#: 50.14 mV from the supply, 200 mV range, milli-volts as the unit.
MILLIVOLTS_DC = bytes.fromhex(
    "55 55 00 0e 02 01 00 01 96 13 00 12 01 00 00 00 00 00 78"
)


def frame(
    *,
    mode: str = "0101",
    range_byte: int = 0x00,
    raw: int = 0,
    unit: int = 1,
    point: int = 3,
    sub_raw: int = 0,
    sub_unit: int = 0,
    sub_point: int = 1,
) -> bytes:
    """Build a frame the way the meter lays it out, checksum included."""
    state = (unit << 3) | point
    sub_state = (sub_unit << 3) | sub_point
    payload = bytearray(b"\x55\x55\x00\x0e")
    payload += bytes.fromhex(mode)
    payload += b"\x00"
    payload.append(range_byte)
    payload += raw.to_bytes(3, "little", signed=True)
    payload.append(state)
    payload += b"\x01"
    payload += sub_raw.to_bytes(3, "little", signed=True)
    payload.append(sub_state)
    payload += b"\x00"
    payload.append(sum(payload) & 0xFF)
    return bytes(payload)


class ParseTests(unittest.TestCase):
    def test_dc_volts_carry_value_mode_and_range(self) -> None:
        reading = parse_frame(VOLTAGE_DC)

        self.assertEqual(reading.mode.name, "V DC")
        self.assertEqual(reading.mode.code, "0101")
        self.assertFalse(reading.mode.is_ac)
        self.assertEqual(reading.unit, "V")
        self.assertAlmostEqual(reading.value, 4.997)
        self.assertAlmostEqual(reading.value_si, 4.997)
        self.assertEqual(reading.displayed, "4.997")
        self.assertEqual(reading.range_name, "20 V")
        self.assertTrue(reading.auto_range)
        self.assertFalse(reading.overload)

    def test_ac_volts_are_marked_as_ac(self) -> None:
        """The mode travels with the reading: a DC value taken in AC is wrong."""
        reading = parse_frame(VOLTAGE_AC)

        self.assertEqual(reading.mode.name, "V AC")
        self.assertTrue(reading.mode.is_ac)
        self.assertAlmostEqual(reading.value, 0.0389)
        self.assertAlmostEqual(reading.sub_value, 0.0)
        self.assertEqual(reading.sub_unit, "Hz")

    def test_the_checksum_is_the_sum_of_the_first_eighteen_bytes(self) -> None:
        good = bytearray(VOLTAGE_AC)
        self.assertEqual(sum(good[:18]) & 0xFF, good[18])

        good[18] = (good[18] + 1) & 0xFF

        with self.assertRaises(InstrumentError) as caught:
            parse_frame(bytes(good))
        self.assertIn("checksum", str(caught.exception))

    def test_a_frame_of_the_wrong_length_is_refused(self) -> None:
        with self.assertRaises(InstrumentError):
            parse_frame(VOLTAGE_DC[:12])

    def test_a_frame_without_the_header_is_refused(self) -> None:
        broken = bytearray(VOLTAGE_DC)
        broken[0] = 0xAA

        with self.assertRaises(InstrumentError):
            parse_frame(bytes(broken))

    def test_a_negative_value_keeps_its_sign(self) -> None:
        reading = parse_frame(
            frame(mode="0101", range_byte=0x00, raw=-1234, unit=1, point=4)
        )

        self.assertAlmostEqual(reading.value, -0.1234)
        self.assertEqual(reading.displayed, "-0.1234")

    def test_a_negative_value_without_a_decimal_point(self) -> None:
        """Point zero is a plain integer; the sign still comes from the 24-bit field."""
        reading = parse_frame(
            frame(mode="0601", range_byte=0x01, raw=-2, unit=3, point=0)
        )

        self.assertAlmostEqual(reading.value, -2.0)
        self.assertEqual(reading.displayed, "-2")
        self.assertEqual(reading.range_name, "10 A")

    def test_millivolts_are_scaled_to_volts_in_the_si_value(self) -> None:
        reading = parse_frame(
            frame(mode="0201", range_byte=0x01, raw=1234, unit=2, point=2)
        )

        self.assertEqual(reading.mode.name, "mV DC")
        self.assertEqual(reading.unit, "mV")
        self.assertAlmostEqual(reading.value, 12.34)
        self.assertAlmostEqual(reading.value_si, 0.01234)
        self.assertEqual(reading.range_name, "200 mV")

    def test_kilo_ohms_are_scaled_to_ohms(self) -> None:
        reading = parse_frame(
            frame(mode="0300", range_byte=0x02, raw=1234, unit=11, point=2)
        )

        self.assertAlmostEqual(reading.value, 12.34)
        self.assertAlmostEqual(reading.value_si, 12340.0)
        self.assertEqual(reading.range_name, "20 kOhm")

    def test_an_open_circuit_in_ohms_reads_as_an_overload(self) -> None:
        """Copied from the bench: open probes on the 20 MOhm range show OL."""
        reading = parse_frame(OHMS_OPEN)

        self.assertEqual(reading.mode.name, "Ohm")
        self.assertEqual(reading.range_name, "20 MOhm")
        self.assertEqual(reading.unit, "MOhm")
        self.assertTrue(reading.overload)
        self.assertIsNone(reading.value)
        self.assertIsNone(reading.value_si)
        self.assertEqual(reading.displayed, "OL")

    def test_millivolts_come_through_as_millivolts(self) -> None:
        """50.14 mV on the 200 mV range: the unit is in the frame, not in the value."""
        reading = parse_frame(MILLIVOLTS_DC)

        self.assertEqual(reading.mode.name, "mV DC")
        self.assertEqual(reading.range_name, "200 mV")
        self.assertEqual(reading.unit, "mV")
        self.assertAlmostEqual(reading.value, 50.14)
        # Exactly 0.05014, not the binary tail the multiply would leave behind.
        self.assertEqual(reading.value_si, 0.05014)
        self.assertFalse(reading.overload)

    def test_the_top_of_the_range_reads_as_an_overload(self) -> None:
        """The protocol has no OL bit: the display shows the top of the range."""
        reading = parse_frame(
            frame(mode="0101", range_byte=0x01, raw=20000, unit=1, point=3)
        )

        self.assertTrue(reading.overload)
        self.assertIsNone(reading.value)
        self.assertIsNone(reading.value_si)
        self.assertEqual(reading.displayed, "OL")
        self.assertEqual(reading.range_name, "20 V")

    def test_a_manual_range_is_reported_as_manual(self) -> None:
        reading = parse_frame(
            frame(mode="0101", range_byte=0x82, raw=1234, unit=1, point=3)
        )

        self.assertFalse(reading.auto_range)
        self.assertEqual(reading.range_name, "200 V")

    def test_an_unknown_mode_is_reported_but_not_invented(self) -> None:
        reading = parse_frame(frame(mode="0a00", raw=100, unit=1, point=2))

        self.assertEqual(reading.mode.name, "mode 0a00")
        self.assertEqual(reading.range_name, "")

    def test_the_payload_carries_what_a_log_needs(self) -> None:
        payload = parse_frame(VOLTAGE_DC).as_dict()

        self.assertEqual(payload["mode"], "V DC")
        self.assertEqual(payload["unit"], "V")
        self.assertAlmostEqual(payload["value"], 4.997)
        self.assertFalse(payload["overload"])
        self.assertTrue(payload["raw"].startswith("55 55 00 0e"))


class FakePort:
    """Stands in for a pyserial port: records writes, replays answers."""

    def __init__(self, answers: list[bytes] | None = None) -> None:
        self.answers = list(answers or [])
        self.written: list[bytes] = []
        self.baudrate = 9600
        self.timeout = 1.0
        self.closed = False
        self._buffer = b""

    def write(self, data: bytes) -> None:
        self.written.append(bytes(data))
        if self.answers:
            self._buffer += self.answers.pop(0)

    def flush(self) -> None:
        pass

    def reset_input_buffer(self) -> None:
        self._buffer = b""

    def read(self, count: int) -> bytes:
        chunk, self._buffer = self._buffer[:count], self._buffer[count:]
        return chunk

    def close(self) -> None:
        self.closed = True


def appa(answers: list[bytes] | None = None, attempts: int = 2) -> Appa100:
    """A driver over a fake port, no hardware and no real serial link."""
    port = FakePort(answers)
    link = SerialLink("COM8", factory=lambda *_: port)
    instrument = Appa100("COM8", link=link, attempts=attempts)
    instrument.link.open()
    return instrument


class DriverTests(unittest.TestCase):
    def test_the_request_is_the_five_documented_bytes(self) -> None:
        port = FakePort([VOLTAGE_DC])
        link = SerialLink("COM8", factory=lambda *_: port)
        instrument = Appa100("COM8", link=link)
        instrument.link.open()

        instrument.read()

        self.assertEqual(port.written, [REQUEST])
        self.assertEqual(REQUEST, bytes((0x55, 0x55, 0x00, 0x00, 0xAA)))
        self.assertEqual(len(VOLTAGE_DC), FRAME_SIZE)

    def test_one_reading_is_decoded(self) -> None:
        reading = appa([VOLTAGE_DC]).read()

        self.assertAlmostEqual(reading.value, 4.997)

    def test_a_short_answer_is_asked_for_again(self) -> None:
        port = FakePort([VOLTAGE_DC[:5], VOLTAGE_DC])
        link = SerialLink("COM8", factory=lambda *_: port)
        instrument = Appa100("COM8", link=link)
        instrument.link.open()

        reading = instrument.read()

        self.assertAlmostEqual(reading.value, 4.997)
        self.assertEqual(len(port.written), 2)

    def test_silence_is_an_error_not_a_zero(self) -> None:
        """A silent meter must not look like a measurement of nothing."""
        with self.assertRaises(InstrumentError) as caught:
            appa([]).read()
        self.assertIn("no complete", str(caught.exception))

    def test_the_identity_names_the_port_and_the_protocol(self) -> None:
        identity = appa().idn

        self.assertIn("APPA 109N", identity)
        self.assertIn("COM8", identity)
        self.assertIn("WinDMM", identity)

    def test_the_context_manager_closes_the_link(self) -> None:
        port = FakePort([VOLTAGE_DC])
        link = SerialLink("COM8", factory=lambda *_: port)
        with Appa100("COM8", link=link) as instrument:
            instrument.read()

        self.assertTrue(port.closed)


class LinkTests(unittest.TestCase):
    def test_a_plain_open_is_enough_when_the_adapter_agrees(self) -> None:
        attempts: list[int] = []

        def factory(port: str, baudrate: int, timeout: float) -> FakePort:
            attempts.append(baudrate)
            return FakePort()

        link = SerialLink("COM8", factory=factory)
        link.open()

        self.assertEqual(attempts, [9600])

    def test_a_refused_open_falls_back_to_the_wake_rate(self) -> None:
        """The CH340 rejects reapplying its own rate; a different rate then 9600 works."""
        attempts: list[int] = []
        port = FakePort()

        def factory(_port: str, baudrate: int, _timeout: float) -> FakePort:
            attempts.append(baudrate)
            if baudrate == 9600:
                raise LinkError("device not working")
            port.baudrate = baudrate
            return port

        link = SerialLink("COM8", factory=factory)
        link.open()

        self.assertEqual(attempts, [9600, SerialLink.WAKE_BAUD])
        self.assertEqual(port.baudrate, 9600)

    def test_both_opens_failing_is_reported(self) -> None:
        def factory(_port: str, _baudrate: int, _timeout: float) -> Any:
            raise LinkError("no port")

        link = SerialLink("COM8", factory=factory)

        with self.assertRaises(LinkError) as caught:
            link.open()
        self.assertIn("COM8", str(caught.exception))

    def test_a_baud_rate_switch_that_fails_is_reported(self) -> None:
        class Stubborn:
            """A port that opens at the wake rate but refuses the switch."""

            def __init__(self) -> None:
                self._baudrate = 19200
                self.closed = False

            @property
            def baudrate(self) -> int:
                return self._baudrate

            @baudrate.setter
            def baudrate(self, value: int) -> None:
                raise LinkError("cannot change rate")

            def write(self, data: bytes) -> None:
                pass

            def flush(self) -> None:
                pass

            def reset_input_buffer(self) -> None:
                pass

            def read(self, count: int) -> bytes:
                return b""

            def close(self) -> None:
                self.closed = True

        def factory(_port: str, baudrate: int, _timeout: float) -> Stubborn:
            if baudrate == 9600:
                raise LinkError("device not working")
            return Stubborn()

        with self.assertRaises(LinkError) as caught:
            SerialLink("COM8", factory=factory).open()
        self.assertIn("cannot switch", str(caught.exception))

    def test_on_windows_the_pyvisa_spelling_becomes_a_com_port(self) -> None:
        """CI runs on Linux, so the platform branch is pinned, not inherited."""
        with patch("serial_link._is_windows", return_value=True):
            self.assertEqual(port_from_resource("ASRL8::INSTR"), "COM8")
            self.assertEqual(port_from_resource(" asrl3::instr "), "COM3")
            self.assertEqual(port_from_resource("COM8"), "COM8")

    def test_elsewhere_an_asrl_name_asks_for_the_real_port(self) -> None:
        """No portable mapping exists: ASRL8 says nothing about /dev/ttyUSB0."""
        with (
            patch("serial_link._is_windows", return_value=False),
            self.assertRaises(LinkError) as caught,
        ):
            port_from_resource("ASRL8::INSTR")

        self.assertIn("/dev/ttyUSB0", str(caught.exception))
        with patch("serial_link._is_windows", return_value=False):
            self.assertEqual(port_from_resource("/dev/ttyUSB0"), "/dev/ttyUSB0")


if __name__ == "__main__":
    unittest.main()
