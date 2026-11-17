"""Production IVRS validation and typed views on unaligned, hostile fixtures."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class AcpiIvrs(unittest.TestCase):
    def run_fixture(self, name):
        with tempfile.TemporaryDirectory(prefix="a20-ivrs-") as folder:
            work = Path(folder)
            binary = work / "test"
            subprocess.run([
                "cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                "-I" + str(ROOT / "kernel/include"),
                str(ROOT / ("tests/tools/tests/" + name + ".c")),
                str(ROOT / "kernel/firmware/acpi/ivrs.c"),
                str(ROOT / "kernel/firmware/acpi/ivrs_policy.c"),
                str(ROOT / "kernel/firmware/acpi/tables.c"), "-o", str(binary),
            ], check=True)
            subprocess.run([str(binary)], check=True, timeout=10)

    def test_whole_table_validation_and_views(self):
        self.run_fixture("acpi_ivrs_host")

    def test_routing_candidates_and_memory_constraints(self):
        self.run_fixture("acpi_ivrs_policy_host")

    def test_complete_requester_sets_and_shared_constraints(self):
        self.run_fixture("acpi_ivrs_requesters_host")


if __name__ == "__main__":
    unittest.main()
