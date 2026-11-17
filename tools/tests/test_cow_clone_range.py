"""Check sparse fork's real C walkers against their previous range contract."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class ForkRange(unittest.TestCase):
    def test_sparse_policy_huge_swap_and_failure(self):
        text = (ROOT / "kernel/mm/cow.c").read_text()
        start = text.index("static int mm_fork_clone_level(")
        end = text.index("#else /* CONFIG_NOMMU */", start)
        fixture = (ROOT / "tests/tools/tests/cow_clone_range_host.c").read_text()
        harness = fixture.replace("/* PRODUCTION */", text[start:end])
        with tempfile.TemporaryDirectory() as tmp:
            src, exe = Path(tmp) / "range.c", Path(tmp) / "range"
            src.write_text(harness)
            for flags in [[], ["-DCONFIG_SWAP=1"]]:
                subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror",
                                "-Wno-misleading-indentation", "-fsanitize=undefined",
                                *flags, str(src), "-o", str(exe)], check=True)
                subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
