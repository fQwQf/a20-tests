"""Linux pathname and descriptor stat return the same filesystem mode."""

from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class StatMetadata(unittest.TestCase):
    def test_path_and_descriptor_report_stored_mode_without_opening_file(self):
        source = (ROOT / "kernel/abi/linux/sys_path.c").read_text()
        header = (ROOT / "kernel/include/fs/vfs.h").read_text()
        kstat = header[header.index("typedef struct kstat {"):header.index("} kstat_t;") + len("} kstat_t;")]
        mode_helper = source[source.index("static uint32_t user_visible_mode("):source.index("int64_t sys_mkdirat(")]
        fstatat = source[source.index("int64_t sys_fstatat("):source.index("__attribute__((noinline)) int64_t sys_readlinkat(")]
        statx = source[source.index("int64_t sys_statx("):source.index("int64_t sys_getdents64(")]
        prelude = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include "core/stat.h"
#define MAX_PATH_LEN 512
#define AT_FDCWD -100
#define AT_SYMLINK_NOFOLLOW 0x100
#define AT_NO_AUTOMOUNT 0x800
#define AT_EMPTY_PATH 0x1000
'''
        stubs = r'''
static uint32_t mode;

static long user_path_strncpy(char *dst, const char *src, size_t cap) {
    size_t n = strlen(src);
    assert(n < cap);
    memcpy(dst, src, n + 1);
    return (long)n;
}

static int syscall_path_at(int dirfd, const char *path, char *dst, size_t cap) {
    assert(dirfd == AT_FDCWD);
    user_path_strncpy(dst, path, cap);
    return 0;
}

static int fdtable_get_current(int fd) { return fd == 4 ? 7 : -EBADF; }

static int vfs_fstat(int fd, kstat_t *out) {
    assert(fd == 7);
    *out = (kstat_t){.st_mode = mode, .st_size = 16};
    return 0;
}

static int vfs_fstatat(int dirfd, const char *path, kstat_t *out, int flags) {
    assert(dirfd == AT_FDCWD && strcmp(path, "/script") == 0 && flags == 0);
    return vfs_fstat(7, out);
}

static int vfs_fstatx(int dirfd, const char *path, kstat_t *out, int flags, unsigned mask) {
    assert(mask == STATX_BASIC_STATS);
    return vfs_fstatat(dirfd, path, out, flags);
}

static long copy_to_user(void *dst, const void *src, size_t n) {
    memcpy(dst, src, n);
    return (long)n;
}

static void arch_copy_kstat_to_user(void *dst, const kstat_t *src) {
    memcpy(dst, src, sizeof(*src));
}
'''
        check = r'''
static void check_modes(uint32_t permissions) {
    mode = 0100000 | permissions;
    kstat_t path, fd;
    assert(sys_fstatat(AT_FDCWD, "/script", &path, 0) == 0);
    assert(sys_fstatat(4, "", &fd, AT_EMPTY_PATH) == 0);
    assert(path.st_mode == mode && fd.st_mode == mode);
    uint16_t path_x[128], fd_x[128];
    assert(sys_statx(AT_FDCWD, "/script", 0, STATX_BASIC_STATS, path_x) == 0);
    assert(sys_statx(4, "", AT_EMPTY_PATH, STATX_BASIC_STATS, fd_x) == 0);
    assert(path_x[14] == mode && fd_x[14] == mode);
}

int main(void) {
    check_modes(0640);
    check_modes(0710);
    return 0;
}
'''
        # The harness provides metadata lookups and user copies. An implicit
        # file open/read in either syscall has no implementation here.
        with tempfile.TemporaryDirectory() as tmp:
            src, exe = Path(tmp) / "stat.c", Path(tmp) / "stat"
            src.write_text("\n".join((prelude, kstat, stubs, mode_helper, fstatat, statx, check)))
            subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-O2", "-fno-strict-aliasing",
                            "-fsanitize=undefined", "-I", str(ROOT / "kernel/include"),
                            str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
