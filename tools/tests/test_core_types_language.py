"""The freestanding types must also compile in a modern host compiler mode."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[3]


class CoreTypesLanguage(unittest.TestCase):
    def test_boolean_abi_in_kernel_and_c23_modes(self):
        source = '''#include "core/types.h"
STATIC_ASSERT(sizeof(bool) == sizeof(_Bool), bool_size);
STATIC_ASSERT(true == 1 && false == 0, bool_values);
bool truth(bool b) { return b ? true : false; }
'''
        for standard in ("gnu99", "gnu2x"):
            with self.subTest(standard=standard):
                result = subprocess.run(
                    ["cc", "-std=" + standard, "-Wall", "-Wextra", "-Werror",
                     "-ffreestanding", "-fsyntax-only", "-x", "c",
                     "-I" + str(ROOT / "kernel/include"), "-"],
                    input=source, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
