"""Production StarFive EQOS GMAC ring and managed teardown; hardware/core boundaries modeled."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class StarfiveGmacLifecycle(unittest.TestCase):
    def test_ring_packets_partial_probe_and_retained_stop(self):
        source = (ROOT / 'kernel/drivers/net/starfive_gmac.c').read_text()
        source = re.sub(r'^#include[^\n]*\n', '', source, flags=re.M)
        code = (ROOT / 'tests/tools/tests/starfive_gmac_lifecycle_host.c').read_text()
        code = code.replace('/* PRODUCTION */', source)
        with tempfile.TemporaryDirectory(prefix='a20-starfive-gmac-') as folder:
            path = Path(folder) / 'gmac.c'
            path.write_text(code)
            binary = path.with_suffix('')
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                            '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                            '-fno-omit-frame-pointer',
                            '-fno-pie', '-no-pie', str(path), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=10)


if __name__ == '__main__':
    unittest.main()
