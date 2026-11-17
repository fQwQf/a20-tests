"""The lifecycle gate requires real program lines, SMP and clean shutdown."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("ext4_orphan_lifecycle_gate", ROOT / "tests/tools/fs/ext4_orphan_lifecycle_gate.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class OrphanLifecycleOracle(unittest.TestCase):
    def test_repeated_results_and_failure_rejection(self):
        text = "[SMP] 2/2 configured CPUs online\n" + "FS_ORPHAN: PASS old_ino=19 bytes=24576\n" * 3 + "[SD] POWER_OFF entry\n"
        self.assertEqual(probe.validate(text, 3), [19])
        for bad in (text.replace("old_ino=19", "old_ino=0"),
                    text.replace("bytes=24576", "bytes=0"),
                    text.replace("2/2 configured", "1/2 configured"),
                    text.replace("FS_ORPHAN: PASS", "# echo FS_ORPHAN: PASS"),
                    text.replace("[SD] POWER_OFF entry", ""),
                    text + "FS_ORPHAN: FAIL orphan data\n", text + "[SD] audit errors=1\n"):
            with self.assertRaises(ValueError):
                probe.validate(bad, 3)
        with self.assertRaises(ValueError):
            probe.validate(text, 4)


    def test_service_death_requires_exact_consumed_fd_and_recovery_result(self):
        line = "UFS_ORPHAN_RECOVERY: PASS old_ino=19 death=SIGKILL stale=EIO consumed=EBADF\n"
        text = "[SMP] 2/2 configured CPUs online\n" + line * 3 + "[SD] POWER_OFF entry\n"
        self.assertEqual(probe.validate(text, 3, True), [19])
        for bad in (text.replace("SIGKILL", "SIGTERM"), text.replace("EIO", "0"),
                    text.replace("EBADF", "0"), text.replace("old_ino=19", "old_ino=0"),
                    text.replace("UFS_ORPHAN_RECOVERY: PASS", "# echo UFS_ORPHAN_RECOVERY: PASS"),
                    text + "UFS_ORPHAN_RECOVERY: FAIL stale fd\n"):
            with self.assertRaises(ValueError):
                probe.validate(bad, 3, True)
        with self.assertRaises(ValueError):
            probe.validate(text, 3)


if __name__ == "__main__":
    unittest.main()
