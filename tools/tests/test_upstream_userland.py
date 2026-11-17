"""Production tool staging, source independence and PPP CHAP digest regression."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import ctypes
import hashlib
import importlib.util
import os
import shlex
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/packaging"))
spec = importlib.util.spec_from_file_location("upstream_stage", ROOT / "tools/packaging/stage_busybox.py")
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class UpstreamProduction(unittest.TestCase):
    @unittest.skipUnless(shutil.which("riscv64-unknown-elf-gcc"), "RISC-V bare-metal compiler not installed")
    def test_default_riscv_busybox_selects_linux_headers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            probe = root / "linux-probe.c"
            probe.write_text('''
#ifndef __linux__
#error BusyBox requires Linux OS selection even with a bare-metal compiler
#endif
#include <sys/sysinfo.h>
_Static_assert(sizeof(struct sysinfo) > 0, "Linux sysinfo declaration missing");
int probe(struct sysinfo *info) { return sysinfo(info); }
''')
            result = subprocess.run([
                "make", "-s", "-C", "user", "ARCH=riscv64",
                "CC=riscv64-unknown-elf-gcc", f"BUILD_DIR={root / 'out'}",
                "--eval=busybox-linux-probe:;@$(CC) $(BUSYBOX_CFLAGS) -MF " +
                shlex.quote(str(root / 'probe.d')) + " -x c -fsyntax-only " + shlex.quote(str(probe)),
                "busybox-linux-probe"], cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_product_build_has_no_retired_source_dependency(self):
        # -p inspects the entire dependency database. Traverse the two products
        # whose recipes we assert below, without expanding unrelated fastfetch
        # compile recipes. Keep the output cold to catch recursive $(MAKE)
        # recipes that accidentally configure musl even under -n.
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'out'
            result = subprocess.run(["make", "-n", "-p", "--no-print-directory", "-C", "user",
                                     "ARCH=x86_64", "DEP_FILES=", f"BUILD_DIR={output}",
                                     str(output / "busybox"), str(output / "pppoe")],
                                    cwd=ROOT, text=True, capture_output=True, timeout=40)
            self.assertFalse(output.exists(), "dry-run created musl/build output")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("external/mksh", "external/sbase", "external/tlse", "fetch_test_source.py"):
            self.assertFalse(name in result.stdout, f"production dependency still references {name}")
        self.assertIn("build_busybox.py", result.stdout)
        self.assertIn("crypto/md5.c", result.stdout)

    def test_fat_applets_keep_argument_boundaries_and_relocate_with_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "flat tools"
            root.mkdir()
            fake = root / "busybox"
            fake.write_text('#!/usr/bin/python3\nimport sys\nprint(repr(sys.argv[1:]))\n')
            fake.chmod(0o755)
            stage.stage(fake, root, ["printf", "cat"])
            result = subprocess.run([str(root / "printf"), "space here", "$(literal)", ""],
                                    text=True, capture_output=True, check=True)
            self.assertEqual(result.stdout.strip(), "['printf', 'space here', '$(literal)', '']")
            self.assertLess((root / "printf").stat().st_size, 256)
            self.assertFalse((root / "printf").is_symlink())


class ChapDigest(unittest.TestCase):
    def test_rfc1321_and_segmented_chap_response(self):
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "md5.so"
            subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror",
                            str(ROOT / "user/crypto/md5.c"), "-o", str(binary)], check=True)
            lib = ctypes.CDLL(str(binary))
            lib.md5_init.argtypes = [ctypes.c_void_p]
            lib.md5_update.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
            lib.md5_sum.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            vectors = [(b"",), (b"a",), (b"abc",), (b"message digest",),
                       (b"abcdefghijklmnopqrstuvwxyz",), (b"a" * 1000000,),
                       (b"\x01", b"secret", bytes(range(16)))]
            for parts in vectors:
                context = ctypes.create_string_buffer(256)
                digest = ctypes.create_string_buffer(16)
                lib.md5_init(context)
                for part in parts:
                    lib.md5_update(context, part, len(part))
                lib.md5_sum(context, digest)
                self.assertEqual(digest.raw, hashlib.md5(b"".join(parts)).digest())


if __name__ == "__main__":
    unittest.main()
