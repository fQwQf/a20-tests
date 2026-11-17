#!/usr/bin/env python3
"""Verify production measurement/trace boundaries and normal shell shutdown."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import argparse
import importlib.util
import json
import sys
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT/'tools'), str(ROOT/'tools/cli'), str(ROOT/'tests/tools/qemu')]
import check_serial_shell as shell
from a20_observe import parse_jsonl
from a20_resource import Policy, Requirement, gate

CAPABILITY_PROBES = (
    "echo A20_'CAPABILITIES'; cat /proc/a20/observability; echo A20_'CAPABILITIES_END'",
)
OFF_PROBES = (
    "test ! -e /proc/a20/trace && test ! -e /proc/a20/porting_report && test ! -e /proc/a20/boot_report && grep -q '^metrics_compiled: 0' /proc/a20/perf && grep -q '^lock_metrics_compiled: 0' /proc/a20/lock_contention && echo A20_'MODULES_TRIMMED'",
    "echo start > /proc/a20/perf; test $? -ne 0 && echo A20_'CONTROL_DISABLED'",
)
PERF_PROBES = (
    "cat /proc/a20/perf > /tmp/perf-off-a; cat /proc/a20/perf > /tmp/perf-off-b; cmp /tmp/perf-off-a /tmp/perf-off-b && grep -q '^collection_enabled_before_snapshot: 0' /tmp/perf-off-a && echo A20_'PERF_READ_ONLY'",
    "echo start > /proc/a20/perf && cat /proc/a20/perf > /tmp/perf-before && echo A20_'PERF_STARTED'",
    "i=0; while test $i -lt 32; do /bin/echo child > /tmp/perf-child; i=$((i+1)); done; /bin/sleep 1; echo stop > /proc/a20/perf; cat /proc/a20/perf > /tmp/perf-after",
    "cat /proc/a20/perf > /tmp/perf-frozen; cmp /tmp/perf-after /tmp/perf-frozen && grep -q '^snapshot_frozen: 1' /tmp/perf-after && echo A20_'PERF_FROZEN'",
    "echo A20_'PERF_BEFORE'; cat /tmp/perf-before; echo A20_'PERF_BEFORE_END'",
    "echo A20_'PERF_AFTER'; cat /tmp/perf-after; echo A20_'PERF_AFTER_END'",
    "echo reset > /proc/a20/perf && grep -q '^window_valid: 0' /proc/a20/perf && echo A20_'PERF_RESET'",
)
DIAG_BEFORE = (
    "cat /proc/a20/porting_report > /tmp/porting; echo A20_'PORTING'; cat /tmp/porting; echo A20_'PORTING_END'",
    "echo stop > /proc/a20/trace; cat /proc/a20/trace > /tmp/boot-trace; echo A20_'BOOT_TRACE'; cat /tmp/boot-trace; echo A20_'BOOT_TRACE_END'",
    "echo start 40 > /proc/a20/trace",
)
DIAG_AFTER = (
    "echo mark 41 > /proc/a20/trace; echo freeze > /proc/a20/trace; cat /proc/a20/trace > /tmp/trace; cat /proc/a20/trace > /tmp/trace-repeat; cmp /tmp/trace /tmp/trace-repeat && echo A20_'TRACE_FROZEN'",
    "echo A20_'TRACE'; cat /tmp/trace; echo A20_'TRACE_END'",
    "cat /proc/a20/boot_report > /tmp/boot-report; grep -q 'porting: retained=' /tmp/boot-report && echo A20_'REPORT_PROVIDER'",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arch', choices=('riscv64','x86_64'), default='riscv64')
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--diagnostics', action='store_true', help='require porting, boot-trace mask=3, and Boot Report providers')
    parser.add_argument('--cut',action='store_true',help='verify all optional collectors are absent')
    args = parser.parse_args()
    if args.cut and args.diagnostics: parser.error('--cut and --diagnostics cannot be combined')
    out = args.output.resolve(); out.mkdir(parents=True,exist_ok=True)
    spec = importlib.util.spec_from_file_location('a20_perf_analysis',ROOT/'tools/bench/a20-perf-diff.py')
    analysis = importlib.util.module_from_spec(spec); spec.loader.exec_module(analysis)
    policy=Policy.from_env()
    gate(Requirement(512+policy.reserve_mem_mb,1,policy.min_disk_mb),policy,ROOT,wait=False,label='observability guest gate')
    original = shell.commands
    probes = CAPABILITY_PROBES + (OFF_PROBES if args.cut else (DIAG_BEFORE if args.diagnostics else ()) + PERF_PROBES + (DIAG_AFTER if args.diagnostics else ()))
    shell.commands = lambda *a: probes + original(*a)
    result = {'status':'incomplete','arch':args.arch}
    try:
        with shell.qemu_command(args.arch,args.kernel.resolve(),512) as command:
            transcript,status = shell.run(command,180,'poweroff',False,32,busybox=True)
        (out/'serial.log').write_bytes(transcript)
        text = transcript.decode(errors='replace')
        shell.validate_output(text,status,'poweroff',False,32,busybox=True)
        lines = text.replace('\r','').splitlines()
        markers = (['A20_MODULES_TRIMMED','A20_CONTROL_DISABLED'] if args.cut else ['A20_PERF_READ_ONLY','A20_PERF_STARTED','A20_PERF_FROZEN','A20_PERF_RESET'])
        if args.diagnostics: markers += ['A20_TRACE_FROZEN','A20_REPORT_PROVIDER']
        for marker in markers:
            assert marker in lines,marker
        def body(part):
            return lines[lines.index('A20_'+part)+1:lines.index('A20_'+part+'_END')]
        capabilities = json.loads('\n'.join(line for line in body('CAPABILITIES') if line.startswith('{')))
        assert capabilities['kind'] == 'capabilities' and capabilities['complete'] is True
        result['capabilities'] = capabilities
        if args.cut:
            assert all(capabilities[k] == 0 for k in ('log','persistent','boot_report','porting','metrics','trace'))
            result['status'] = 'passed'
            print('PASS: actual compiled capabilities, absent endpoints, disabled controls, BusyBox, child processes and shutdown')
            return
        assert capabilities['metrics'] == 1
        if args.diagnostics:
            assert all(capabilities[k] == 1 for k in ('log','boot_report','porting','trace'))
        snapshots = {}
        for part in ('BEFORE','AFTER'):
            data = '\n'.join(line for line in body('PERF_'+part) if analysis.FIELD.fullmatch(line))+'\n'
            (out/('perf-'+part.lower()+'.txt')).write_text(data)
            snapshots[part] = analysis.parse_snapshot(data)
        result['performance'] = analysis.diff(snapshots['BEFORE'],snapshots['AFTER'])
        assert snapshots['AFTER']['snapshot_frozen'] == 1
        assert snapshots['AFTER']['window_boot_token'] != 0
        assert snapshots['AFTER']['window_elapsed_ticks'] >= snapshots['AFTER']['ticks_per_second']
        assert any(r['count'] > 0 for r in result['performance']['syscalls'])
        if args.diagnostics:
            for part,kind in (('PORTING','porting'),('BOOT_TRACE','trace'),('TRACE','trace')):
                data = '\n'.join(line for line in body(part) if line.startswith('{'))+'\n'
                (out/(part.lower()+'.jsonl')).write_text(data)
                result[part.lower()] = parse_jsonl(data,kind)
            assert result['porting']['states']['pass'] > 0
            assert {r['name'] for r in result['porting']['phases']} == {'reset','handoff','early','memory','devices','ready'}
            assert any(r['name']=='reset' and r['state']=='untested' for r in result['porting']['phases'])
            boot_events = [json.loads(line) for line in (out/'boot_trace.jsonl').read_text().splitlines() if '"kind":"event"' in line]
            assert any(r['event'] >> 8 == 1 for r in boot_events),'no boot checkpoint events'
            assert any(r['event'] >> 8 == 2 for r in boot_events),'no driver events'
            trace_events = [json.loads(line) for line in (out/'trace.jsonl').read_text().splitlines() if '"kind":"event"' in line]
            assert all(r['event'] >> 8 in (8,32) for r in trace_events),'filter admitted another category'
            assert any(r['event'] >> 8 == 32 and r['id'] == 41 for r in trace_events),'marker missing'
            assert result['trace']['latency']['8']['samples'] > 0
            assert result['trace']['active'] == 0
        result['status'] = 'passed'
    except BaseException as exc:
        result['error'] = str(exc) or type(exc).__name__
        raise
    finally:
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
        shell.commands = original
    print('PASS: explicit frozen measurements, host analysis, porting/trace filters (when selected), BusyBox, 32 child processes and normal shutdown')

if __name__ == '__main__':
    main()
