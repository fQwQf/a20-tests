"""Exercise checkpoint retries and recycled file data against the production journal."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.tools.tests.test_usb_hid_readiness import function

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "kernel/fs/diskfs/ext4/ext4_journal.c"

HARNESS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#define PCACHE_PAGE_SIZE 4096
enum { JBD2_CHECKPOINT_IDLE, JBD2_CHECKPOINT_HOME, JBD2_CHECKPOINT_CLEAR };
enum { JBD2_TXN_COLLECTING, WRITING };
typedef struct { bool held, snapshot; int homes, clears, flushes; } cache_t;
typedef struct ext4_journal ext4_journal_t;
typedef struct { cache_t *bc; ext4_journal_t *journal; } ext4_sb_info_t;
typedef struct { ext4_sb_info_t *fs; uint32_t sequence; } jbd2_t;
struct ext4_journal {
    jbd2_t j;
    unsigned checkpoint, live_blocks, head, phase;
    bool has_movable_metadata, has_data_metadata, enabled;
    int lock;
};
static int failure, records, writes;
static void mutex_lock(int *lock) { assert(!*lock); *lock = 1; }
static void mutex_unlock(int *lock) { assert(*lock); *lock = 0; }
static unsigned jbd2_txn_phase(ext4_journal_t *ej) { return ej->phase; }
static bool bcache_page_is_held(cache_t *bc, uint64_t page) { return bc->held && page == 2; }
static int jbd2_record_block(ext4_journal_t *ej, uint64_t page) {
    assert(ej->lock && page == 2); records++; return failure == 4 ? -ENOSPC : 0;
}
static int bcache_write_bytes(cache_t *bc, uint64_t offset, const void *buf, size_t len) {
    (void)bc; (void)offset; (void)buf; (void)len; writes++; return 0;
}
static void bcache_release_holds(cache_t *bc) {
#ifdef CONFIG_UFSD_RUST_JBD2_POLICY
    bc->snapshot |= bc->held;
#endif
    bc->held = false;
}
static int bcache_sync_held(cache_t *bc) {
#ifdef CONFIG_UFSD_RUST_JBD2_POLICY
    assert(!bc->held && bc->snapshot);
#else
    assert(bc->held);
#endif
    bc->homes++;
    if (failure == 1) return -EIO;
    bc->snapshot = false;
    return 0;
}
static void jbd2_crash_point(ext4_journal_t *ej, const char *point) {
    assert(ej->checkpoint == JBD2_CHECKPOINT_CLEAR && !strcmp(point, "post-checkpoint"));
}
static int jbd2_write_journal_superblock(ext4_journal_t *ej, unsigned start,
                                          unsigned seq, unsigned head) {
    assert(!start && seq == ej->j.sequence && head == ej->head);
    ej->j.fs->bc->clears++; return failure == 2 ? -EIO : 0;
}
static int jbd2_direct_flush(jbd2_t *j) {
    j->fs->bc->flushes++; return failure == 3 ? -EIO : 0;
}
'''

MAIN = r'''
int main(void) {
    cache_t bc = {.held=true};
    ext4_sb_info_t fs = {.bc=&bc};
    ext4_journal_t ej = {.j={.fs=&fs}, .enabled=true, .has_movable_metadata=true,
                          .live_blocks=7, .head=9};
    fs.journal = &ej;
    char data[2] = {1,2};
    /* One unheld page and a partial write to the adjacent recycled page. */
    assert(!ext4_journal_write_data(&fs, 8191, data, 2));
    assert(records == 1 && writes == 1 && ej.has_data_metadata && !ej.lock);
    failure = 4;
    assert(ext4_journal_write_data(&fs, 8192, data, 2) == -ENOSPC && writes == 1);
    ej.phase = WRITING;
    assert(ext4_journal_write_data(&fs, 8192, data, 2) == -EIO && writes == 1);
    ej.phase = JBD2_TXN_COLLECTING;
    for (failure=1; failure<=3; failure++) {
        assert(jbd2_checkpoint_locked(&ej) == -EIO);
        assert(ej.live_blocks == 7 && ej.has_movable_metadata);
        assert(ext4_journal_write_data(&fs, 8192, data, 2) == -EIO && writes == 1);
    }
    failure = 0;
    assert(!jbd2_checkpoint_locked(&ej));
    assert(bc.homes == 2 && bc.clears == 3 && bc.flushes == 2);
    assert(!ej.live_blocks && !ej.has_movable_metadata && !bc.held && !bc.snapshot);
    assert(!ext4_journal_write_data(&fs, 8192, data, 2) && records == 2 && writes == 2);
}
'''


class CheckpointOrder(unittest.TestCase):
    def test_recycled_block_and_failed_checkpoint(self):
        source = SOURCE.read_text()
        body = "\n".join(function(source, name) for name in
                         ("jbd2_checkpoint_locked", "ext4_journal_write_data"))
        with tempfile.TemporaryDirectory() as directory:
            test = Path(directory) / "test.c"
            exe = test.with_suffix("")
            test.write_text(HARNESS + body + MAIN)
            for flags in ([], ["-DCONFIG_UFSD_RUST_JBD2_POLICY"]):
                subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                                "-fsanitize=undefined", *flags, str(test), "-o", str(exe)],
                               check=True)
                subprocess.run([str(exe)], check=True)
