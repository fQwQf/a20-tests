"""Execute the production checkpoint branch with a held-page-only sync adapter."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[3]
PRE=r'''
#include <assert.h>
#include <string.h>
#include <stdint.h>
#define JBD2_CHECKPOINT_HOME 2U
#define JBD2_CHECKPOINT_CLEAR 3U
typedef struct {int held,writes,fail,crashes,checkpoint;} cache_t;
typedef struct {cache_t *bc;} fs_t;
typedef struct {fs_t *fs;} jbd2_t;
typedef struct {uint32_t checkpoint;} ext4_journal_t;
static int bcache_sync_held(cache_t *bc){
#ifdef CONFIG_UFSD_RUST_JBD2_POLICY
 if(!bc->checkpoint)return 0;
 assert(!bc->held);
#else
 if(!bc->held)return 0;
#endif
 bc->writes++;
 if(bc->fail)return -5;
 bc->checkpoint=0;return 0;
}
__attribute__((unused)) static void bcache_release_holds(cache_t *bc){
#ifdef CONFIG_UFSD_RUST_JBD2_POLICY
 bc->checkpoint|=bc->held;
#endif
 bc->held=0;
}
static void jbd2_crash_point(ext4_journal_t *ej,const char *point){(void)ej;assert(!strcmp(point,"post-checkpoint"));}
static int checkpoint(ext4_journal_t *ej,jbd2_t *j){
 int ret=0;
'''
MAIN=r'''
return ret;
}
int main(void){
 cache_t bc={.held=1,.fail=1};fs_t fs={&bc};jbd2_t j={&fs};ext4_journal_t ej={2};
 assert(checkpoint(&ej,&j)==-5);
#ifdef CONFIG_UFSD_RUST_JBD2_POLICY
 assert(!bc.held&&bc.checkpoint);
#else
 assert(bc.held==1);
#endif
 assert(bc.writes==1&&ej.checkpoint==2);
 bc.fail=0;
 assert(checkpoint(&ej,&j)==0);
 assert(bc.held==0&&bc.writes==2&&ej.checkpoint==3);
 return 0;
}
'''
class CheckpointOrder(unittest.TestCase):
 def test_failed_checkpoint_retains_selection_and_retry_phase(self):
  s=(ROOT/'kernel/fs/diskfs/ext4/ext4_journal.c').read_text()
  a=s.index('    if (ej->checkpoint == JBD2_CHECKPOINT_HOME) {')
  b=s.index('    ret = jbd2_write_journal_superblock(',a)
  code=s[a:b]
  early_release=code.replace('        ret = bcache_sync_held(j->fs->bc);','        bcache_release_holds(j->fs->bc);\n        ret = bcache_sync_held(j->fs->bc);')
  capture_end=code.index('#endif')
  missing_capture=code[:code.index('#ifdef')] + code[capture_end + len('#endif'):]
  self.assertNotEqual(early_release,code)
  self.assertNotEqual(missing_capture,code)
  with tempfile.TemporaryDirectory(prefix='a20-jbd2-checkpoint-') as d:
   p=Path(d)
   for name,body,flags in [('kernel-fixed',code,[]),('kernel-released-before-sync',early_release,[]),
      ('user-fixed',code,['-DCONFIG_UFSD_RUST_JBD2_POLICY']),('user-missing-capture',missing_capture,['-DCONFIG_UFSD_RUST_JBD2_POLICY'])]:
    c=p/(name+'.c');c.write_text(PRE+body+MAIN);exe=p/name
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=undefined',*flags,str(c),'-o',str(exe)],check=True)
    r=subprocess.run([str(exe)],capture_output=True)
    if name.endswith('-fixed'):self.assertEqual(r.returncode,0,r.stderr)
    else:self.assertNotEqual(r.returncode,0)
if __name__=='__main__':unittest.main()
