"""Exercise kernel-only updates against real FAT and GPT images."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[3] / 'tools'
sys.path[:0] = [str(TOOLS / 'boot'), str(TOOLS / 'packaging'), str(TOOLS)]
import dev_uefi as media
from world_cache import ImageInputs


@unittest.skipUnless(all(shutil.which(t) for t in ('mtype', 'mcopy', 'mformat'))
                     and Path('/usr/sbin/parted').exists()
                     and Path('/usr/sbin/sfdisk').exists()
                     and Path('/usr/sbin/mkfs.ext4').exists(), 'requires GPT, ext4 and FAT tools')
class DevelopmentMedia(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.world = self.base / 'world'
        with self.world.open('wb') as f:
            f.truncate(32 << 20)
        subprocess.run(['/usr/sbin/mkfs.ext4', '-qF', self.world], check=True)
        self.efi = self.base / 'BOOTX64.EFI'
        self.efi.write_bytes(b'first-kernel')
        self.out = self.base / 'pc'
        self.a = SimpleNamespace(dev_dir=self.out, arch='x86_64', efi=self.efi,
                                 prebuilt=self.world, fat_root=None, with_world=True,
                                 split=False, log_mb=0, log_session=1, data_input=[])

    def build(self):
        media.build_media(self.a, [], None, None)

    def copy_esp(self, image):
        root = self.base / 'esp'
        (root / 'EFI/BOOT').mkdir(parents=True)
        for name in ['A20OS.MANIFEST', 'EFI/BOOT/' + self.efi.name]:
            (root / name).write_bytes(media.fat_file(image, name))
        return root

    def test_complete_release_reuses_partitions_and_refreshes_digest(self):
        self.a.output = self.base / 'deploy.img'
        self.a.no_base_cache = False
        self.a.log_mb = 64
        self.build()
        image = self.a.output
        parts = json.loads(subprocess.check_output(['/usr/sbin/sfdisk', '-J', image]))['partitiontable']
        self.assertEqual([p['name'] for p in parts['partitions']], ['ESP', 'A20OS distro', 'A20OS log'])

        def data_and_logs():
            with image.open('rb') as disk:
                disk.seek(parts['partitions'][1]['start'] * parts['sectorsize'])
                return disk.read()

        original = data_and_logs()
        self.efi.write_bytes(b'updated kernel')
        with patch.object(media, 'make_disk', side_effect=AssertionError):
            self.build()
            self.assertEqual(media.fat_file(image, 'EFI/BOOT/BOOTX64.EFI'), self.efi.read_bytes())
            fields = media.read_manifest(media.fat_file(image, 'A20OS.MANIFEST'))
            self.assertEqual(fields['bootx64_sha256'], media.sha(self.efi))
            self.assertEqual(data_and_logs(), original)
            unchanged = media.identity(image)
            checksum = Path(str(image) + '.sha256')
            checksum.unlink()
            self.build()
            self.assertEqual(unchanged, media.identity(image))
            subprocess.run(['sha256sum', '-c', checksum], check=True)
        with self.world.open('r+b') as disk:
            disk.seek(-1, 2)
            disk.write(b'X')
        with patch.object(media, 'make_disk', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(unchanged, media.identity(image))
        self.build()
        self.assertNotEqual(data_and_logs(), original)
        self.assertFalse(self.out.exists())

    def test_release_recovers_modified_output_and_failed_efi_update(self):
        self.a.output = self.base / 'arm.img'
        self.a.arch = 'aarch64'
        self.a.efi = self.base / 'BOOTAA64.EFI'
        self.a.efi.write_bytes(b'arm loader')
        self.a.no_base_cache = False
        self.a.with_world = False
        self.a.prebuilt = None
        self.build()
        self.a.efi.write_bytes(b'new arm loader')
        before = media.identity(self.a.output)
        with patch.object(media, 'put', side_effect=OSError('failed EFI write')):
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(media.identity(self.a.output), before)
        self.a.output.write_bytes(b'externally truncated')
        self.build()
        self.assertEqual(media.fat_file(self.a.output, 'EFI/BOOT/BOOTAA64.EFI'),
                         self.a.efi.read_bytes())

    def test_interrupted_checksum_publication_can_be_retried(self):
        self.a.output = self.base / 'deploy.img'
        self.a.with_world = False
        self.a.prebuilt = None
        self.build()
        checksum = Path(str(self.a.output) + '.sha256')
        self.efi.write_bytes(b'next kernel')
        rename = Path.replace

        def fail_checksum(path, target):
            if target == checksum:
                raise OSError('interrupted')
            return rename(path, target)

        with patch.object(Path, 'replace', fail_checksum), self.assertRaisesRegex(OSError, 'interrupted'):
            self.build()
        self.assertFalse(checksum.exists())
        self.build()
        subprocess.run(['sha256sum', '-c', checksum], check=True)
        self.assertEqual(media.fat_file(self.a.output, 'EFI/BOOT/BOOTX64.EFI'), self.efi.read_bytes())

    def test_release_with_kernel_attestation_refreshes_board_data(self):
        self.a.output = self.base / 'board.img'
        self.a.no_base_cache = True
        self.a.board_manifest_output = self.base / 'runtime' / 'board.json'
        helper = self.base / 'board.py'
        helper.write_text("from pathlib import Path\nimport sys\n"
                          "Path(sys.argv[1]).write_bytes(Path(sys.argv[2]).read_bytes())\n")
        finish = [sys.executable, str(helper), '@WORLD_MANIFEST@', str(self.efi)]
        media.build_media(self.a, finish, None, None)
        self.a.board_manifest_output.unlink()
        with patch.object(media, 'make_disk', side_effect=AssertionError):
            media.build_media(self.a, finish, None, None)
        self.assertEqual(self.a.board_manifest_output.read_bytes(), self.efi.read_bytes())
        self.efi.write_bytes(b'new attested kernel')
        with patch.object(media, 'make_disk', wraps=media.make_disk) as assemble:
            media.build_media(self.a, finish, None, None)
            assemble.assert_called_once()
        self.assertEqual(self.a.board_manifest_output.read_bytes(), self.efi.read_bytes())

    def test_single_disk_update_then_world_reprovision(self):
        self.build()
        provision = self.out / 'provision.img'
        original = media.identity(provision)
        esp = self.copy_esp(provision)
        installed = esp / 'EFI/BOOT/BOOTX64.EFI'
        unrelated = esp / 'unrelated'
        unrelated.write_bytes(b'keep')
        self.efi.write_bytes(b'next-kernel')
        self.build()
        self.assertEqual(original, media.identity(provision))
        with patch.object(media, 'make_disk', side_effect=AssertionError):
            self.build()
        installed.write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'installed loader'):
            media.install_esp(self.out, esp)
        # A retry after writing the new loader but before replacing the manifest.
        installed.write_bytes(self.efi.read_bytes())
        media.install_esp(self.out, esp)
        self.assertEqual(media.read_manifest((esp / 'A20OS.MANIFEST').read_bytes())
                         ['bootx64_sha256'], media.sha(self.efi))
        self.assertEqual(unrelated.read_bytes(), b'keep')
        with self.world.open('r+b') as f:
            f.seek(-1, 2)
            f.write(b'X')
        with patch.object(media, 'make_disk', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.build()
        self.assertEqual(media.identity(provision), original)
        self.build()
        self.assertNotEqual(media.identity(provision), original)
        with self.assertRaisesRegex(ValueError, 'system data changed'):
            media.install_esp(self.out, esp)

    def test_split_arm_disk_has_only_distro_and_log(self):
        self.a.arch = 'aarch64'
        self.efi = self.a.efi = self.base / 'BOOTAA64.EFI'
        self.efi.write_bytes(b'arm-kernel')
        self.a.split = True
        self.a.log_mb = 64
        self.build()
        disk = self.out / 'data.img'
        partitions = json.loads(subprocess.check_output(
            ['/usr/sbin/sfdisk', '-J', disk]))['partitiontable']['partitions']
        self.assertEqual([p['name'] for p in partitions], ['A20OS distro', 'A20OS log'])
        original = media.identity(disk)
        self.efi.write_bytes(b'new-arm-kernel')
        self.build()
        self.assertEqual(media.identity(disk), original)
        self.assertEqual(media.fat_file(self.out / 'boot.img', 'EFI/BOOT/BOOTAA64.EFI'),
                         self.efi.read_bytes())

    def test_fat_userspace_survives_kernel_update(self):
        self.a.with_world = False
        self.a.prebuilt = None
        self.a.fat_root = self.base / 'root.fat'
        with self.a.fat_root.open('wb') as disk:
            disk.truncate(32 << 20)
        subprocess.run(['mformat', '-i', self.a.fat_root, '::'], check=True)
        init = self.base / 'init'
        init.write_bytes(b'initial userspace')
        subprocess.run(['mcopy', '-i', self.a.fat_root, init, '::/init'], check=True)
        self.build()
        self.efi.write_bytes(b'next kernel')
        self.build()
        self.assertEqual(media.fat_file(self.out / 'boot.img', 'init'), init.read_bytes())
        self.assertFalse((self.out / 'provision.img').exists())

    def test_externally_modified_disk_is_preserved(self):
        self.a.split = True
        self.build()
        with (self.out / 'data.img').open('r+b') as disk:
            disk.seek(-1, 2)
            disk.write(b'Z')
        with self.assertRaisesRegex(ValueError, 'modified outside'):
            self.build()
        with (self.out / 'data.img').open('rb') as disk:
            disk.seek(-1, 2)
            self.assertEqual(disk.read(1), b'Z')

    def test_new_board_payload_and_interrupted_publication(self):
        self.a.split = True
        driver = self.base / 'station'
        self.a.data_input = [driver]
        driver.write_bytes(b'old firmware')
        self.build()
        old = media.identity(self.out / 'data.img')
        driver.write_bytes(b'updated firmware')
        rename = Path.replace

        def fail_boot(path, target):
            if target == self.out / 'boot.img':
                raise OSError('interrupted after publishing the data image')
            return rename(path, target)

        with patch.object(Path, 'replace', fail_boot):
            with self.assertRaisesRegex(OSError, 'interrupted'):
                self.build()
        self.assertNotEqual(old, media.identity(self.out / 'data.img'))
        self.build()
        fields = media.read_manifest(media.fat_file(self.out / 'boot.img', 'A20OS.MANIFEST'))
        state = json.loads((self.out / 'state.json').read_text())
        self.assertEqual(fields['dev_data'], state['data'])
        self.assertEqual(state['provision'], media.identity(self.out / 'data.img'))

    def test_rejects_another_instance_and_external_loader_symlinks(self):
        self.a.with_world = False
        self.a.prebuilt = None
        self.build()
        esp = self.copy_esp(self.out / 'boot.img')
        manifest = esp / 'A20OS.MANIFEST'
        expected = manifest.read_bytes()
        manifest.write_bytes(expected.replace(b'dev_instance=pc', b'dev_instance=other'))
        with self.assertRaisesRegex(ValueError, 'different build'):
            media.install_esp(self.out, esp)
        manifest.write_bytes(expected)
        loader = esp / 'EFI/BOOT/BOOTX64.EFI'
        loader.unlink()
        loader.symlink_to(self.efi)
        with self.assertRaisesRegex(ValueError, 'regular ESP file'):
            media.install_esp(self.out, esp)
        self.assertEqual(self.efi.read_bytes(), b'first-kernel')

    def test_private_base_with_zero_local_packages_ignores_kernel_package(self):
        self.a.prebuilt = None
        self.a.sign_key = ''
        self.a.split = True
        inputs = ImageInputs('local', 'upstream', {'a20-kernel': 'before'})
        builds = []

        def private_base(args, record_selection):
            builds.append(True)
            record_selection([])
            return self.world.open('r+b')

        with patch.object(media, 'ROOT', self.base):
            media.build_media(self.a, [], private_base, lambda *_: inputs)
            disk = media.identity(self.out / 'data.img')
            inputs.payloads['a20-kernel'] = 'after'
            self.efi.write_bytes(b'latest kernel')
            media.build_media(self.a, [], private_base, lambda *_: inputs)
        self.assertEqual(builds, [True])
        self.assertEqual(media.identity(self.out / 'data.img'), disk)


class DevelopmentCommands(unittest.TestCase):
    def dry_run(self, *args):
        return subprocess.run([TOOLS / 'a20', *args, '--dry-run'], capture_output=True,
                              text=True)

    def test_routes_native_handoffs_and_uefi(self):
        for instance in ('x86_64-laptop-uefi', 'surface-laptop-7-desktop'):
            result = self.dry_run('package', instance, '--split')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('dev-uefi', result.stdout)
            self.assertIn('DEV_SPLIT=1', result.stdout)
        handoff = self.dry_run('package', 'licheerv-nano-e-tftp', '--dev')
        self.assertEqual(handoff.returncode, 0, handoff.stderr)
        self.assertIn('kernel-bundle', handoff.stdout)
        self.assertNotEqual(self.dry_run('package', 'licheerv-nano-e-tftp',
                                          '--esp', '/mnt/esp').returncode, 0)
        self.assertNotEqual(self.dry_run('package', 'surface-laptop-7-shell',
                                          '--split').returncode, 0)

    def test_direct_world_console_and_desktop(self):
        for instance, gui in [('xfce-riscv64', 1), ('xfce-aarch64', 1),
                              ('xfce-loongarch64', 1), ('xfce-x86_64', 1), ('cli-x86_64', 0)]:
            for flags, target in [((), 'run-world-auto'), (('--dev',), 'run-world-dev')]:
                result = self.dry_run('run', instance, *flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(target, result.stdout)
                self.assertIn(f'DEV_WORLD_GUI={gui}', result.stdout)
