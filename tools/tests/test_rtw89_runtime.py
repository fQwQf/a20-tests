"""Exercise callback lifetimes in the POSIX rtw89 platform runtime."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class Rtw89RuntimeTest(unittest.TestCase):
    def test_callback_lifetimes(self):
        with tempfile.TemporaryDirectory(prefix="a20-rtw89-runtime-") as temporary:
            binary = Path(temporary) / "runtime"
            subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                            "-pthread", str(ROOT / "tests/tools/tests/rtw89_runtime_host.c"),
                            "-o", str(binary)], check=True, capture_output=True, text=True)
            result = subprocess.run([str(binary)], check=True, capture_output=True,
                                    text=True, timeout=10)
            self.assertIn("drain/free and recursive ownership PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
