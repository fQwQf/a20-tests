"""Execute real diagnostic growth/formatting/profiling code with fault injection."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.tools.tests.test_perf_windows import ports

ROOT = Path(__file__).resolve().parents[3]


class DiagnosticSnapshot(unittest.TestCase):
    def test_complete_maximum_snapshot_and_allocation_failures(self):
        proc = (ROOT / "kernel/fs/procfs/procfs.c").read_text()
        helper = proc[proc.index("#define PROCFS_DIAG_MAX_CONTENT"):proc.index("static procfs_priv_t *procfs_priv_create(")]
        dispatch = (ROOT / "kernel/syscall/syscall.c").read_text()
        profile = dispatch[dispatch.index("static inline a20_perf_token_t syscall_profile_now("):dispatch.index("void syscall_profile_reset(")]
        fixture = (ROOT / "tests/tools/tests/procfs_diag_snapshot_host.c").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ports(d)
            src, exe = d / "fixture.c", d / "fixture"
            src.write_text(fixture.replace("/* PRODUCTION_GROW */", helper).replace("/* PRODUCTION_PROFILE */", profile))
            subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-fsanitize=address,undefined", "-I" + str(d),
                            "-I" + str(ROOT / "kernel/include"), str(src),
                            str(ROOT / "kernel/core/perf.c"), str(ROOT / "kernel/core/perf_window.c"), "-pthread", "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
