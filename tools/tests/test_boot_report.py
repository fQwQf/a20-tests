"""Production boot-report snapshots, backing classification, and instance policy."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tools/cli'))
from a20_instance import InstanceError, parse_instance
from a20_derive import derive_make_vars
from a20_validate import validate_instance


def section(path, start, end):
    text = (ROOT / path).read_text()
    return text[text.index(start):text.index(end, text.index(start))]


class BootReport(unittest.TestCase):
    def compile_run(self, source):
        with tempfile.TemporaryDirectory() as directory:
            source_path = Path(directory) / 'test.c'
            source_path.write_text(source)
            binary = source_path.with_suffix('')
            subprocess.run(['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                            '-fsanitize=address,undefined', str(source_path), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)

    def test_production_snapshot_is_bounded_concurrent_safe_and_does_not_replay_into_ring(self):
        record = section('kernel/include/core/klog.h', 'typedef struct klog_record', '\nvoid klog_init')
        declarations = section('kernel/include/core/klog.h', 'typedef struct klog_snapshot', '/* Persistent writer')
        renderer = section('kernel/core/report/boot_report.c', 'static char init_path', 'static void boot_report_print')
        writer = section('kernel/include/core/report.h', 'typedef struct report_writer', '#endif')
        writer += '\n' + '\n'.join(line for line in (ROOT / 'kernel/core/report/report.c').read_text().splitlines() if not line.startswith('#include'))
        records = section('kernel/core/klog.c', 'static void klog_parse_facility', '#endif /* CONFIG_KLOG_ENABLED */')
        select = section('kernel/core/klog.c', 'void klog_snapshot_select', '\n#endif')
        errors = section('kernel/core/klog.c', 'int klog_has_errors', '#if CONFIG_BOOT_REPORT')
        event = section('kernel/core/klog.c', 'static int klog_vwrite', 'void klog_write(')
        event += section('kernel/core/klog.c', 'int klog_event_write', 'int klog_has_errors')
        fixture = (ROOT / 'tests/tools/tests/boot_report_host.c').read_text()
        source = fixture.replace('/* RECORD */', record + declarations)
        source = source.replace('/* FORMATTER */', writer + records + errors + select + renderer + event)
        self.compile_run(source)
        provider = """
static unsigned provider_bytes;
static int a20_diag_summary(report_writer_t *w) {
    for (unsigned i=0; i<provider_bytes; i++) report_printf(w, "x");
    return w->error;
}
"""
        variant = '#define CONFIG_A20_DIAG_BOOT 1\n' + fixture.replace('/* RECORD */', record + declarations)
        variant = variant.replace('/* FORMATTER */', writer + provider + records + errors + select + renderer + event)
        variant = variant.replace('assert(!held); return 0;', """
    provider_bytes = 10000;
    assert(boot_report_format(buffer, sizeof(buffer)) > 0);
    unsigned shown = 0;
    assert(sscanf(strstr(buffer,"diagnostics: shown="),"diagnostics: shown=%u",&shown)==1);
    assert(shown < klog_runtime_report_max_records && strstr(buffer,"===== END BOOT REPORT ====="));
    provider_bytes = 20000;
    assert(boot_report_format(buffer,sizeof(buffer)) == -ENOSPC);
    assert(!held); return 0;
""")
        self.compile_run(variant)

    def test_disabled_event_can_be_ignored_without_evaluating_arguments(self):
        event=section('kernel/include/core/klog.h','int klog_event_write','int klog_has_errors')
        self.compile_run('#include <assert.h>\n#define CONFIG_KLOG_ENABLED 0\n'+event+"""
