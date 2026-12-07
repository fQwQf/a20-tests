"""Exercise the shared raw-image quota with independent architectures and live leases."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'tools/packaging'))
sys.path.insert(0, str(ROOT/'tools'))
from world_cache import ImageInputs, acquire_base, image_key
from pkg import cmd_cached_image, cmd_cached_run


class WorldCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name)
        self.run_dir = self.store / "private"
        self.builds = []

    def acquire(self, name, size=64, capacity=128, count=2, builder=None):
        key = hashlib.sha256(name.encode()).hexdigest()

        def build(path, fd):
            self.builds.append(name)
            with path.open('wb') as f:
                f.truncate(size)
            images = list(self.store.glob('*.img'))
            self.assertLessEqual(len(images), count)
            self.assertLessEqual(sum(p.stat().st_size for p in images), capacity)

        return acquire_base(self.store, lambda: ImageInputs(key, key, {}), builder or build, size, capacity, count, self.run_dir)

    def test_shared_lru_across_arch_and_version(self):
        with self.acquire('xfce-x86-v1') as f:
            first = Path(f.name)
        with self.acquire('xfce-arm64') as f:
            second = Path(f.name)
        os.utime(second, (1, 1))
        self.acquire('xfce-x86-v1').close()
        self.acquire('xfce-rv64', size=32).close()  # count limit
        self.assertTrue(first.exists())
        self.assertFalse(second.exists())
        self.acquire('xfce-x86-v2', size=120, count=5).close()  # byte limit
        self.assertEqual(len(list(self.store.glob('*.img'))), 1)
        self.assertEqual(len(self.builds), 4)

    def test_leased_bases_and_lowered_limits(self):
        with self.acquire('x86'), self.acquire('arm'):
            with self.acquire('rv') as f:
                self.assertTrue(f.writable())
                self.assertEqual(os.fstat(f.fileno()).st_nlink, 0)
            with self.acquire('arm', count=1) as f:
                self.assertFalse(f.writable())
        self.acquire('arm', count=1).close()
        with self.acquire('huge', size=129) as a, self.acquire('huge', size=129) as b:
            self.assertFalse(Path(a.name).exists())
            a.write(b'private')
            a.flush()
            self.assertEqual(b.read(7), bytes(7))
        self.assertEqual(self.builds, ['x86', 'arm', 'rv', 'huge', 'huge'])
        self.assertEqual(len(list(self.store.glob('*.img'))), 1)

    def test_explicitly_disabled_cache_keeps_existing_entries(self):
        with self.acquire('arm') as base:
            existing = Path(base.name)
        def build(path, lock_fd):
            path.write_bytes(bytes(64))
        with acquire_base(self.store, None, build, 64, 128, 2, self.run_dir,
                          retain_allowed=False) as private:
            self.assertTrue(private.writable())
            self.assertEqual(os.fstat(private.fileno()).st_nlink, 0)
        self.assertEqual(list(self.store.glob('*.img')), [existing])

    def test_failure_or_abandoned_build_never_published(self):
        (self.store/'pending.img.tmp').touch()
        def fail(path, fd):
            self.assertFalse(path.with_suffix('.img.tmp').exists())
            path.with_suffix('.img.tmp').write_bytes(b'incomplete')
            raise RuntimeError('assembly failed')
        with self.assertRaises(RuntimeError):
            self.acquire('x86', builder=fail)
        self.assertFalse(list(self.store.glob('*.img*')))
        self.acquire('x86').close()

    def test_private_failure_cleans_partial_without_evicting(self):
        self.acquire('arm').close()
        self.run_dir.mkdir()
        (self.run_dir/'pending.img.tmp').touch()
        def fail(path, fd):
            self.assertEqual(list(self.run_dir.iterdir()), [])
            path.with_suffix('.img.tmp').touch()
            raise RuntimeError('mkfs failed')
        with self.assertRaisesRegex(RuntimeError, 'mkfs failed'):
            self.acquire('large', size=129, builder=fail)
        self.assertEqual(list(self.run_dir.iterdir()), [])
        self.acquire('arm').close()
        self.assertEqual(self.builds, ['arm'])

    def test_admission_failure_still_trims_to_new_budget(self):
        with self.acquire('x86'):
            self.acquire('arm').close()
            with self.acquire('rv', count=1, capacity=64) as disk:
                self.assertTrue(disk.writable())
            self.assertEqual(len(list(self.store.glob('*.img'))), 1)
            self.assertEqual(len(self.builds), 3)

    def test_lowered_limit_cannot_repin_an_idle_base_over_budget(self):
        with self.acquire('pinned'):
            self.acquire('idle').close()
            with self.acquire('idle', capacity=64) as disk:
                self.assertTrue(disk.writable())
                self.assertEqual(len(list(self.store.glob('*.img'))), 1)

    def test_changed_build_inputs_are_not_published(self):
        def identity(value):
            return hashlib.sha256(value.encode()).hexdigest()
        first, second = identity('first'), identity('second')
        def build(path, fd):
            path.write_bytes(bytes(64))
        keys = iter([ImageInputs(first, first, {}), ImageInputs(second, second, {})])
        with self.assertRaisesRegex(ValueError, 'inputs changed'):
            acquire_base(self.store, lambda: next(keys), build, 64, 128, 2, self.run_dir)
        self.assertFalse(list(self.store.glob('*.img*')))
        # apk can refresh its index during a successful build.
        keys = iter([ImageInputs(first, first, {}), ImageInputs(first, second, {})])
        with acquire_base(self.store, lambda: next(keys), build, 64, 128, 2, self.run_dir) as base:
            self.assertEqual(Path(base.name).stem, ImageInputs(first, second, {}).key([]))

    @unittest.skipUnless(shutil.which('qemu-system-x86_64'), 'requires QEMU')
    def test_qemu_opens_unlinked_writable_fdset(self):
        args = SimpleNamespace(publish_repo=False, size_mb='1', cache_max_mib=8, cache_max_images=2)
        command = ['qemu-system-x86_64', '-machine', 'q35', '-nodefaults', '-S',
                   '-display', 'none', '-qmp', 'stdio', '@WORLD_DRIVE@',
                   '-device', 'virtio-blk-pci,drive=xworld']
        with tempfile.TemporaryFile() as disk:
            disk.truncate(1 << 20)
            def launch(binary, argv):
                requests = ['qmp_capabilities', 'query-block', 'quit']
                run = subprocess.run(argv, pass_fds=(disk.fileno(),), text=True,
                                     input=''.join(json.dumps({'execute': r}) + '\n'
                                                   for r in requests),
                                     capture_output=True, timeout=10)
                self.assertEqual(run.returncode, 0, run.stderr)
                replies = [json.loads(line) for line in run.stdout.splitlines()]
                block = next(r['return'][0]['inserted'] for r in replies
                             if isinstance(r.get('return'), list))
                self.assertFalse(block['ro'])
                self.assertEqual(block['image']['virtual-size'], 1 << 20)
            with mock.patch('world_cache.acquire_base', return_value=disk), mock.patch(
                    'os.execvp', side_effect=launch) as execvp:
                cmd_cached_run(args, command)
                execvp.assert_called_once()

    def test_real_key_tracks_arch_config_and_payload(self):
        root = self.store
        for path in ['packages/world', 'packages/recipes', 'packages/patches',
                     'packages/overlay/xfce', 'tools/packaging']:
            (root/path).mkdir(parents=True, exist_ok=True)
        for path in ['tools/pkg.py', 'tools/img.py', 'packages/world/xfce.world']:
            (root/path).touch()
        (root/'packages/recipes/base.toml').write_text(
            '[package]\nname="base"\nversion="1"\ndescription="test"\nlicense="MIT"\n'
            '[[files]]\nsrc="{repo}/payload"\ndest="/bin/app"\n')
        payload = root/'payload'
        payload.write_bytes(b'one')
        args = SimpleNamespace(arch='x86_64', variant='test', world='xfce', size_mb='4096',
                               alpine='0', embedded_drivers=False, media_dir='/media', key_name='k',
                               sign_key='', media='', extra_overlay='', drivers='', ssh_pubkey='', recipes='base',
                               build_dir=root, repo_dir=root/'repo', out_dir=root/'out', keys_dir=root/'keys')
        before = image_key(root, args)
        args.arch = 'aarch64'
        self.assertNotEqual(before, image_key(root, args))
        args.arch = 'x86_64'
        self.assertEqual(before, image_key(root, args))
        payload.write_bytes(b'two')
        self.assertNotEqual(before, image_key(root, args))
        payload.write_bytes(b'one')
        generated = root/'build/overlay-xfce-x86_64'
        generated.mkdir(parents=True)
        self.assertNotEqual(before, image_key(root, args))
        generated.rmdir()
        extra = root/'custom'
        extra.mkdir()
        args.extra_overlay = 'custom'
        with_extra = image_key(root, args)
        self.assertNotEqual(before, with_extra)
        (extra/'payload').touch()
        self.assertNotEqual(with_extra, image_key(root, args))
        args.extra_overlay = ''
        (root/'packages/overlay/xfce/desktop.conf').touch()
        self.assertNotEqual(before, image_key(root, args))

    def test_kernel_payload_is_only_charged_when_installed(self):
        payloads = {'a20-kernel': 'v1', 'virtual-provider': 'v1'}
        def key():
            return ImageInputs('local', 'index', payloads.copy())
        def build(path, fd):
            self.builds.append(1)
            path.write_bytes(b'world')
            return ['virtual-provider']
        def acquire():
            return acquire_base(self.store, key, build, 5, 10, 2, self.run_dir)
        with acquire() as first:
            payloads['a20-kernel'] = 'v2'
            with acquire() as unchanged:
                self.assertEqual(unchanged.name, first.name)
            payloads['virtual-provider'] = 'v2'
            with acquire() as changed:
                self.assertNotEqual(changed.name, first.name)
        self.assertEqual(len(self.builds), 2)
        self.assertNotEqual(key().key(['a20-kernel']),
                            ImageInputs('local', 'index', {'a20-kernel':'v1'}).key(['a20-kernel']))

    def test_export_is_private_and_failed_board_step_preserves_output(self):
        args = SimpleNamespace(world='xfce', arch='x86_64', image_dir=self.store)
        output = self.store/'xfce-x86_64.img'
        output.write_bytes(b'previous')
        with self.acquire('base') as base:
            src = Path(base.name)
        with mock.patch('pkg.cached_base', return_value=src.open('rb')):
            with self.assertRaises(SystemExit):
                cmd_cached_image(args, ['false'])
        self.assertEqual(output.read_bytes(), b'previous')
        with mock.patch('pkg.cached_base', return_value=src.open('rb')):
            cmd_cached_image(args, [sys.executable, '-c',
                             'import sys;open(sys.argv[1],"r+b").write(b"pc")', '@WORLD_IMAGE@'])
        self.assertEqual(output.read_bytes()[:2], b'pc')
        self.assertEqual(src.read_bytes(), bytes(64))
        self.assertNotEqual(src.stat().st_ino, output.stat().st_ino)

    def test_simultaneous_misses_build_once(self):
        started = threading.Event()
        proceed = threading.Event()
        def slow(path, fd):
            self.builds.append('x86')
            started.set()
            self.assertTrue(proceed.wait(5))
            path.write_bytes(bytes(64))
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(self.acquire, 'x86', builder=slow)
            self.assertTrue(started.wait(5))
            second = pool.submit(self.acquire, 'x86', builder=slow)
            proceed.set()
            with first.result() as a, second.result() as b:
                self.assertEqual(os.fstat(a.fileno()).st_ino, os.fstat(b.fileno()).st_ino)
        self.assertEqual(self.builds, ['x86'])


if __name__ == '__main__':
    unittest.main()
