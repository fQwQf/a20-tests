"""Host tool resolution tests for mkrootfs, without invoking a formatter."""

from __future__ import annotations

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str((_a20_suite_tools.parent.parent / "tools") / "packaging"))

import mkrootfs  # noqa: E402


class TestBuildSpace(unittest.TestCase):
    def test_sparse_large_disk_on_shared_filesystem(self):
        mb = mkrootfs.MIB
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            with mock.patch.object(mkrootfs, "check_staging_space") as check:
                mkrootfs.check_build_space(path, path, path, 2300*mb, 80*mb, 16384*mb, True)
            self.assertEqual(check.call_count, 1)
            need = check.call_args.args[1]
            self.assertGreater(need, 2*2300 + 80)
            self.assertLess(need, 6144)

    def test_separate_devices_and_directory_rename(self):
        mb = mkrootfs.MIB
        staging, output, cache = (mock.Mock() for _ in range(3))
        for device, path in enumerate((staging, output, cache)):
            path.stat.return_value.st_dev = device
        with mock.patch.object(mkrootfs, "check_staging_space") as check:
            mkrootfs.check_build_space(staging, output, cache, 100*mb, 10*mb, 16384*mb, False)
            check.assert_has_calls([mock.call(staging, 238), mock.call(output, 238),
                                    mock.call(cache, 138)], any_order=True)
            self.assertEqual(check.call_count, 3)
            check.reset_mock()
            mkrootfs.check_build_space(staging, staging, cache, 100*mb, 0, 16384*mb, False)
            check.assert_called_once_with(staging, 238)

    def test_missing_archives_only(self):
        result = mock.Mock(returncode=0, stdout='[{"name":"a","version":"1.2-r0",'
                           '"file-size":17,"installed-size":100},'
                           '{"name":"b","version":"1-r2","file-size":12}]')
        with tempfile.TemporaryDirectory() as d, mock.patch.object(
                mkrootfs.subprocess, "run", return_value=result):
            (Path(d)/"a-1.2-r0.01234567.apk").touch()
            self.assertEqual(mkrootfs.package_space(["apk"], ["apk", "add"], [], ["a", "b"], Path(d)),
                             (100, 12))


    def test_legacy_query_uses_simulated_world_size(self):
        results = [mock.Mock(returncode=1), mock.Mock(returncode=0,
                   stdout="OK: 1.5 MiB in 2 packages\n")]
        with mock.patch.object(mkrootfs.subprocess, "run", side_effect=results):
            self.assertEqual(mkrootfs.package_space(["apk"], ["apk", "add"], [], ["a"], Path(".")),
                             (1572864, 1572864))


class TestMkfsExt4Resolution(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.path_dir = self.tmp / "path-bin"
        self.path_dir.mkdir()
        self.sbin_dir = self.tmp / "sbin"
        self.sbin_dir.mkdir()

    def executable(self, directory: Path) -> Path:
        tool = directory / "mkfs.ext4"
        tool.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        tool.chmod(0o755)
        return tool

    def test_current_path_has_priority(self) -> None:
        path_tool = self.executable(self.path_dir)
        self.executable(self.sbin_dir)
        with mock.patch.dict(os.environ, {"PATH": str(self.path_dir)}), \
             mock.patch.object(mkrootfs, "MKFS_EXT4_FALLBACK_DIRS",
                               (self.sbin_dir,)):
            self.assertEqual(mkrootfs.resolve_mkfs_ext4(), str(path_tool.resolve()))

    def test_standard_sbin_fallback(self) -> None:
        sbin_tool = self.executable(self.sbin_dir)
        with mock.patch.dict(os.environ, {"PATH": str(self.path_dir)}), \
             mock.patch.object(mkrootfs, "MKFS_EXT4_FALLBACK_DIRS",
                               (self.sbin_dir,)):
            self.assertEqual(mkrootfs.resolve_mkfs_ext4(), str(sbin_tool.resolve()))

    def test_non_executable_is_rejected(self) -> None:
        tool = self.sbin_dir / "mkfs.ext4"
        tool.write_text("not executable", encoding="utf-8")
        tool.chmod(0o644)
        with mock.patch.dict(os.environ, {"PATH": str(self.path_dir)}), \
             mock.patch.object(mkrootfs, "MKFS_EXT4_FALLBACK_DIRS",
                               (self.sbin_dir,)):
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit) as raised:
                    mkrootfs.resolve_mkfs_ext4()
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("mkfs.ext4 not found or not executable", stderr.getvalue())

    def test_missing_tool_fails_before_apk_or_staging(self) -> None:
        empty_path = str(self.path_dir)
        argv = ["mkrootfs.py", "--arch", "x86_64", "--world",
                str(self.tmp / "world"), "--no-alpine", "--usermode"]
        with mock.patch.dict(os.environ, {"PATH": empty_path}), \
             mock.patch.object(mkrootfs, "MKFS_EXT4_FALLBACK_DIRS", ()), \
             mock.patch.object(sys, "argv", argv), \
             mock.patch.object(mkrootfs.subprocess, "run") as run:
            with contextlib.redirect_stderr(io.StringIO()) as stderr:
                with self.assertRaises(SystemExit) as raised:
                    mkrootfs.main()
        self.assertEqual(raised.exception.code, 1)
        self.assertIn("required host tool mkfs.ext4", stderr.getvalue())
        self.assertNotIn("staging at", stderr.getvalue())
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
