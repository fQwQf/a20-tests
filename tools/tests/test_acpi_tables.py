"""Execute production, architecture-independent ACPI readers on host fixtures."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]

@unittest.skipUnless(shutil.which("cc"), "host C compiler required")
class AcpiTablesTests(unittest.TestCase):
    def test_production_readers(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "acpi-test"
            subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                            "-fsanitize=undefined", "-fno-sanitize-recover=all",
                            "-I" + str(ROOT / "kernel/include"),
                            str(ROOT / "tests/tools/tests/test_acpi_tables.c"),
                            str(ROOT / "kernel/firmware/acpi/tables.c"),
                            str(ROOT / "kernel/firmware/acpi/topology.c"),
                            "-o", str(binary)], check=True)
            result = subprocess.run([str(binary)], check=True, text=True, capture_output=True)
            self.assertIn("fixtures PASS", result.stdout)

if __name__ == "__main__":
    unittest.main()
