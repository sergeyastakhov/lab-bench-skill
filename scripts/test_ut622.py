"""Offline tests for the UT622 family driver.

The meter answers with units inside the reply (``1kHz``, ``10 %``), silently
ignores unsupported settings and reports the comparator verdict as a third
field; these are the parts that break silently, so they are tested without
hardware.
"""

from __future__ import annotations

import unittest

from drivers.ut622 import MODELS, RANGES, Ut622
from transport import InstrumentError


class FakeTransport:
    """Answers the documented queries and records every command."""

    def __init__(self) -> None:
        self.commands: list[str] = []
        self.resource = "ASRL7::INSTR"
        self.values = {
            ":FUNC:IMPA?": "C",
            ":FUNC:IMPB?": "D",
            ":FUNC:EQU?": "SER",
            ":FUNC:RANG?": "R2",
            ":FUNC:RANG:AUTO?": "AUTO",
            ":FREQ?": "10kHz",
            ":VOLT?": "0.3V",
            ":APER?": "MED",
            ":TRIG:SOUR?": "AUTO",
            ":COMP?": "1",
            ":COMP:TOL?": "10 %",
            ":COMP:NOM?": "1.000000e-06",
            ":COMP:ALAR?": "PASS",
            ":COMP:ALAR:SOUN?": "LONG",
            ":COMP:COUN?": "0",
            ":FETC?": "+1.234000e-06,+2.000000e-02,N",
            "*TRG": "-1.500000e-07,+3.300000e-01,1",
        }

    def close(self) -> None:
        pass

    def write(self, command: str) -> None:
        self.commands.append(command)

    def query(self, command: str, timeout: float | None = None) -> str:
        self.commands.append(command)
        return self.values[command]

    def query_float(self, command: str) -> float:
        return float(self.query(command))


def meter(model: str = "UT622C") -> Ut622:
    instrument = Ut622("ASRL7::INSTR", model, verify_model=False)
    instrument.transport = FakeTransport()
    return instrument


class ModelTests(unittest.TestCase):
    def test_the_model_decides_the_frequency_range(self) -> None:
        """The UT622A stops at 10 kHz; the C and E go to 100 kHz."""
        self.assertEqual(MODELS["UT622A"].frequencies, (100.0, 120.0, 1e3, 10e3))
        self.assertEqual(MODELS["UT622C"].frequencies, (100.0, 120.0, 1e3, 10e3, 100e3))
        self.assertEqual(len(MODELS["UT622E"].frequencies), 5)

    def test_dcr_is_an_ut622e_feature(self) -> None:
        """The manual marks DCR for the UT622E only."""
        self.assertFalse(MODELS["UT622C"].dcr)
        self.assertTrue(MODELS["UT622E"].dcr)

    def test_an_unknown_model_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            Ut622("ASRL7::INSTR", "UT622Z", verify_model=False)

    def test_the_options_query_is_skipped(self) -> None:
        """The meter has no ``*OPT?``; asking would cost a timeout on connect."""
        self.assertFalse(Ut622.supports_options_query)
        self.assertEqual(meter().options, ())


class ReadingTests(unittest.TestCase):
    def test_a_reading_carries_both_values_and_the_verdict(self) -> None:
        reading = meter().reading()

        self.assertAlmostEqual(reading.primary, 1.234e-06)
        self.assertAlmostEqual(reading.secondary, 2.0e-02)
        self.assertEqual(reading.compare, "N")

    def test_a_trigger_returns_the_comparator_verdict(self) -> None:
        """``*TRG`` is a trigger plus fetch; it works in single-trigger mode."""
        reading = meter().trigger()

        self.assertAlmostEqual(reading.primary, -1.5e-07)
        self.assertEqual(reading.compare, "1")

    def test_a_broken_reading_is_reported_by_name(self) -> None:
        instrument = meter()
        instrument.transport.values[":FETC?"] = "garbage"

        with self.assertRaises(InstrumentError):
            instrument.reading()


