#!/usr/bin/env python3
"""Check the daily RV64 instance and runtime screen-report modes on private images."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'tools'), str(ROOT / 'tests/tools/qemu')]
import qemu
import check_serial_shell as shell
from a20_resource import Policy, Requirement, gate


def check(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    # Never overwrite a disk that the developer's running daily VM may hold.
    defines = [f'{name}={output / filename}' for name, filename in (
        ('FAT32_IMG', 'fat32.img'), ('FS_TEST_IMG', 'fs-test.img'),
        ('EXT4_IMG', 'ext4.img'), ('ISOFS_IMG', 'isofs.img'))]
    original = shell.commands
    probes = (
        "/bin/sleep 12 && echo A20_'QUIET_READY'",
        "cat /proc/a20/boot_report > /tmp/boot-report && grep -q '^schema: 1' /tmp/boot-report "
        "&& grep -q '^init: prepared pid=1' /tmp/boot-report && grep -q '^log: ram' /tmp/boot-report "
        "&& grep -q '^writer: ready' /tmp/boot-report && echo A20_'SNAPSHOT_OK'",
        "cat /tmp/boot-report",
        "cat /proc/a20/boot_report > /tmp/report-a & cat /proc/a20/boot_report > /tmp/report-b & wait; "
        "test -s /tmp/report-a && test -s /tmp/report-b && echo A20_'CONCURRENT_OK'",
    )
    shell.commands = lambda *a: probes + original(*a)
    result = {'status': 'failed', 'cases': []}
    try:
        for case, mode in (('off', 'off'), ('manual', 'off'), ('always', 'always'),
                           ('error', 'error'), ('configured', 'always'), ('logging-disabled', 'off')):
            compiled = case not in ('off', 'logging-disabled')
            active_probes = probes if compiled else (probes[0], "test ! -e /proc/a20/boot_report && echo A20_'TRIMMED_OK'")
            shell.commands = lambda *a: active_probes + original(*a)
            if case in ('off', 'manual', 'configured', 'logging-disabled'):
                # Same entry and kernel configuration as the daily command;
                # only image destinations differ to protect live guest disks.
                instance = ('qemu-riscv64-screen' if case == 'configured' else
                            'qemu-riscv64-report' if case == 'manual' else 'qemu-riscv64')
                extra = ['LOG_ENABLED=0'] if case == 'logging-disabled' else []
                command = ['tools/a20', 'run', instance, '--', '-j4', *defines, *extra]
            else:
                command = qemu.make_argv('_qemu_argv', ['ARCH=riscv64', 'LOG_BOOT_REPORT=1', *defines])
                bootargs = f'a20.log.report={mode} a20.log.mode=ram'
                if '-append' in command:
                    command[command.index('-append') + 1] += ' ' + bootargs
                else:
                    command += ['-append', bootargs]
            policy = Policy.from_env()
            gate(Requirement(1024 + policy.reserve_mem_mb, 1, policy.min_disk_mb), policy, ROOT,
                 wait=False, label='boot report ' + case)
            transcript, status = shell.run(['timeout', f'{args.timeout}s', *command], args.timeout + 20,
                                           'poweroff', False, 32)
            (output / (case + '.log')).write_bytes(transcript)
            text = transcript.decode(errors='replace')
            shell.validate_output(text, status, 'poweroff', False, 32)
            lines = text.replace('\r', '').splitlines()
            for marker in (('A20_QUIET_READY', 'A20_SNAPSHOT_OK', 'A20_CONCURRENT_OK') if compiled
                           else ('A20_QUIET_READY', 'A20_TRIMMED_OK')):
                if marker not in lines:
                    raise ValueError(f'{mode}: missing {marker}')
            reports = [i for i, line in enumerate(lines) if line == '===== A20OS BOOT REPORT =====']
            quiet = lines.index('A20_QUIET_READY')
            auto = sum(i < quiet for i in reports)
            if auto != int(mode == 'always') or len(reports) != int(compiled) + auto:
                raise ValueError(f'{mode}: auto={auto}, reports={len(reports)}')
            if 'ps2=no-records' in text or 'persistent log at /var/log/a20 (RAM' in text:
                raise ValueError(f'{mode}: stale architecture/storage labels')
            policy_line = ('policy: report=always window_ms=2000 settle_ms=500 max_records=8 context=off'
                           if case == 'configured' else
                           f'policy: report={mode} window_ms=10000 settle_ms=500 max_records=48 context=on')
            if lines.count(policy_line) != int(compiled) + auto:
                raise ValueError(f'{case}: effective policy missing or incorrect')
            selected = ['ARCH=riscv64', *defines, f'LOG_BOOT_REPORT={int(compiled)}',
                        'LOG_ENABLED=0' if case == 'logging-disabled' else 'LOG_ENABLED=1']
            elf = qemu.kernel_of(qemu.make_argv('_qemu_argv', selected))
            symbols = subprocess.check_output(['riscv64-unknown-elf-nm', str(elf)], text=True)
            names = {line.split()[-1] for line in symbols.splitlines() if line.split()}
            for name in ('boot_report_format', 'report_printf', 'report_sections', 'klog_snapshot_select'):
                if (name in names) != compiled:
                    raise ValueError(f'{case}: compiled symbol {name} disagrees with configuration')
            for name in ('klog_buf', 'klog_recs'):
                if (name in names) != (case != 'logging-disabled'):
                    raise ValueError(f'{case}: logging buffer {name} disagrees with configuration')
            result['cases'].append({'symbols_verified': True, 'case': case, 'mode': mode, 'status': 'passed', 'auto_reports': auto,
                                    'compiled': compiled, 'log': str(output / (case + '.log'))})
            print(f'PASS: {case}, automatic reports={auto}, effective policy, snapshots, '
                  '32 children, files, shutdown', flush=True)
        if args.x86:
            shell.commands = lambda *a: probes + original(*a)
            flags = ['ARCH=x86_64', 'RAMFS_USER=1', 'DRIVER_DEPLOYMENT=embedded',
                     'LOG_REPORT=always', 'LOG_REPORT_WINDOW_MS=3000',
                     'LOG_REPORT_MAX_RECORDS=8', 'LOG_REPORT_CONTEXT=0',
                     f'BUILD_DIR={output / "x86-kernel"}']
            with (output / 'x86-build.log').open('wb') as log:
                subprocess.run(['make', '-j4', *flags, 'kernel-only'], cwd=ROOT,
                               stdout=log, stderr=subprocess.STDOUT, check=True, timeout=args.timeout)
            with shell.qemu_command('x86_64', output / 'x86-kernel/kernel.elf', 512) as command:
                transcript, status = shell.run(command, 120, 'poweroff', False, 32, busybox=True)
            (output / 'x86-screen.log').write_bytes(transcript)
            text = transcript.decode(errors='replace')
            shell.validate_output(text, status, 'poweroff', False, 32, busybox=True)
            lines = text.replace('\r', '').splitlines()
            for marker in ('A20_QUIET_READY', 'A20_SNAPSHOT_OK', 'A20_CONCURRENT_OK'):
                if marker not in lines:
                    raise ValueError(f'x86-screen: missing {marker}')
            reports = [i for i, line in enumerate(lines) if line == '===== A20OS BOOT REPORT =====']
            if len(reports) != 2 or not reports[0] < lines.index('A20_QUIET_READY') < reports[1]:
                raise ValueError('x86-screen: expected one automatic and one manual report')
            policy_line = 'policy: report=always window_ms=3000 settle_ms=500 max_records=8 context=off'
            if lines.count(policy_line) != 2:
                raise ValueError('x86-screen: effective policy missing or incorrect')
            result['cases'].append({'case': 'x86-screen', 'status': 'passed', 'auto_reports': 1,
                                    'log': str(output / 'x86-screen.log')})
            print('PASS: x86 screen, compact policy, snapshots, BusyBox respawn, '
                  '32 children, files, shutdown', flush=True)
        result['status'] = 'passed'
    finally:
        shell.commands = original
        (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.kernel-build/smoke/boot-report')
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--x86', action='store_true', help='also build and boot x86_64 RAMFS screen diagnostics')
    args = parser.parse_args()
    try:
        check(args)
    except (ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f'FAIL: {error}; logs: {args.output}\n')
