#!/usr/bin/env python3
"""Check linked collectors/storage, rather than trusting source-level guards."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import argparse
from pathlib import Path
import re
import subprocess


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel',type=Path,required=True)
    parser.add_argument('--mode',choices=('enabled','off'),required=True)
    args=parser.parse_args()
    output=subprocess.check_output(['readelf','--symbols','--wide',str(args.kernel)],text=True)
    symbols={line.split()[-1] for line in output.splitlines() if re.match(r'\s*\d+:',line)}
    collectors={'a20_trace_begin','a20_trace_end','a20_trace_format','a20_diag_begin','a20_diag_end',
                'a20_diag_format','boot_report_format','g_a20_perf_percpu','g_a20_perf_generation',
                'sys_prof','klog_buf','klog_recs','g_lock_counters'}
    wrong=collectors-symbols if args.mode=='enabled' else collectors&symbols
    if wrong:parser.exit(1,f'FAIL {args.mode}: unexpected linked symbols: {sorted(wrong)}\n')
    if args.mode=='off':
        wrong={s for s in symbols if s.startswith(('a20_trace_','a20_diag_'))}
        if wrong:parser.exit(1,f'FAIL off: collector entry points remain: {sorted(wrong)}\n')
    print(f'PASS ELF {args.mode}: collector and buffer symbols checked ({args.kernel})')

if __name__=='__main__':main()
