"""Production measurement control, writer quiescence, snapshots and epochs."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import importlib.util
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


def ports(path):
    files = {
        'core/cpu.h': '''#pragma once
#include <stdint.h>
#include <stddef.h>
extern _Thread_local unsigned test_cpu;
static inline unsigned arch_current_cpu_id(void) { return test_cpu; }
''',
        'core/preempt.h': '''#pragma once
#include <assert.h>
extern _Thread_local unsigned test_preempt;
static inline void preempt_disable(void) { test_preempt++; }
static inline void preempt_enable(void) { assert(test_preempt); test_preempt--; }
''',
        'core/sync.h': '''#pragma once
#include <pthread.h>
#include <assert.h>
typedef pthread_mutex_t mutex_t;
#define MUTEX_INIT PTHREAD_MUTEX_INITIALIZER
static inline void mutex_lock(mutex_t *m) { assert(!pthread_mutex_lock(m)); }
static inline void mutex_unlock(mutex_t *m) { assert(!pthread_mutex_unlock(m)); }
''',
        'core/timer.h': '''#pragma once
#include <stdint.h>
#define TICKS_PER_SEC 1000
uint64_t timer_get_ticks(void);
''',
        'core/random.h': '#include <stddef.h>\nvoid random_fill(void *, size_t);\n',
        'core/errno.h': '#include <errno.h>\n',
        'core/stdio.h': '#include <stdio.h>\n',
        'core/string.h': '#include <string.h>\n',
        'proc/proc.h': '#include <stdint.h>\nvoid proc_sleep_until(uint64_t);\n',
        'sys/syscall.h': '''#pragma once
#include <stdint.h>
#define SYSCALL_PROFILE_MAX 1024
typedef struct { uint64_t count,cycles; } syscall_prof_t;
extern syscall_prof_t sys_prof[SYSCALL_PROFILE_MAX];
void syscall_profile_reset(void);
''',
    }
    for name, content in files.items():
        target = path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)


class PerfWindow(unittest.TestCase):
    def test_real_control_and_syscall_epochs_with_concurrent_updates(self):
        dispatch = (ROOT / 'kernel/syscall/syscall.c').read_text()
        profile = dispatch[dispatch.index('static inline a20_perf_token_t syscall_profile_now('):
                           dispatch.index('void syscall_profile_reset(')]
        fixture = (ROOT / 'tests/tools/tests/perf_windows_host.c').read_text().replace('/* PROFILE */', profile)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            ports(path)
            source = path / 'test.c'
            source.write_text(fixture)
            binary = path / 'test'
            subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror', '-pthread',
                            '-fsanitize=address,undefined', '-I' + str(path),
                            '-I' + str(ROOT / 'kernel/include'), str(source),
                            str(ROOT / 'kernel/core/perf.c'), str(ROOT / 'kernel/core/perf_window.c'),
                            '-o', str(binary)], check=True)
            result = subprocess.run([str(binary)], check=True, timeout=30, capture_output=True, text=True)
            spec = importlib.util.spec_from_file_location('perf_window_analysis', ROOT / 'tools/bench/a20-perf-diff.py')
            analysis = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(analysis)
            before = analysis.parse_snapshot(result.stdout.split('PERF_BEFORE\n', 1)[1].split('PERF_BEFORE_END', 1)[0])
            after = analysis.parse_snapshot(result.stdout.split('PERF_AFTER\n', 1)[1].split('PERF_AFTER_END', 1)[0])
            comparison = analysis.diff(before, after)
            self.assertEqual(comparison['ticks_per_second'], 1000)
            self.assertEqual(comparison['syscalls'][0]['count'], 1)
            self.assertEqual(comparison['syscalls'][0]['ticks'], 25)
            for changed in ('window_generation', 'window_boot_token', 'window_start_ticks', 'ticks_per_second'):
                invalid = dict(after, **{changed: after[changed] + 1})
                with self.assertRaises(ValueError):
                    analysis.diff(before, invalid)
            for missing in ('snapshot_complete', 'vma_lookups', 'syscall_39_ticks'):
                invalid = dict(after)
                del invalid[missing]
                with self.assertRaises(ValueError):
                    analysis.validate(invalid)
            with self.assertRaises(ValueError):
                analysis.diff(before, after, ticks_per_second=2000)
            print(result.stdout.splitlines()[-1])


if __name__ == '__main__':
    unittest.main()
