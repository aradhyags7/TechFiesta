"""Minimal import smoke tests for stratum_data."""

import importlib
from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


class TestPackageImports(unittest.TestCase):
    """Verify the package skeleton imports cleanly without extra dependencies."""

    def test_root_package_import(self) -> None:
        pkg = importlib.import_module("stratum_data")
        self.assertEqual(pkg.__version__, "0.1.0")

    def test_subpackages_import(self) -> None:
        subpackages = [
            "stratum_data.features",
            "stratum_data.ingestion",
            "stratum_data.pipelines",
            "stratum_data.preprocessing",
            "stratum_data.storage",
            "stratum_data.validation",
        ]
        for name in subpackages:
            with self.subTest(subpackage=name):
                module = importlib.import_module(name)
                self.assertIsNotNone(module)


if __name__ == "__main__":
    unittest.main()
