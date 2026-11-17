"""An exited, unreaped pipeline child still owns its process group."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class TtyGroupMembership(unittest.TestCase):
    def test_zombie_group_survives_until_reap(self):
        source = (ROOT / "kernel/proc/proc.c").read_text()
        start = source.index("int proc_tty_group_session(")
        end = source.index("int proc_tty_group_orphaned(", start)
        function = source[start:end]
        fixture = r'''
#include <assert.h>
#include <stdint.h>
#include <sys/wait.h>
#include <unistd.h>
enum { PROC_UNUSED, PROC_READY, PROC_ZOMBIE };
typedef struct { int pgid, sid, state; void *mm, *pgdir; } task_t;
static task_t member;
static int tasklist_lock;
static uint64_t spin_lock_irqsave(int *lock) { (void)lock; return 0; }
static void spin_unlock_irqrestore(int *lock, uint64_t f) { (void)lock; (void)f; }
static task_t *proc_first_task_locked(void) { return &member; }
static task_t *proc_next_task_locked(task_t *t) { (void)t; return 0; }
static int proc_task_state_get(task_t *t) { return t->state; }
/* Kept for the pre-fix implementation, so the regression fails at runtime. */
static __attribute__((unused)) int tty_task_live(task_t *t) {
    return t->state != PROC_UNUSED && t->state != PROC_ZOMBIE && (t->mm || t->pgdir);
}
FUNCTION
int main(void) {
    int sid = -1;
    member = (task_t){ .pgid=42, .sid=7, .state=PROC_ZOMBIE };
    assert(proc_tty_group_session(42, &sid) == 1 && sid == 7);
    member.state = PROC_READY; member.mm = &member;
    assert(proc_tty_group_session(42, &sid) == 1 && sid == 7);
    assert(proc_tty_group_session(99, &sid) == 0);
    member.state = PROC_UNUSED;
    assert(proc_tty_group_session(42, &sid) == 0);
    member.pgid = 0; member.state = PROC_READY;
    assert(proc_tty_group_session(0, &sid) == 0);
#ifdef __linux__
    /* Independent Linux reference: waitid observes the exit without reaping;
     * a sibling may still join that group, but not after its final reap. */
    pid_t outer = fork(); assert(outer >= 0);
    if (!outer) {
        assert(setsid() >= 0);
        pid_t first = fork(); assert(first >= 0);
        if (!first) { assert(setpgid(0, 0) == 0); _exit(0); }
        siginfo_t info;
        assert(waitid(P_PID, first, &info, WEXITED | WNOWAIT) == 0);
        pid_t second = fork(); assert(second >= 0);
        if (!second) { assert(setpgid(0, first) == 0); _exit(0); }
        int status;
        assert(waitpid(second, &status, 0) == second && status == 0);
        assert(waitpid(first, &status, 0) == first && status == 0);
        assert(setpgid(0, first) == -1);
        _exit(0);
    }
    int status;
    assert(waitpid(outer, &status, 0) == outer && status == 0);
#endif
}
'''.replace("FUNCTION", function)
        with tempfile.TemporaryDirectory(prefix="a20-tty-group-") as temp:
            c = Path(temp) / "test.c"
            binary = Path(temp) / "test"
            c.write_text(fixture)
            subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                            str(c), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
