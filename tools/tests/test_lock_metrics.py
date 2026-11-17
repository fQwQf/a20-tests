"""Production lock report must render without holding the registry IRQ lock."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest
from .test_perf_windows import ports
ROOT=Path(__file__).resolve().parents[3]

class LockMetrics(unittest.TestCase):
    def test_real_formatter_and_faults(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory);ports(p)
            files={
                'core/types.h':'#include <stdint.h>\n#include <stddef.h>\n',
                'core/stdio.h':'#include <stdio.h>\n#include <stdarg.h>\nint test_snprintf(char *, size_t, const char *, ...);\n#define snprintf test_snprintf\n',
                'core/kallsyms.h':'#include <stdint.h>\nconst char *kallsyms_lookup(uintptr_t, uint64_t *);\n',
                'core/lock.h':'''#pragma once
#include <pthread.h>
#include <assert.h>
#include <stdint.h>
#define LOCK_CALLSITE_SAMPLES 32
typedef struct lock_callsite_sample {uintptr_t ra;uint64_t contended,spins,max_spins;} lock_callsite_sample_t;
typedef struct spinlock {pthread_mutex_t mutex;uint64_t contended_acquires,contended_spins,contended_max_spins;lock_callsite_sample_t *samples;} spinlock_t;
#define SPINLOCK_INIT {.mutex=PTHREAD_MUTEX_INITIALIZER}
extern int held;
static inline uint64_t spin_lock_irqsave(spinlock_t *p){assert(!pthread_mutex_lock(&p->mutex));held++;return 0;}
static inline void spin_unlock_irqrestore(spinlock_t *p,uint64_t f){(void)f;held--;assert(!pthread_mutex_unlock(&p->mutex));}
''',
                'mm/slab.h':'#include <stdlib.h>\nextern int fail_alloc;\n#define kmalloc(n) (fail_alloc ? NULL : malloc(n))\n#define kcalloc(n,s) (fail_alloc ? NULL : calloc(n,s))\n#define kfree(p) free(p)\n',
            }
            for name,value in files.items():
                dest=p/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(value)
            source=p/'test.c'
            source.write_text(r'''
#include <assert.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include "core/lock.h"
#include "core/lock_counters.h"
int held,fail_alloc;
int test_snprintf(char *p,size_t size,const char *format,...){assert(!held);va_list ap;va_start(ap,format);int n=vsnprintf(p,size,format,ap);va_end(ap);return n;}
const char *kallsyms_lookup(uintptr_t a,uint64_t *o){assert(!held);(void)a;*o=9;return "sample";}
int main(void){
 static spinlock_t locks[193];static char names[193][16];char out[65536];
 for(unsigned i=0;i<193;i++){
  assert(!pthread_mutex_init(&locks[i].mutex,NULL));sprintf(names[i],"lock%u",i);
  locks[i].contended_acquires=locks[i].contended_spins=locks[i].contended_max_spins=UINT64_MAX;
  lock_counters_register(&locks[i],names[i]);
 }
 assert(lock_counters_count()==192&&lock_counters_dropped()==1);
 lock_counters_enable_callsite(&locks[0]);assert(locks[0].samples);
 locks[0].samples[0]=(lock_callsite_sample_t){1,2,3,4};
 int n=lock_counters_format(out,sizeof(out));assert(n>0);
 assert(strstr(out,"lock191: 18446744073709551615 18446744073709551615 max=18446744073709551615"));
 assert(strstr(out,"[lock0] sample+0x9: 2 3 max=4"));
 assert(strstr(out,"lock_counters: registered=192 capacity=192 dropped=1\n"));
 for(unsigned size=1;size<1024;size++)assert(lock_counters_format(out,size)==(int)size-1);
 fail_alloc=1;assert(lock_counters_format(out,sizeof(out))==-ENOMEM);fail_alloc=0;
 lock_counters_reset();assert(locks[0].contended_spins==0&&locks[0].samples[0].contended==0);
 free(locks[0].samples);puts("PASS: lock report snapshot, unlocked formatting/symbolization, uint64 counters, bounds and allocation failure");
}
''')
            binary=p/'test'
            subprocess.run(['cc','-std=gnu11','-O2','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
                            '-pthread','-I'+str(p),'-I'+str(ROOT/'kernel/include'),str(source),
                            str(ROOT/'kernel/core/lock_counters.c'),'-o',str(binary)],check=True)
            subprocess.run([str(binary)],check=True,timeout=30)
