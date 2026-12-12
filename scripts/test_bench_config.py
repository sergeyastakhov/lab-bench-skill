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


class BenchDescriptionTests(unittest.TestCase):
    """Состав стенда - часть конфига, а не кода: другой набор не требует правок в навыке."""

    def test_the_shipped_config_describes_the_bench(self) -> None:
        config = load_bench_config()

        self.assertTrue(config.bench.name, "у стенда должно быть имя")
        self.assertTrue(config.bench.equipment, "состав стенда пуст")
        self.assertEqual(
            config.default_for("dmm"),
            "appa109n",
            "мультиметр - эталон, он должен быть прибором стенда",
        )
        for item in config.bench.equipment:
            self.assertTrue(item.model, f"у {item.role} нет модели")

    def test_the_shipped_config_lists_the_reference_resistors(self) -> None:
        """Набор эталонных резисторов - единственный эталон сопротивления на стенде."""
        config = load_bench_config()
        standards = {
            item.role: item
            for item in config.bench.equipment
            if item.role == "resistance-standard"
        }

        self.assertEqual(list(standards), ["resistance-standard"], "набор не описан")
        values = standards["resistance-standard"].values
        self.assertIn("120 Ом", values)
        self.assertIn("100 кОм", values)
        self.assertGreaterEqual(len(values), 6)

    def test_every_configured_instrument_describes_itself(self) -> None:
        config = load_bench_config()

        for name, entry in config.instruments.items():
            with self.subTest(instrument=name):
                self.assertTrue(entry.role, f"{name}: не описано, чем он занят")
                driver = load_driver(entry.driver)
                if getattr(driver, "reports_firmware", True):
                    self.assertTrue(entry.firmware, f"{name}: нет версии прошивки")

    def test_every_configured_driver_is_installed(self) -> None:
        config = load_bench_config()
        installed = set(available_drivers())

        for name, entry in config.instruments.items():
            with self.subTest(instrument=name):
                self.assertIn(
                    entry.driver, installed, f"{name}: драйвера {entry.driver} нет"
                )

    def test_a_config_without_a_bench_section_still_loads(self) -> None:
        """Минимальный стенд - один прибор; описание состава необязательно."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bench.json"
            path.write_text(
                json.dumps(
                    {
                        "instruments": {
                            "dp832": {
                                "driver": "dp800",
                                "model": "DP832",
                                "resource": "TCPIP0::1::2::SOCKET",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            config = load_bench_config(path)

            self.assertEqual(config.bench.name, "")
            self.assertEqual(config.bench.equipment, ())
            self.assertEqual(config.instrument("dp832").role, "")

    def test_bench_equipment_is_validated(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            for broken in (
                {"equipment": [{"model": "APPA 109N"}]},
                {"equipment": [{"role": "dmm"}]},
                {
                    "equipment": [
                        {"role": "dmm", "model": "APPA 109N", "channel": "два"}
                    ]
                },
                {
                    "equipment": [
                        {"role": "standard", "model": "RJ711", "values": "120 Ом"}
                    ]
                },
                {"equipment": [{"role": "standard", "model": "RJ711", "values": [""]}]},
                {"notes": "одна строка вместо списка"},
            ):
                path = Path(folder) / "bench.json"
                payload = {
                    "bench": broken,
                    "instruments": {
                        "dp832": {
                            "driver": "dp800",
                            "model": "DP832",
                            "resource": "TCPIP0::1::2::SOCKET",
                        }
                    },
                }
                path.write_text(json.dumps(payload), encoding="utf-8")
                with (
                    self.subTest(broken=broken),
                    self.assertRaises((TypeError, ValueError)),
                ):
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
