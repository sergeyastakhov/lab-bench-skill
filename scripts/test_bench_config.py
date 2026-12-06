"""Offline tests for the bench inventory loader and resource normalisation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from bench_config import load_bench_config
from drivers import available_drivers, load_driver
from drivers.dp800 import Dp800
from transport import normalize_resource


class ConfigTests(unittest.TestCase):
    def test_default_inventory(self) -> None:
        config = load_bench_config()
        self.assertEqual(config.default_for("psu"), "dp832")
        self.assertEqual(config.default_for("load"), "dl3031a")
        self.assertEqual(config.default_for("scope"), "mso5074")
        self.assertEqual(config.instrument("dp832").driver, "dp800")
        self.assertEqual(config.instrument("dp832").model, "DP832")
        self.assertIn("::SOCKET", config.instrument("dp832").resource)
        self.assertIn("AWG", config.instrument("mso5074").options)
        self.assertIn("PLA2216", config.instrument("mso5074").options)

    def test_unknown_instrument_names_available(self) -> None:
        config = load_bench_config()
        with self.assertRaises(ValueError) as raised:
            config.instrument("missing")
        self.assertIn("available", str(raised.exception))

    def test_unknown_role(self) -> None:
        config = load_bench_config()
        with self.assertRaises(ValueError):
            config.default_for("multimeter")

    def test_missing_file(self) -> None:
        with self.assertRaises(ValueError):
            load_bench_config(Path(tempfile.gettempdir()) / "no-such-bench.json")

    def test_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bench.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_bench_config(path)

    def test_unknown_driver_is_rejected_by_factory(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bench.json"
            path.write_text(
                json.dumps(
                    {
                        "instruments": {
                            "x": {
                                "driver": "scope",
                                "model": "X",
                                "resource": "TCPIP0::1::2::SOCKET",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            config = load_bench_config(path)
            self.assertEqual(config.instrument("x").driver, "scope")
            with self.assertRaises(ValueError):
                load_driver("scope")

    def test_missing_model_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bench.json"
            path.write_text(
                json.dumps(
                    {
                        "instruments": {
                            "x": {
                                "driver": "dp800",
                                "resource": "TCPIP0::1::2::SOCKET",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises((TypeError, ValueError)):
                load_bench_config(path)

    def test_default_points_at_unknown_instrument(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bench.json"
            path.write_text(
                json.dumps(
                    {
                        "defaults": {"psu": "missing"},
                        "instruments": {
                            "dp832": {
                                "driver": "dp800",
                                "model": "DP832",
                                "resource": "TCPIP0::1::2::SOCKET",
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_bench_config(path)


class DriverTests(unittest.TestCase):
    def test_builtin_drivers_are_found_by_name(self) -> None:
        self.assertIs(load_driver("dp800"), Dp800)
        self.assertIn("dl3000", available_drivers())

    def test_invalid_driver_name_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            load_driver("../dp800")


class ResourceTests(unittest.TestCase):
    def test_bare_host_becomes_socket(self) -> None:
        self.assertEqual(
            normalize_resource("192.168.1.90"),
            "TCPIP0::192.168.1.90::5555::SOCKET",
        )

    def test_full_resource_is_unchanged(self) -> None:
        resource = "USB0::0x1AB1::0x0E11::DP8A000000001::INSTR"
        self.assertEqual(normalize_resource(resource), resource)


if __name__ == "__main__":
    unittest.main()