int main(void) {
    int side_effect=0;
    klog_event(1,"test","%d",++side_effect);
    assert(klog_event(1,"test","%d",++side_effect)==0);
    assert(side_effect==0);
    return 0;
}
""")

    def test_writer_backing_uses_actual_file_not_policy_or_path(self):
        source = section('kernel/core/klog_disk.c', 'static const char *klog_file_storage', 'static void klog_sync_file')
        self.compile_run('''
#include <assert.h>
#include <string.h>
#define FS_TYPE_RAMFS 1
#define FS_TYPE_FAT32 2
#define FS_TYPE_EXT4 3
#define FS_TYPE_NTFS 8
#define FS_TYPE_LITTLEFS 11
typedef struct { int type; } mount_t;
typedef struct { mount_t *mnt; } vnode_t;
typedef struct { vnode_t *vnode; } vfile_t;
''' + source + '''
int main(void) {
    assert(!strcmp(klog_file_storage(NULL), "unknown"));
    mount_t mount = {FS_TYPE_RAMFS}; vnode_t node = {&mount}; vfile_t file = {&node};
    assert(!strcmp(klog_file_storage(&file), "ram"));
    mount.type = FS_TYPE_FAT32; assert(!strcmp(klog_file_storage(&file), "persistent"));
    mount.type = FS_TYPE_EXT4; assert(!strcmp(klog_file_storage(&file), "persistent"));
    mount.type = 10; assert(!strcmp(klog_file_storage(&file), "unknown"));
    return 0;
}
''')

    def test_instance_report_is_opt_in_and_validated(self):
        inst = parse_instance(ROOT / 'instances/qemu-riscv64.toml')
        self.assertIsNone(inst.log.report)
        self.assertFalse(any(arg.startswith('LOG_REPORT=') for arg in derive_make_vars(inst)))
        for mode in ('off', 'error', 'always'):
            configured = replace(inst, log=replace(inst.log, report=mode))
            self.assertEqual(validate_instance(configured, ROOT), [])
            self.assertIn('LOG_REPORT=' + mode, derive_make_vars(configured))
        invalid = replace(inst, log=replace(inst.log, report='invalid'))
        self.assertTrue(any('log.report' in error for error in validate_instance(invalid, ROOT)))
        screen = parse_instance(ROOT / 'instances/x86_64-laptop-shell.toml')
        self.assertIsNone(screen.log.report)

    def test_writer_health_exposes_short_writes_errors_and_size_cap(self):
        health = section('kernel/core/klog_disk.c', 'const char *klog_disk_storage(void)',
                         'static int flush_batch')
        flush = section('kernel/core/klog_disk.c', 'static int flush_batch',
                        'static void klog_disk_drain_locked')
        self.compile_run('''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#define EIO 5
#define kerr(...) ((void)0)
static int g_ready = 1, g_io_error, g_full, g_diag_write;
static const char *g_storage = "ram";
static void *g_current_vf = (void *)1, *g_boot_vf = (void *)2;
static uint64_t g_bytes, limit = 1000;
static int write_result = -999;
static uint64_t klog_max_bytes(void) { return limit; }
static int vfs_lseek_vfile(void *vf, int off, int whence) { (void)vf; (void)off; (void)whence; return 0; }
static int vfs_kernel_write_file(void *vf, const void *data, size_t n) { (void)vf; (void)data; return write_result == -999 ? (int)n : write_result; }
''' + health + flush + '''
int main(void) {
    assert(!strcmp(klog_disk_storage(), "ram") && !strcmp(klog_disk_health(), "ready"));
    assert(flush_batch("abcd", 4) == 0 && g_bytes == 4 && !g_diag_write);
    write_result = 2; flush_batch("abcd", 4);
    assert(!strcmp(klog_disk_health(), "io-error") && g_diag_write);
    g_io_error = 0; write_result = -7; assert(flush_batch("abcd", 4) == -7);
    assert(!strcmp(klog_disk_health(), "io-error"));
    g_io_error = 0; write_result = -999; limit = g_bytes;
    flush_batch("abcd", 4); assert(!strcmp(klog_disk_health(), "capped"));
    g_full = 0; g_current_vf = NULL; assert(!strcmp(klog_disk_health(), "metadata-unavailable"));
    g_ready = 0; assert(!strcmp(klog_disk_health(), "unavailable"));
    assert(!strcmp(klog_disk_storage(), "none")); return 0;
}
''')

    def test_manifest_options_types_bounds_and_make_derivation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'screen.toml'
            base = 'arch = "riscv64"\n[log]\nreport = "always"\n'
            path.write_text(base + 'report_window_ms = 1251\nreport_settle_ms = 0\n'
                            'report_max_records = 0\nreport_context = false\n')
            inst = parse_instance(path)
            self.assertEqual(validate_instance(inst, ROOT), [])
            values = derive_make_vars(inst)
            for expected in ('LOG_REPORT_WINDOW_MS=1251', 'LOG_REPORT_SETTLE_MS=0',
                             'LOG_REPORT_MAX_RECORDS=0', 'LOG_REPORT_CONTEXT=0'):
                self.assertIn(expected, values)
            for field, upper in (('report_window_ms', 120000), ('report_settle_ms', 10000),
                                 ('report_max_records', 48)):
                for value in (-1, upper + 1):
                    path.write_text(base + f'{field} = {value}\n')
                    self.assertTrue(any(field in err for err in validate_instance(parse_instance(path), ROOT)))
                path.write_text(base + f'{field} = true\n')
                with self.assertRaises(InstanceError):
                    parse_instance(path)
            path.write_text(base + 'report_context = "false"\n')
            with self.assertRaises(InstanceError):
                parse_instance(path)
            for disabled in ('enabled', 'console'):
                path.write_text(base + f'{disabled} = false\n')
                self.assertTrue(any('log.report' in err for err in validate_instance(parse_instance(path), ROOT)))

    def test_runtime_report_policy_requires_exact_tokens_and_preserves_logging(self):
        policy = section('kernel/core/report/boot_report.c', 'static const char *klog_arg_value', 'static char init_path')
        logging = section('kernel/core/klog.c', 'static const char *klog_arg_value', '/* Link-time fallbacks')
        logging = logging.replace('klog_arg_value', 'logging_arg_value')
        self.compile_run('''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define KLOG_REPORT_OFF 0
#define KLOG_REPORT_ERROR 1
#define KLOG_REPORT_ALWAYS 2
#define KLOG_REPORT_RECORDS 48U
#define KLOG_DEBUG 0
#define KLOG_INFO 1
#define KLOG_WARN 2
#define KLOG_ERR 3
#define KLOG_MODE_AUTO 0
#define KLOG_MODE_PARTITION 1
#define KLOG_MODE_ROOTFS 2
#define KLOG_MODE_RAM 3
#define KLOG_MODE_ESP 4
#define CONFIG_KLOG_ENABLED enabled
static int enabled = 1, klog_runtime_report, klog_runtime_mode, klog_level;
static int klog_runtime_console = 1, klog_runtime_persistent = 1;
static uint64_t klog_runtime_max_bytes = 65536;
static unsigned klog_runtime_report_window_ms = 10000, klog_runtime_report_settle_ms = 500;
static unsigned klog_runtime_report_max_records = 48, klog_runtime_report_context = 1;
static const char *args;
static const char *bootargs_get(void) { return args; }
''' + logging + policy + '''
int main(void) {
    args = "unrelated=a20.log.report=always"; klog_configure(); boot_report_configure();
    assert(boot_report_mode() == KLOG_REPORT_OFF);
    args = "a20.log.report=always a20.log.mode=ram"; klog_configure(); boot_report_configure();
    assert(boot_report_mode() == KLOG_REPORT_ALWAYS && klog_mode() == KLOG_MODE_RAM);
    args = "a20.log.report=error"; klog_configure(); boot_report_configure(); assert(boot_report_mode() == KLOG_REPORT_ERROR);
    args = "a20.log.report=always-invalid"; klog_configure(); boot_report_configure(); assert(boot_report_mode() == KLOG_REPORT_ERROR);
    args = "a20.log.report=off"; klog_configure(); boot_report_configure();
    assert(boot_report_mode() == KLOG_REPORT_OFF && klog_persistent_enabled());
    args = "a20.log.report_window_ms=1501 a20.log.report_settle_ms=0 "
           "a20.log.report_max_records=2 a20.log.report_context=0"; klog_configure(); boot_report_configure();
    assert(boot_report_window_ms() == 1501 && boot_report_settle_ms() == 0);
    assert(klog_runtime_report_max_records == 2 && !klog_runtime_report_context);
    args = "a20.log.report_window_ms=120001 a20.log.report_settle_ms=-1 "
           "a20.log.report_max_records=49 a20.log.report_context=1suffix"; klog_configure(); boot_report_configure();
    assert(boot_report_window_ms() == 1501 && !boot_report_settle_ms());
    assert(klog_runtime_report_max_records == 2 && !klog_runtime_report_context);
    args = "a20.log.report_window_ms=18446744073709551616 a20.log.report_max_records=2ms"; klog_configure(); boot_report_configure();
    assert(boot_report_window_ms() == 1501 && klog_runtime_report_max_records == 2);
    args = "a20.log.report_window_ms=0 a20.log.report_max_records=0"; klog_configure(); boot_report_configure();
    assert(boot_report_window_ms() == 0 && klog_runtime_report_max_records == 0);
    enabled = 0; args = "a20.log.report=always"; klog_configure(); boot_report_configure();
    assert(!klog_console_enabled());
    return 0;
}
''')

    def test_screen_worker_waits_for_errors_and_exits_after_one_window(self):
        worker = section('kernel/core/report/boot_report.c', 'static void boot_report_thread(void)', '\nvoid boot_report_start')
        self.compile_run('''
#include <assert.h>
#include <stdint.h>
#define KLOG_REPORT_ALWAYS 2
#define MS_TO_TICKS(n) (n)
static uint64_t now, error_at;
static int mode, reports, exits;
static unsigned window = 10000, settle = 500;
static void *proc_current(void) { return (void *)1; }
static void proc_set_name(void *p, const char *name) { (void)p; (void)name; }
static uint64_t timer_get_ticks(void) { return now; }
static void proc_sleep_until(uint64_t deadline) { assert(deadline > now); now = deadline; }
static int klog_has_errors(void) { return error_at && now >= error_at; }
static int boot_report_mode(void) { return mode; }
static unsigned boot_report_window_ms(void) { return window; }
static unsigned boot_report_settle_ms(void) { return settle; }
static void boot_report_print(void) { reports++; }
static void proc_exit(int code) { assert(code == 0); exits++; }
''' + worker + '''
int main(void) {
    mode = 1; boot_report_thread(); assert(now == 10000 && reports == 0 && exits == 1);
    now = 0; error_at = 1000; boot_report_thread();
    assert(now == 1500 && reports == 1 && exits == 2);
    now = 0; error_at = 0; mode = KLOG_REPORT_ALWAYS; boot_report_thread();
    assert(now == 10000 && reports == 2 && exits == 3);
    now = 0; window = 1251; boot_report_thread();
    assert(now == 1251 && reports == 3 && exits == 4);
    now = 0; window = 0; mode = 1; boot_report_thread();
    assert(now == 0 && reports == 3 && exits == 5);
    now = 0; window = 120000; settle = 0; error_at = 500; boot_report_thread();
    assert(now == 500 && reports == 4 && exits == 6);
    return 0;
}
''')

    def test_make_source_selection_actually_omits_disabled_modules(self):
        recipe = 'log-selection:;@echo $(filter kernel/core/klog% kernel/core/report/%,$(KERNEL_SRC))'
        def sources(*flags):
            result = subprocess.run(['make', '-s', '--no-print-directory', 'ARCH=riscv64',
                                     *flags, '--eval=' + recipe, 'log-selection'], cwd=ROOT,
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.split()
        default = sources()
        self.assertIn('kernel/core/klog.c', default)
        self.assertIn('kernel/core/klog_disk.c', default)
        self.assertFalse(any('/report/' in s for s in default))
        self.assertEqual(sources('LOG_ENABLED=0'), ['kernel/core/klog_stub.c'])
        manual = sources('LOG_BOOT_REPORT=1', 'LOG_PERSISTENT=0')
        self.assertIn('kernel/core/report/boot_report.c', manual)
        self.assertNotIn('kernel/core/klog_disk.c', manual)
        self.assertNotIn('kernel/core/klog_stub.c', manual)
        self.assertIn('kernel/core/report/console.c', sources('LOG_REPORT=always'))
        inst = parse_instance(ROOT / 'instances/qemu-riscv64-report.toml')
        self.assertIn('LOG_BOOT_REPORT=1', derive_make_vars(inst))
        for policy in (replace(inst.log, boot_report=False, report='always'),
                       replace(inst.log, enabled=False)):
            self.assertTrue(validate_instance(replace(inst, log=policy), ROOT))

    def test_report_console_releases_interrupts_between_bounded_chunks(self):
        source = '\n'.join(line for line in (ROOT / 'kernel/core/report/console.c').read_text().splitlines()
                           if not line.startswith('#include'))
        self.compile_run('''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef int spinlock_t;
spinlock_t klog_console_lock;
static int held, calls, sleeps, first = 1;
static size_t sent;
static int klog_console_enabled(void) { return 1; }
static int spin_trylock_irqsave(spinlock_t *p, uint64_t *f) {
    (void)p; (void)f; assert(!held);
    if(first) {first = 0; return 0;} held = 1; return 1;
}
static void spin_unlock_irqrestore(spinlock_t *p, uint64_t f) { (void)p; (void)f; assert(held); held = 0; }
static void console_emit_locked(const char *s, size_t n) { assert(s && held && n <= 64); sent += n; calls++; }
static uint64_t timer_get_ticks(void) { return sleeps; }
static void proc_sleep_until(uint64_t t) { assert(!held && t == (uint64_t)sleeps + 1); sleeps++; }
''' + source + '''
int main(void) {
 char report[16384] = {0}; klog_console_replay(report, sizeof(report));
 assert(sent == sizeof(report) && calls == 256 && sleeps == 256 && !held);
 return 0;
}
''')

    def test_generic_providers_handle_failure_and_buffer_exhaustion(self):
        writer = section('kernel/include/core/report.h', 'typedef struct report_writer', '#endif')
        source = '\n'.join(line for line in (ROOT / 'kernel/core/report/report.c').read_text().splitlines()
                           if not line.startswith('#include'))
        fixture = ('''
#include <assert.h>
#include <stddef.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
''' + writer + source + '''
static int ok(report_writer_t *w, const void *p) { report_printf(w, "value=%d\\n", *(const int *)p); return 0; }
static int failed(report_writer_t *w, const void *p) { (void)w; (void)p; return -5; }
int main(void) {
 char buf[128]; int value = 42;
 const report_section_t sections[] = {{"custom", ok}, {"failure", failed}, {"after", ok}};
 report_writer_t w = {.buffer=buf, .capacity=sizeof(buf)};
 assert(report_sections(&w, sections, 3, &value) > 0);
 assert(strstr(buf, "value=42") && strstr(buf, "section failure: unavailable (-5)"));
 w = (report_writer_t){.buffer=buf, .capacity=4};
 assert(report_sections(&w, sections, 3, &value) == -ENOSPC);
 return 0;
}
''')
        self.compile_run(fixture)
        formatter = (ROOT / 'kernel/core/printf.c').read_text()
        core = formatter[formatter.index('static int utoa'):formatter.index('typedef struct { char buf[1024]')]
        core += formatter[formatter.index('typedef struct { char *out;'):]
        prefix = ('#include <stdint.h>\n#include <sys/types.h>\n'
                  '#define vsnprintf report_kernel_vsnprintf\n#define snprintf report_kernel_snprintf\n')
        # Exercise the kernel formatter's clipped return count as well as libc.
        self.compile_run(fixture.replace(writer + source, prefix + core + writer + source))


if __name__ == '__main__':
    unittest.main()
