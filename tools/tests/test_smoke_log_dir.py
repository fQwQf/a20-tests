
import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import unittest
from pathlib import Path

from tests.tools import smoke


class SmokeLogDirectoryTests(unittest.TestCase):
    def test_default_keeps_configured_log_path(self):
        configured = ".kernel-build/smoke/native-ipc-riscv64.log"
        self.assertEqual(smoke.resolve_log_path(configured), configured)

    def test_absolute_log_dir_uses_unique_case_basename(self):
        configured = ".kernel-build/smoke/native-ipc-riscv64.log"
        directory = "/tmp/a20-smoke-run-unique"
        self.assertEqual(
            smoke.resolve_log_path(configured, directory),
            str(Path(directory) / "native-ipc-riscv64.log"),
        )

    def test_relative_log_dir_is_repo_relative(self):
        configured = ".kernel-build/smoke/native-ipc-riscv64.log"
        self.assertEqual(
            smoke.resolve_log_path(configured, "build/evidence/run-01"),
            str(smoke.REPO / "build/evidence/run-01/native-ipc-riscv64.log"),
        )


if __name__ == "__main__":
    unittest.main()
