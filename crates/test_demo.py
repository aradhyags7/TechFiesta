"""Integration and failure checks for the native presentation fixture."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import demo


class DemoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        name = "stratum-cli.exe" if os.name == "nt" else "stratum-cli"
        cls.binary = Path(os.getenv("STRATUM_CLI", demo.ROOT / "target/release" / name))
        cls.record = demo.rehearse(cls.binary)

    def test_offline_without_site_packages_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.json"
            checksum = demo.freeze(path, self.record)
            with self.assertRaises(FileExistsError):
                demo.freeze(path, {})
            cmd = [sys.executable, "-I", "-S", demo.__file__, "replay", path, checksum]
            proc = subprocess.run(cmd, text=True, capture_output=True, check=True, timeout=30)
            self.assertIn("OFFLINE RECORDING", proc.stdout)
            self.assertNotIn("LIVE VERIFIED", proc.stdout)
            self.assertEqual(demo.replay(path, checksum), self.record)
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                demo.replay(path, checksum)

    def test_missing_cli_leaves_no_recording(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo.json"
            with patch.object(sys, "argv", ["demo", "freeze", str(path),
                                            "--cli", str(path.with_suffix(".missing"))]):
                with self.assertRaises(FileNotFoundError):
                    demo.main()
            self.assertFalse(path.exists())

    def test_adapter_disagreement(self):
        changed = deepcopy(self.record["simulation"])
        changed["generator_version"] = "other"
        with patch.object(demo, "cli", return_value=changed):
            with self.assertRaisesRegex(ValueError, "simulator disagreement"):
                demo.rehearse(self.binary)

    def test_semantic_corruption(self):
        for error in ("capacity", "references", "stop", "witness", "support"):
            with self.subTest(error=error):
                record = deepcopy(self.record["baseline"])
                if error == "capacity":
                    record["v1"]["allocations"][0]["amount_minor"] = 9999
                elif error == "references":
                    record["v1"]["result"]["evidence_ids"] = []
                elif error == "stop":
                    record["trace"]["certified"] = False
                elif error == "support":
                    record["manifest"]["leads"][0]["support"]["transitions"][0]["amount_minor"] += 1
                else:
                    record["manifest"]["leads"][0]["paths"][0][0].reverse()
                with self.assertRaisesRegex(ValueError, error):
                    demo.validate_run(self.record["job"], record)
