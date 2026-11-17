"""Evidence must remain useful when a target or individual report fails."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import json
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'tools/cli'))
from a20_observe import Session, collect, parse_jsonl, compare_evidence, sha256, parse_locks, lock_delta

class Transport:
    def __init__(self, fail_at=None):
        self.pending = bytearray(); self.writes = []; self.fail_at = fail_at
        self.frame = 0
    def write(self, value, timeout=10):
        self.writes.append(value)
        if value == b'\n':
            self.pending.extend(b'# \x1b[6n'); return
        if value == b'\x1b[1;3R':
            return
        text = value.decode()
        parts = re.findall(r"'A20E_''([a-f0-9]+)_(BEGIN|END)'",text)
        assert len(parts) == 2, text
        self.frame += 1
        if self.frame == self.fail_at:
            raise OSError('UART disconnected')
        begin,end = ('A20E_'+parts[0][0]+'_BEGIN','A20E_'+parts[0][0]+'_END')
        self.pending.extend(value+b'\r\n'+begin.encode()+b'\r\npartial device output\r\n'+end.encode()+b':1\r\n# \x1b[6n')
    def read(self, timeout):
        # Deliberately split query and marker across short UART reads.
        chunk = self.pending[:7]; del self.pending[:7]; return bytes(chunk)

class Evidence(unittest.TestCase):
    def test_toml_feature_selection_and_validation(self):
        from a20_instance import parse_instance
        from a20_derive import derive_make_vars
        from a20_validate import validate_instance
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'test.toml'
            p.write_text('name="diag"\narch="riscv64"\n[net]\nstack="bsd"\n[log]\nmetrics=false\nporting_report=true\nporting_records=16\ntrace=true\ntrace_records=64\ntrace_mask=7\ntrace_boot=true\n')
            inst=parse_instance(p)
            self.assertEqual(validate_instance(inst,ROOT),[])
            variables=derive_make_vars(inst)
            for value in ('METRICS_ENABLED=0','DIAG_BOOT=1','DIAG_RECORDS=16','DIAG_TRACE=1','DIAG_TRACE_RECORDS=64','DIAG_TRACE_MASK=7','DIAG_TRACE_BOOT=1'):
                self.assertIn(value,variables)
            for old,new in (('trace_mask=7','trace_mask=64'),('porting_records=16','porting_records=0'),('trace=true','trace=false')):
                original=p.read_text();p.write_text(original.replace(old,new))
                self.assertTrue(validate_instance(parse_instance(p),ROOT))
                p.write_text(original)

    def test_frame_cannot_be_satisfied_by_echo(self):
        t = Transport(); s = Session(t,timeout=1); s.ready()
        data, code = s.execute('cat /missing')
        self.assertEqual(code,1)
        self.assertEqual(data,'partial device output')
        self.assertIn(b'\x1b[1;3R',t.writes)
    def test_partial_and_connection_loss_keep_evidence(self):
        for fail in (None,3):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)/'evidence'
                manifest = {}
                rc = collect(Session(Transport(fail),timeout=1),out,manifest)
                self.assertEqual(rc,1)
                m = json.loads((out/'manifest.json').read_text())
                self.assertEqual(m['status'],'partial' if fail is None else 'incomplete')
                self.assertTrue((out/'serial.log').stat().st_size)
                self.assertEqual(m['artifacts']['identity.txt']['status'],'unavailable')
                self.assertIn('commands',m)
                if fail:
                    self.assertIn('disconnected',m['error'])
    def test_timeout_and_raw_limit(self):
        class Silent:
            def write(self,*a): pass
            def read(self,*a): return b''
        with tempfile.TemporaryDirectory() as directory:
            m={};out=Path(directory)/'e'
            self.assertEqual(collect(Session(Silent(),timeout=.001),out,m),1)
            self.assertEqual(m['status'],'incomplete')
            self.assertIn('prompt',m['error'])
        s=Session(Transport(),timeout=1,limit=20);s.ready();s.execute('true')
        self.assertTrue(s.raw_truncated);self.assertEqual(len(s.raw),20)
    def test_physical_transport_entry_point_with_pty_board(self):
        import os
        import select
        import threading
        from types import SimpleNamespace
        from a20_instance import parse_instance
        from a20_observe import run
        master,slave=os.openpty()
        stop=threading.Event()
        def board():
            pending=bytearray()
            while not stop.is_set():
                if not select.select([master],[],[],.05)[0]:continue
                try: chunk=os.read(master,65536)
                except OSError:return
                pending.extend(chunk)
                while b'\n' in pending:
                    line,_,tail=pending.partition(b'\n');pending[:]=tail
                    if not line:
                        os.write(master,b'# \x1b[6n');continue
                    parts=re.findall(rb"'A20E_''([a-f0-9]+)_(BEGIN|END)'",line)
                    if len(parts)!=2:continue
                    token=b'A20E_'+parts[0][0]
                    os.write(master,line+b'\r\n'+token+b'_BEGIN\r\nmodule unavailable\r\n'+token+b'_END:1\r\n# \x1b[6n')
        thread=threading.Thread(target=board,daemon=True);thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                p=Path(directory)/'board.toml'
                p.write_text('name="observe-'+Path(directory).name+'"\narch="riscv64"\n[target]\nserial="'+os.ttyname(slave)+'"\n')
                args=SimpleNamespace(kernel=None,serial=True,timeout=2,prompt=r'(?:^|[\r\n])# ',
                                     output=Path(directory)/'evidence',workload=None)
                with patch('a20_observe.PipeTransport',side_effect=AssertionError('physical path launched QEMU')):
                    self.assertEqual(run(args,parse_instance(p)),1)
                m=json.loads((args.output/'manifest.json').read_text())
                self.assertEqual(m['transport'],'serial');self.assertEqual(m['status'],'partial')
                self.assertEqual(m['artifacts']['identity.txt']['command_exit_code'],1)
                self.assertNotIn('qemu_command',m)
        finally:
            stop.set();thread.join(2);os.close(slave);os.close(master)

    def test_cross_boot_comparison_and_changed_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            paths=[]
            for side,frequency in (('left',1000),('right',2000)):
                out=Path(directory)/side;out.mkdir();paths.append(out)
                common=dict(snapshot_schema=2,window_generation=1,window_boot_token=frequency,
                            window_valid=1,window_start_ticks=100,ticks_per_second=frequency,
                            excluded_syscalls=0,metric_count=1,snapshot_complete=1)
                before=dict(common,collection_enabled_before_snapshot=1,snapshot_frozen=0,
                            window_stop_ticks=0,window_elapsed_ticks=0,syscall_rows=0,vma_lookups=0)
                after=dict(common,collection_enabled_before_snapshot=0,snapshot_frozen=1,
                           window_stop_ticks=frequency+100,window_elapsed_ticks=frequency,syscall_rows=1,
                           vma_lookups=2,syscall_39_count=1,syscall_39_ticks=frequency//100)
                for name,rows in (('perf-before.txt',before),('perf-after.txt',after)):
                    (out/name).write_text(''.join(f'{k}: {v}\n' for k,v in rows.items()))
                (out/'workload.txt').write_text('PASS\n')
                m=dict(schema=1,status='complete',workload='test-workload',workload_exit_code=0,
                       arch='riscv64',transport='qemu',qemu_command=['qemu','-machine','virt','-m','512M'],
                       capabilities={'schema':1,'kind':'capabilities','metrics':1,'trace':1},
                       instance_config={'kernel':{'board':'qemu'},'log':{}},
                       artifacts={name:{'command_exit_code':0,'sha256':sha256(out/name)}
                                  for name in ('perf-before.txt','perf-after.txt','workload.txt')})
                (out/'manifest.json').write_text(json.dumps(m))
            result=compare_evidence(*paths)
            self.assertEqual(result['counters']['syscall_39_ticks']['change_percent'],0)
            right=json.loads((paths[1]/'manifest.json').read_text())
            right['instance_config']['log']['trace']=True
            (paths[1]/'manifest.json').write_text(json.dumps(right))
            with self.assertRaisesRegex(ValueError,'instrumentation changed'):
                compare_evidence(*paths)
            self.assertTrue(compare_evidence(*paths,allow_config_change=True)['instrumentation_changed'])
            (paths[1]/'perf-after.txt').write_text('changed\n')
            with self.assertRaisesRegex(ValueError,'changed artifact'):
                compare_evidence(*paths,allow_config_change=True)

    def test_lock_completion_and_delta(self):
        before=parse_locks('task: 1 20 max=20\nlock_counters: registered=1 capacity=192 dropped=0\n')
        after=parse_locks('task: 3 100 max=80\nlock_counters: registered=1 capacity=192 dropped=0\n')
        result=lock_delta(before,after)
        self.assertEqual(result['top_locks'][0]['spins'],80)
        self.assertEqual(result['top_locks'][0]['cumulative_max_spins'],80)
        with self.assertRaises(ValueError):parse_locks('task: 1 20 max=20\n')
        with self.assertRaises(ValueError):lock_delta(after,before)

    def test_jsonl_completeness_and_count(self):
        rows=[dict(schema=1,kind='trace',boot='b',generation=1,active=0,mask=63,cpus=1,
                   ticks_per_second=1000,unsupported_cpu=0,clock='arch'),
              dict(kind='cpu',cpu=0,retained=1,overwritten=3,rejected=0,clock_regressions=0),
              dict(kind='event',cpu=0,seq=4,ticks=9,event=2049,id=2,a=8,b=0),
              dict(kind='end',events=1,complete=True)]
        encode=lambda rs:'\n'.join(json.dumps(r) for r in rs)
        self.assertEqual(parse_jsonl(encode(rows),'trace')['loss']['overwritten'],3)
        for invalid in (rows[:-1], rows[:2]+rows[3:]):
            with self.assertRaises(ValueError):parse_jsonl(encode(invalid),'trace')
        rows[1]['retained']=2
        with self.assertRaises(ValueError):parse_jsonl(encode(rows),'trace')
