#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include "core/trace.h"
#include "core/diagnostics.h"
_Thread_local unsigned test_cpu, test_preempt;
static _Atomic uint64_t clock_ticks;
static _Atomic int running = 1;
int fail_alloc;
uint64_t timer_get_ticks(void) { return atomic_fetch_add(&clock_ticks, 1); }
const char *klog_boot_id(void) { return "boot-test"; }
static struct board board = {"test-board"};
struct board *current_board = &board;
static void *worker(void *arg) {
    test_cpu = (unsigned)(uintptr_t)arg;
    while (atomic_load(&running)) {
        a20_trace_token_t span = a20_trace_begin(A20_TRACE_IO, test_cpu, 1);
        a20_trace_end(span, -EIO);
        a20_trace_event((A20_TRACE_SCHED << 8) | 3, 0, 1, 2);
        assert(!test_preempt);
    }
    return NULL;
}
int main(void) {
    char *out = malloc(1024 * 1024), *frozen = malloc(1024 * 1024);
    a20_trace_init();
    assert(a20_trace_control("start garbage", 13) == -EINVAL);
    assert(a20_trace_control("start 64", 8) == -EINVAL);
    assert(a20_trace_control("start\0", 6) == -EINVAL);
    assert(a20_trace_control("start 32\n", 9) == 0);
    assert(a20_trace_control("start", 5) == -EBUSY);
    assert(a20_trace_control("mark 9", 6) == 0);
    a20_trace_event((A20_TRACE_IO << 8) | 3, 0, 0, 0); // filtered
    assert(a20_trace_control("stop", 4) == 0);
    int n = a20_trace_format(out, 1024 * 1024);
    assert(n > 0 && strstr(out, "\"events\":1,"));
    assert(a20_trace_control("mark 9", 6) == -EAGAIN);
    assert(a20_trace_format(frozen, 1024 * 1024) == n && !strcmp(out, frozen));
    assert(a20_trace_control("start 63", 8) == 0);
    a20_trace_token_t stale = a20_trace_begin(A20_TRACE_IO, 0, 1);
    assert(a20_trace_control("stop", 4) == 0);
    assert(a20_trace_control("start", 5) == 0);
    a20_trace_end(stale, 0);
    for (int i = 0; i < 100; i++) {
        a20_trace_token_t span = a20_trace_begin(A20_TRACE_IO, 256, 1);
        a20_trace_end(span, 256);
    }
    assert(a20_trace_control("freeze", 6) == 0);
    n = a20_trace_format(out, 1024 * 1024);
    assert(n > 0 && strstr(out, "\"overwritten\":184") && strstr(out, "\"rejected\":1"));
    puts("TRACE"); puts(out); puts("TRACE_END");
    for (int cap = 1; cap < 100; cap++) assert(a20_trace_format(frozen, cap) == cap - 1);
    fail_alloc = 1;
    assert(a20_trace_format(out, 1024 * 1024) == -ENOMEM);
    fail_alloc = 0;
    assert(a20_trace_control("start", 5) == 0);
    a20_trace_token_t reversed = a20_trace_begin(A20_TRACE_IO, 0, 0);
    atomic_store(&clock_ticks, reversed.ticks - 10);
    a20_trace_end(reversed, 0);
    assert(a20_trace_control("stop", 4) == 0);
    assert(a20_trace_format(out, 1024 * 1024) > 0 && strstr(out, "\"clock_regressions\":1"));
    pthread_t workers[4];
    for (unsigned c = 0; c < 4; c++) assert(!pthread_create(&workers[c], NULL, worker, (void *)(uintptr_t)c));
    for (int iteration = 0; iteration < 50; iteration++) {
        assert(a20_trace_control("start", 5) == 0);
        for (int i = 0; i < 1000; i++) timer_get_ticks();
        assert(a20_trace_control("stop", 4) == 0);
        n = a20_trace_format(out, 1024 * 1024);
        assert(n > 0);
        for (int i = 0; i < 1000; i++) timer_get_ticks();
        assert(a20_trace_format(frozen, 1024 * 1024) == n);
        assert(!strcmp(out, frozen));
    }
    atomic_store(&running, 0);
    for (unsigned c = 0; c < 4; c++) assert(!pthread_join(workers[c], NULL));
    assert(a20_trace_control("reset", 5) == 0);
    assert(a20_trace_format(out, 1024 * 1024) > 0 && strstr(out, "\"events\":0,"));
    a20_diag_init(1);
    a20_diag_phase(2);
    uint64_t checks[16];
    for (unsigned i = 0; i < 16; i++) assert((checks[i] = a20_diag_begin("driver-probe", "uart\"\n", "driver")));
    assert(!a20_diag_begin("test", "full", "pending must not be overwritten"));
    a20_diag_end(checks[0], A20_DIAG_FAIL, -EIO);
    a20_diag_end(checks[0], A20_DIAG_PASS, 0); // duplicate is not success
    assert(a20_diag_begin("test", "reuse completed", "overwrite accounted"));
    atomic_store(&clock_ticks, 0);
    a20_diag_end(checks[1], A20_DIAG_UNTESTED, 0);
    a20_diag_end(checks[2], A20_DIAG_DEGRADED, -EIO);
    a20_diag_end(checks[3], A20_DIAG_UNSUPPORTED, -EOPNOTSUPP);
    a20_diag_phase(5);
    n = a20_diag_format(out, 1024 * 1024);
    assert(n > 0 && strstr(out, "\"dropped\":1") && strstr(out, "\"overwritten\":1") && strstr(out, "\"late_finishes\":1"));
    puts("PORTING"); puts(out); puts("PORTING_END");
    for (int cap = 1; cap < 100; cap++) assert(a20_diag_format(frozen, cap) == cap - 1);
    fail_alloc = 1;
    assert(a20_diag_format(out, 1024 * 1024) == -ENOMEM);
    free(frozen); free(out);
    puts("PASS diagnostics: bounded, filtered, frozen, strict controls, loss accounting, old epochs, concurrent restart, allocation failure and truncation");
}
