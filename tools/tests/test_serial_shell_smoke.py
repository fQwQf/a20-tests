"""The serial-shell oracle requires executed output, never terminal input echo."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
try:
    spec = importlib.util.spec_from_file_location("serial_shell_smoke", ROOT / "tests/tools/qemu/check_serial_shell.py")
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
finally:
    sys.path.pop(0)


class SerialShellOracleTest(unittest.TestCase):
    def test_boot_logo_is_not_a_shell_prompt(self):
        self.assertFalse(smoke.has_prompt(b"  #### ### \n   # ## \n"))
        self.assertTrue(smoke.has_prompt(b"A20OS BusyBox RAMFS\r\n# "))

    def test_terminal_command_echo_cannot_satisfy_markers(self):
        text = "\n".join(smoke.commands("poweroff"))
        for marker in smoke.MARKERS:
            self.assertNotIn(marker, text)
        with self.assertRaises(ValueError):
            smoke.validate_output(text + "\nSystem is going down for power-off NOW.\n", 0, "poweroff")

    def test_executed_output_and_both_shutdown_modes(self):
        for mode, final in (("poweroff", "System is going down for power-off NOW."),
                            ("reboot", "Rebooting system.")):
            smoke.validate_output("\r\n".join((*smoke.MARKERS, final)), 0, mode)

    def test_failed_guest_and_kernel_diagnostics_fail(self):
        text = "\n".join((*smoke.MARKERS, "System is going down for power-off NOW."))
        for status, extra in ((1, ""), (0, "\nKERNEL PANIC"), (0, "\nUBSAN: overflow"), (0, "\nSIGSEGV")):
            with self.assertRaises(ValueError):
                smoke.validate_output(text + extra, status, "poweroff")

    def test_missing_file_read_output_fails(self):
        text = "\n".join(marker for marker in smoke.MARKERS if marker != "A20_FILE_CONTENT")
        with self.assertRaises(ValueError):
            smoke.validate_output(text + "\nSystem is going down for power-off NOW.\n", 0, "poweroff")

    def test_arm_fp_signals_require_complete_executed_rounds(self):
        base = "\n".join((*smoke.MARKERS, "System is going down for power-off NOW."))
        marker = "ARM_FP_SIGNAL: rounds=1000 signals=1000 PASS"
        self.assertIn("/bin/arm_fp_signal_test", smoke.commands("poweroff", fp_signals=True))
        smoke.validate_output(base + "\n" + marker, 0, "poweroff", fp_signals=True)
        for extra, status in (("/bin/arm_fp_signal_test", 0),
                              (marker.replace("1000", "999"), 0),
                              (marker + "\nARM_FP_SIGNAL: FAIL d15", 0),
                              (marker, -9)):
            with self.subTest(extra=extra, status=status), self.assertRaises(ValueError):
                smoke.validate_output(base + "\n" + extra, status, "poweroff", fp_signals=True)

    def test_busybox_commands_cannot_pass_by_terminal_echo(self):
        text = "\n".join(smoke.commands("poweroff", busybox=True))
        for marker in smoke.MARKERS + smoke.BUSYBOX_MARKERS:
            self.assertNotIn(marker, text)
        with self.assertRaises(ValueError):
            smoke.validate_output(text + "\nRequesting system poweroff\n", 0, "poweroff", busybox=True)

    def test_busybox_requires_boot_banner_applets_and_shutdown(self):
        text = "\n".join((*smoke.MARKERS, *smoke.BUSYBOX_MARKERS,
                          "A20OS BusyBox RAMFS", "Requesting system poweroff"))
        smoke.validate_output(text, 0, "poweroff", busybox=True)
        for marker in ("A20OS BusyBox RAMFS", "A20_BUSYBOX_LINKS", "Requesting system poweroff"):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                smoke.validate_output(text.replace(marker, ""), 0, "poweroff", busybox=True)


if __name__ == "__main__":
    unittest.main()
