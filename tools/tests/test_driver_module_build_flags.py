"""Shared driver packages must follow the kernel's inline CPU helpers."""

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


class DriverModuleBuildFlags(unittest.TestCase):
    def test_cpu_profile_switch_and_return_rebuild_only_when_needed(self):
        compiler = shutil.which("gcc")
        if compiler is None:
            self.skipTest("host GCC is required for the x86 driver object")
        with tempfile.TemporaryDirectory(prefix="a20-driver-flags-") as name:
            output = Path(name)
            module = output / "pc-spkr.a20drv"

            def build(cpus):
                result = subprocess.run([
                    "make", "--no-print-directory", "ARCH=x86_64", "ABI=both",
                    f"NR_CPUS={cpus}", f"DRVMOD_BUILD_DIR={output}",
                    "DRVMOD_USER_BUILD_PREREQ=", f"DRVMOD_GCC={compiler}",
                    str(module),
                ], cwd=ROOT, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return module.read_bytes(), module.stat().st_mtime_ns

            single, _ = build(1)
            multi, _ = build(4)
            self.assertNotEqual(single, multi, "SMP driver reused single-CPU helpers")
            restored, stamp = build(1)
            self.assertEqual(restored, single, "returning to a previous profile reused SMP code")
            unchanged, same_stamp = build(1)
            self.assertEqual(unchanged, single)
            self.assertEqual(same_stamp, stamp, "unchanged flags rebuilt the driver")


if __name__ == "__main__":
    unittest.main()
