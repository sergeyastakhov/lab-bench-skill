"""Offline tests for the bench CLI and its inventory wiring."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Self
from unittest.mock import patch

from bench_config import load_bench_config
from drivers.appa100 import parse_frame
from lab_bench import _resolve_names, main

#: 4.997 V on the 20 V range, copied from the live meter.
FRAME_DC = bytes.fromhex("55 55 00 0e 01 01 00 01 85 13 00 0b 01 00 00 00 00 00 5f")
#: 0.0389 V with the probes open: the panel sits in AC, not DC.
FRAME_AC = bytes.fromhex("55 55 00 0e 01 00 00 00 85 01 00 0c 01 00 00 00 79 02 c7")


class StubMeter:
    """A meter whose answer is a frame instead of a serial port."""

    def __init__(self, frame: bytes) -> None:
        self.frame = frame

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def read(self, timeout: float | None = None) -> object:
        return parse_frame(self.frame)


class CliTests(unittest.TestCase):
    def test_list_reads_default_inventory(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--json", "list"])
        self.assertEqual(code, 0)
        payload = json.loads(output.getvalue())
        self.assertIn("dp832", payload["instruments"])
        self.assertEqual(payload["defaults"]["psu"], "dp832")

    def test_list_with_custom_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bench.json"
            path.write_text(
                json.dumps(
                    {
                        "defaults": {"psu": "my-psu"},
                        "instruments": {
                            "my-psu": {
                                "driver": "dp800",
                                "model": "DP832",
                                "resource": "TCPIP0::10.0.0.1::5555::SOCKET",
                                "timeout": 2.0,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(["--config", str(path), "--json", "list"])
            self.assertEqual(code, 0)
            payload = json.loads(output.getvalue())
            self.assertEqual(
                payload["instruments"]["my-psu"]["resource"],
                "TCPIP0::10.0.0.1::5555::SOCKET",
            )

    def test_missing_inventory_is_a_clean_error(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            code = main(["--config", str(Path(folder) / "absent.json"), "list"])
        self.assertEqual(code, 1)


class DmmCliTests(unittest.TestCase):
    def test_the_dmm_role_comes_from_the_inventory(self) -> None:
        args = argparse.Namespace(command="dmm-read", dmm=None)

        _resolve_names(args, load_bench_config())

        self.assertEqual(args.dmm, "appa109n")

    def test_read_prints_the_reading_as_json(self) -> None:
        output = io.StringIO()
        with (
            patch("lab_bench.dmm_for", return_value=StubMeter(FRAME_DC)),
            contextlib.redirect_stdout(output),
        ):
            code = main(["--json", "dmm-read"])

        payload = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["mode"], "V DC")
        self.assertAlmostEqual(payload["value"], 4.997)
        self.assertFalse(payload["overload"])

    def test_an_ac_reading_is_warned_about(self) -> None:
        """A DC value taken while the panel sits in AC is the trap of this bench."""
        output = io.StringIO()
        errors = io.StringIO()
        with (
            patch("lab_bench.dmm_for", return_value=StubMeter(FRAME_AC)),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            code = main(["--json", "dmm-read"])

        self.assertEqual(code, 0)
        self.assertIn("V AC", errors.getvalue())
        self.assertIn("blue key", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
