"""Exercise production diagnostic collectors, including concurrent producers."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from .test_perf_windows import ports
ROOT = Path(__file__).resolve().parents[3]

class Diagnostics(unittest.TestCase):
    def test_collectors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            ports(path)
            files = {
                'core/types.h': '#include <stdint.h>\n#include <stddef.h>\n',
                'core/stdio.h': '#include <stdio.h>\n#include <stdarg.h>\n',
                'core/lock.h': '''#pragma once
#include <pthread.h>
#include <assert.h>
#include "core/cpu.h"
#include "core/preempt.h"
typedef pthread_mutex_t spinlock_t;
#define SPINLOCK_INIT PTHREAD_MUTEX_INITIALIZER
static inline void spin_init(spinlock_t *p) { assert(!pthread_mutex_init(p, 0)); }
static inline uint64_t spin_lock_irqsave(spinlock_t *p) { assert(!pthread_mutex_lock(p)); return 0; }
static inline void spin_unlock_irqrestore(spinlock_t *p, uint64_t f) { (void)f; assert(!pthread_mutex_unlock(p)); }
''',
                'core/klog.h': 'const char *klog_boot_id(void);\n#define KLOG_INFO 1\n#define klog_event(...) ((void)0)\n',
                'core/version.h': '#define A20OS_VERSION "host-test"\n',
                'drivers/core/driver_core.h': '#pragma once\nstruct board {const char *name;};\nextern struct board *current_board;\n',
                'mm/slab.h': '#include <stdlib.h>\nextern int fail_alloc;\n#define kmalloc(n) (fail_alloc ? NULL : malloc(n))\n#define kfree(p) free(p)\n',
            }
            for name, value in files.items():
                dest = path / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(value)
            source = path / 'test.c'
            source.write_text('#include "drivers/core/driver_core.h"\n' + (ROOT / 'tests/tools/tests/diagnostics_host.c').read_text())
            binary = path / 'test'
            subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror', '-pthread',
                            '-fsanitize=address,undefined', '-DCONFIG_A20_DIAG_BOOT=1',
                            '-DCONFIG_A20_DIAG_RECORDS=16', '-DCONFIG_A20_TRACE=1',
                            '-DCONFIG_A20_TRACE_RECORDS=16', '-DCONFIG_NR_CPUS=4',
                            '-I'+str(path), '-I'+str(ROOT/'kernel/include'), str(source),
                            str(ROOT/'kernel/core/diagnostics/trace.c'),
                            str(ROOT/'kernel/core/diagnostics/porting.c'),
                            str(ROOT/'kernel/core/report/report.c'), '-o', str(binary)], check=True)
            result = subprocess.run([str(binary)], check=True, capture_output=True, text=True, timeout=30)
            for part in ('TRACE', 'PORTING'):
                records = [json.loads(line) for line in result.stdout.split(part+'\n', 1)[1].split(part+'_END',1)[0].splitlines() if line]
                self.assertTrue(records[-1]['complete'])
                from .test_observe import parse_jsonl
                parse_jsonl('\n'.join(json.dumps(row) for row in records), 'trace' if part == 'TRACE' else 'porting')
                if part == 'TRACE':
                    events = [r for r in records if r['kind'] == 'event']
                    self.assertEqual(len(events), records[-1]['events'])
                    self.assertEqual([r['seq'] for r in events], list(range(185,201)))
                    latency = next(r for r in records if r['kind'] == 'latency')
                    self.assertEqual(latency['samples'],100)
                    self.assertEqual(sum(latency['log2_buckets']),100)
                else:
                    checks = [r for r in records if r['kind'] == 'check']
                    self.assertEqual(len(checks),16)
                    self.assertEqual(checks[0]['subject'],'uart"\n')
                    self.assertTrue(any(r.get('state') == 'untested' for r in records))
            print(result.stdout.splitlines()[-1])
