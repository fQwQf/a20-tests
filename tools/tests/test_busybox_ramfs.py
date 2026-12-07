"""BusyBox integrity checks and independence from source-built userspace."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("prepare_busybox", ROOT / "tools/packaging/prepare_busybox.py")
busybox = importlib.util.module_from_spec(spec)
spec.loader.exec_module(busybox)


def executable(machine=62, interpreter=False):
    data = bytearray(120)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HH", data, 16, 2, machine)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, 1)
    struct.pack_into("<I", data, 64, 3 if interpreter else 1)
    return bytes(data)


class BusyBoxIntegrity(unittest.TestCase):
    def test_wrong_arch_and_dynamic_loader_are_rejected(self):
        for data in (b"not an ELF", executable(183), executable(interpreter=True)):
            with self.subTest(data=data[:20]), self.assertRaises(ValueError):
                busybox.validate_elf(data, "x86_64")

    def test_pinned_cache_is_offline_and_corruption_cannot_replace_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "x86_64/busybox.apk"
            archive.parent.mkdir()
            payload = executable()
            with tarfile.open(archive, "w:gz") as apk:
                for name, data in (("bin/busybox.static", payload), (".PKGINFO", b"license = GPL-2.0-only\n")):
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    apk.addfile(info, io.BytesIO(data))
            lock = root / "lock.json"
            lock.write_text(json.dumps({"architectures": {"x86_64": {
                "package": "busybox.apk", "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}}}))
            output = root / "out/busybox"
            with patch.object(busybox, "LOCK", lock), patch.object(busybox.urllib.request, "urlopen") as network:
                busybox.prepare("x86_64", output, root, "https://invalid.example")
                initial_mtime = output.stat().st_mtime_ns
                busybox.prepare("x86_64", output, root, "https://invalid.example")
                self.assertEqual(output.stat().st_mtime_ns, initial_mtime)
                archive.write_bytes(b"corrupted")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    busybox.prepare("x86_64", output, root, "https://invalid.example")
                self.assertEqual(output.read_bytes(), payload)
                network.assert_not_called()


class BusyBoxBuild(unittest.TestCase):
    def make(self, *args):
        result = subprocess.run(["make", "--no-print-directory", *args], cwd=ROOT,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_diskless_build_has_no_source_userland_or_disk_images(self):
        for arch in ("riscv64", "aarch64", "loongarch64", "x86_64"):
            with self.subTest(arch=arch):
                output = self.make("-n", f"ARCH={arch}", "RAMFS_USER=1", "dev-build")
                self.assertIn("prepare_busybox.py", output)
                for dependency in ("stamps.py user", "-C user", "mkfs.ext4", "tools/img.py", "external/sbase"):
                    self.assertNotIn(dependency, output)

    def test_special_boot_modes_keep_platform_init_and_distinct_artifacts(self):
        base = ("-s", "ARCH=riscv64", "RAMFS_USER=1", "print-build-dir")
        ordinary = self.make(*base).strip()
        legacy = self.make(*base, "RAMFS_USERLAND=legacy").strip()
        self.assertNotEqual(ordinary, legacy)
        for setting in ("NOMMU=1", "RAMFS_DISTRO=1", "RAMFS_NET_TESTS=1"):
            # Query the resolved selector without reproducing Makefile policy.
            output = self.make("-s", "ARCH=riscv64", "RAMFS_USER=1", setting,
                               "--eval", 'busybox-selection:;@echo BUSYBOX=$(RAMFS_BUSYBOX)', "busybox-selection")
            self.assertEqual(output.strip(), "BUSYBOX=0")

    def test_fastfetch_only_adds_its_own_source_build(self):
        output = self.make("-s", "ARCH=riscv64", "RAMFS_USER=1", "RAMFS_FASTFETCH=1",
                           "--eval", 'busybox-selection:;@echo BUSYBOX=$(RAMFS_BUSYBOX) LOCAL=$(RAMFS_LOCAL_PROGRAMS)',
                           "busybox-selection")
        self.assertEqual(output.strip(), "BUSYBOX=1 LOCAL=fastfetch")


class DriverImageStaging(unittest.TestCase):
    @unittest.skipUnless(Path('/usr/sbin/mkfs.fat').exists() and shutil.which('mtype'),
                         'requires FAT utilities')
    def test_read_only_consumers_share_only_unchanged_fat_payloads(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            user = root / 'user'
            user.mkdir()
            shell = user / 'sh'
            shell.write_bytes(b'shell')
            guest = root / 'guest.elf'
            image = root / 'fat32.img'
            cmd = [_a20_sys.executable, str(ROOT/'tools/img.py'), 'fat32', '--reuse-fat', '--fat32-img', str(image),
                   '--fat32-mb', '48', '--user-build-dir', str(user), '--mkfs-fat',
                   '/usr/sbin/mkfs.fat', '--guest-kernel', str(guest)]
            def build():
                return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
            build()
            before = image.stat()
            shell.touch()
            self.assertIn('reused FAT32 image', build())
            self.assertEqual(image.stat().st_ino, before.st_ino)
            self.assertEqual(image.stat().st_mtime_ns, before.st_mtime_ns)
            guest.write_bytes(b'guest1')
            self.assertNotIn('reused FAT32 image', build())
            self.assertEqual(subprocess.check_output(['mtype', '-i', image, '::/boot/guest-kernel.elf']),
                             b'guest1')
            guest.write_bytes(b'guest2')
            self.assertNotIn('reused FAT32 image', build())
            guest.unlink()
            shell.write_bytes(b'updated')
            build()
            self.assertEqual(subprocess.check_output(['mtype', '-i', image, '::/sh']), b'updated')
            image.write_bytes(b'changed externally')
            self.assertNotIn('reused FAT32 image', build())
            self.assertEqual(subprocess.check_output(['mtype', '-i', image, '::/sh']), b'updated')

    def test_explicit_disk_image_reads_modules_from_separate_driver_output(self):
        spec = importlib.util.spec_from_file_location("busybox_img", ROOT / "tools/img.py")
        img = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(img)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            user = root / "user"
            drivers = root / "drivers"
            user.mkdir()
            drivers.mkdir()
            (user / "sh").write_bytes(b"shell")
            (drivers / "rtc.a20drv").write_bytes(b"driver")
            args = SimpleNamespace(fat32_img=str(root / "disk.img"), fat32_mb="64",
                mkfs_fat="mkfs.fat", user_build_dir=str(user), driver_build_dir=str(drivers),
                runtime_drvmod="rtc.a20drv", driver_store="", tag="rv", libc="", libgcc="",
                protocols="", os_release="", test_txt="", guest_kernel="", guest_kernel_ramfs="")
            copied = []
            def copy(image, source, destination):
                self.assertTrue(Path(source).is_file(), source)
                copied.append((Path(source), destination))
            with patch.object(img, "must"), patch.object(img, "mdir"), \
                 patch.object(img, "mcopy", side_effect=copy), \
                 patch.object(img.subprocess, "run", return_value=SimpleNamespace(returncode=0)):
                self.assertEqual(img.build_fat32(args), 0)
            self.assertIn((drivers / "rtc.a20drv", "::/lib/drivers/rtc.a20drv"), copied)


if __name__ == "__main__":
    unittest.main()
