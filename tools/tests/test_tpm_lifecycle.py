"""Production polling TPM TIS FIFO and managed stop, with register boundaries modeled."""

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


class TpmLifecycle(unittest.TestCase):
    def test_fifo_framing_timeouts_and_retained_stop(self):
        source = (ROOT / 'kernel/drivers/security/tpm.c').read_text()
        production = re.sub(r'^#include[^\n]*\n', '', source, flags=re.M)
        generated = (ROOT / 'tests/tools/tests/tpm_lifecycle_host.c').read_text()
        generated = generated.replace('/* PRODUCTION */', production)
        with tempfile.TemporaryDirectory(prefix='a20-tpm-lifetime-') as folder:
            code = Path(folder) / 'tpm.c'
            code.write_text(generated)
            binary = code.with_suffix('')
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                            '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                            '-fno-pie', '-no-pie', str(code), '-o', str(binary)],
                           check=True)
            subprocess.run([str(binary)], check=True, timeout=10)


if __name__ == '__main__':
    unittest.main()
