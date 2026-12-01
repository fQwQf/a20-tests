"""Production PC speaker tone/cancellation and fallible port-owner teardown."""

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


class PcSpeakerLifecycle(unittest.TestCase):
    def test_tone_cancellation_checked_stop_and_port_claims(self):
        code = (ROOT / 'tests/tools/tests/pc_speaker_lifecycle_host.c').read_text()
        for marker, name in [('UAPI', 'kernel/include/uapi/a20/audio.h'),
                             ('AUDIO', 'kernel/include/drivers/audio/audio_core.h'),
                             ('PRODUCTION', 'kernel/drivers/audio/pc_speaker.c')]:
            source = re.sub(r'^#include[^\n]*\n', '', (ROOT / name).read_text(), flags=re.M)
            code = code.replace('/* ' + marker + ' */', source)
        with tempfile.TemporaryDirectory(prefix='a20-pc-speaker-') as folder:
            source = Path(folder) / 'speaker.c'
            source.write_text(code)
            binary = source.with_suffix('')
            subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                            '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                            '-fno-omit-frame-pointer', '-fno-pie', '-no-pie',
                            str(source), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=10)


if __name__ == '__main__':
    unittest.main()