class ConfigurationTests(unittest.TestCase):
    def test_queries_parse_units(self) -> None:
        instrument = meter()

        self.assertEqual(instrument.primary(), "C")
        self.assertEqual(instrument.secondary(), "D")
        self.assertEqual(instrument.equivalent(), "SER")
        self.assertAlmostEqual(instrument.frequency(), 10e3)
        self.assertAlmostEqual(instrument.level(), 0.3)
        self.assertEqual(instrument.speed(), "MED")
        self.assertEqual(instrument.range_index(), 2)
        self.assertAlmostEqual(instrument.range_ohm(), 1e3)
        self.assertEqual(instrument.auto_range(), "AUTO")
        self.assertEqual(instrument.trigger_source(), "AUTO")

    def test_measure_sets_parameters_and_then_triggers(self) -> None:
        """The order matters: parameters first, then the signal, then one trigger."""
        instrument = meter()

        instrument.measure(
            primary="C",
            secondary="D",
            frequency=1000,
            level=1.0,
            speed="FAST",
            range_index=2,
            auto_range=True,
        )

        self.assertEqual(
            instrument.transport.commands,
            [
                ":FUNC:IMPA C",
                ":FUNC:IMPB D",
                ":FREQ 1000",
                ":VOLT 1.0",
                ":APER FAST",
                ":FUNC:RANG 2",
                ":FUNC:RANG:AUTO ON",
                "*TRG",
            ],
        )

    def test_the_voltage_token_must_be_exact(self) -> None:
        """The meter ignores a bare ``1`` and keeps the old level."""
        instrument = meter()

        instrument.set_level(1.0)

        self.assertEqual(instrument.transport.commands, [":VOLT 1.0"])

    def test_the_comparator_family(self) -> None:
        instrument = meter()

        self.assertTrue(instrument.compare_state())
        self.assertAlmostEqual(instrument.tolerance(), 10.0)
        self.assertAlmostEqual(instrument.nominal(), 1e-06)
        self.assertEqual(instrument.alarm(), "PASS")
        self.assertEqual(instrument.alarm_sound(), "LONG")
        self.assertFalse(instrument.counter())

        instrument.set_compare(True)
        instrument.set_tolerance(5)
        instrument.set_alarm("FAIL")
        self.assertEqual(
            instrument.transport.commands[-3:],
            [":COMP ON", ":COMP:TOL 5", ":COMP:ALAR FAIL"],
        )


class GuardTests(unittest.TestCase):
    """A value the meter would silently ignore must fail before it is sent."""

    def test_a_frequency_the_model_lacks_is_refused(self) -> None:
        instrument = meter("UT622A")

        with self.assertRaises(ValueError):
            instrument.set_frequency(100e3)
        self.assertEqual(instrument.transport.commands, [])

    def test_a_level_outside_the_three_is_refused(self) -> None:
        instrument = meter()

        with self.assertRaises(ValueError):
            instrument.set_level(0.5)
        self.assertEqual(instrument.transport.commands, [])

    def test_dcr_is_refused_on_models_without_it(self) -> None:
        instrument = meter("UT622C")

        with self.assertRaises(ValueError):
            instrument.set_primary("DCR")
        self.assertEqual(instrument.transport.commands, [])

    def test_an_unknown_parameter_is_refused(self) -> None:
        instrument = meter()

        with self.assertRaises(ValueError):
            instrument.set_secondary("THETA")

    def test_a_range_outside_the_table_is_refused(self) -> None:
        instrument = meter()

        with self.assertRaises(ValueError):
            instrument.set_range(len(RANGES))
        self.assertEqual(instrument.transport.commands, [])

    def test_a_tolerance_outside_one_to_twenty_is_refused(self) -> None:
        instrument = meter()

        with self.assertRaises(ValueError):
            instrument.set_tolerance(25)
        self.assertEqual(instrument.transport.commands, [])

    def test_the_meter_has_no_error_queue(self) -> None:
        """Unsupported commands are ignored, so the queue is always empty."""
        self.assertEqual(meter().errors(), [])


if __name__ == "__main__":
    unittest.main()
