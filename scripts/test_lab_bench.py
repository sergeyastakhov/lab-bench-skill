"""Offline tests for the bench CLI and its inventory wiring."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from lab_bench import main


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


if __name__ == "__main__":
    unittest.main()
