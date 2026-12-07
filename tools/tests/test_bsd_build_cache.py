"""BSD whole-object cache input and output identity."""
import hashlib
import importlib.util
import json
from argparse import Namespace
from pathlib import Path
import sys
import tempfile
import unittest

PROBE = Path(__file__).resolve().parents[3] / 'tools/probes/probe-bsd-core.py'
spec = importlib.util.spec_from_file_location('bsd_probe', PROBE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class BsdCacheTests(unittest.TestCase):
    def test_header_contents_and_build_options_change_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            port = root / 'kernel/net/backends/bsd'
            port.mkdir(parents=True)
            header = root / 'kernel/include/shared.h'
            header.parent.mkdir(parents=True)
            header.write_text('#define LIMIT 1\n')
            args = Namespace(arch='x86_64', cc=sys.executable, nr_cpus=4)

            def key():
                return probe.build_key(root, port, args, 'compiler', lambda tool: sys.executable)

            first = key()
            header.touch()
            self.assertEqual(key(), first)
            header.write_text('#define LIMIT 2\n')
            second = key()
            self.assertNotEqual(second, first)
            args.nr_cpus = 1
            self.assertNotEqual(key(), second)

    def test_object_must_match_successful_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            obj = out / 'bsd-core-isolated.o'
            obj.write_bytes(b'original')
            manifest = out / 'manifest.json'
            self.assertFalse(probe.cache_hit(out, 'key'))
            manifest.write_text(json.dumps({
                'build_key': 'key',
                'partial_link': {'isolated_sha256': hashlib.sha256(obj.read_bytes()).hexdigest()},
            }))
            self.assertTrue(probe.cache_hit(out, 'key'))
            self.assertFalse(probe.cache_hit(out, 'different'))
            obj.write_bytes(b'damaged')
            self.assertFalse(probe.cache_hit(out, 'key'))
            manifest.write_text('{')
            self.assertFalse(probe.cache_hit(out, 'key'))


if __name__ == '__main__':
    unittest.main()
