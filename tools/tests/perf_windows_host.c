#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include "core/perf.h"
#include "core/timer.h"
#include "sys/syscall.h"
_Thread_local unsigned test_cpu, test_preempt;
syscall_prof_t sys_prof[SYSCALL_PROFILE_MAX];
static _Atomic uint64_t ticks;
static atomic_int finish;
static _Thread_local void (*sample_clock_hook)(void);
uint64_t timer_get_ticks(void) {
    void (*hook)(void) = sample_clock_hook;
    sample_clock_hook = NULL;
    if (hook) hook();
    return atomic_load(&ticks);
}
static void restart_during_timestamp(void) {
    assert(!a20_perf_control("stop", 4));
    assert(!a20_perf_control("start", 5));
}
void proc_sleep_until(uint64_t deadline) { assert(!test_preempt); (void)deadline; sched_yield(); }
void random_fill(void *buffer, size_t size) { memset(buffer, 0x41, size); }
void syscall_profile_reset(void) { memset(sys_prof, 0, sizeof(sys_prof)); }
/* PROFILE */
static uint64_t counter(void) {
    uint64_t sum = 0;
    for (unsigned i = 0; i < A20_PERF_MAX_CPUS; i++)
        sum += __atomic_load_n(&g_a20_perf_percpu[i].values[A20_PERF_VMA_LOOKUPS], __ATOMIC_RELAXED);
    return sum;
}
static void *worker(void *arg) {
    test_cpu = (unsigned)(uintptr_t)arg;
    while (!atomic_load(&finish)) a20_perf_count(A20_PERF_VMA_LOOKUPS);
    assert(!test_preempt);
    return NULL;
}
int main(void) {
    char buf[131072];
    a20_perf_init();
    assert(!g_a20_perf_enabled);
    a20_perf_format(buf, sizeof(buf));
    assert(!g_a20_perf_enabled && strstr(buf, "window_valid: 0\n"));
    assert(strstr(buf, "snapshot_complete: 1\n"));
    for (size_t n = 0; n < 512; n++) {
        a20_perf_format(buf, n);
        assert(!g_a20_perf_enabled);
    }
    assert(a20_perf_control("1suffix", 7) == -EINVAL);
    assert(a20_perf_control("start\0x", 7) == -EINVAL);
    assert(a20_perf_control("start ", 6) == -EINVAL);
    assert(a20_perf_control("start\n", 6) == 0);
    assert(a20_perf_control("start", 5) == -EBUSY);
    assert(a20_perf_control("reset", 5) == -EBUSY);
    a20_perf_format(buf, sizeof(buf));
    puts("PERF_BEFORE"); fputs(buf, stdout); puts("PERF_BEFORE_END");
    a20_perf_token_t old = syscall_profile_now();
    assert(old.generation && !old.ticks); /* tick zero is a valid start */
    atomic_store(&ticks, 25);
    syscall_profile_record(39, old);
    assert(sys_prof[39].count == 1 && sys_prof[39].cycles == 25);
    assert(!a20_perf_control("stop", 4));
    uint64_t generation = g_a20_perf_generation;
    a20_perf_format(buf, sizeof(buf));
    assert(strstr(buf, "snapshot_frozen: 1\n") && strstr(buf, "window_elapsed_ticks: 25\n"));
    assert(!g_a20_perf_enabled && g_a20_perf_generation == generation);
    puts("PERF_AFTER"); fputs(buf, stdout); puts("PERF_AFTER_END");
    syscall_profile_record(39, old);
    assert(sys_prof[39].count == 1);
    assert(!a20_perf_control("start", 5));
    assert(g_a20_perf_generation != generation && !sys_prof[39].count);
    syscall_profile_record(39, old);
    assert(!sys_prof[39].count && g_a20_perf_excluded_syscalls == 1);
    a20_perf_token_t sample = a20_perf_begin();
    atomic_store(&ticks, 40);
    a20_perf_finish(A20_PERF_MM_DESTROY_CALLS, A20_PERF_MM_DESTROY_TICKS, sample);
    assert(g_a20_perf_percpu[0].values[A20_PERF_MM_DESTROY_CALLS] == 1);
    assert(g_a20_perf_percpu[0].values[A20_PERF_MM_DESTROY_TICKS] == 15);
    atomic_store(&ticks, 20);
    a20_perf_finish(A20_PERF_MM_DESTROY_CALLS, A20_PERF_MM_DESTROY_TICKS, sample);
    assert(g_a20_perf_percpu[0].values[A20_PERF_CLOCK_REGRESSIONS] == 1);
    assert(g_a20_perf_percpu[0].values[A20_PERF_MM_DESTROY_CALLS] == 1);
    assert(!a20_perf_control("stop", 4));
    assert(!a20_perf_control("reset", 5));
    assert(!g_a20_perf_excluded_syscalls);

    /* A stop/restart inside the clock read must not manufacture a sample
     * for the newly created generation from an older active-state read. */
    assert(!a20_perf_control("start", 5));
    generation = g_a20_perf_generation;
    sample_clock_hook = restart_during_timestamp;
    assert(!syscall_profile_now().generation);
    assert(g_a20_perf_generation != generation);
    assert(!a20_perf_control("stop", 4));
    assert(!a20_perf_control("reset", 5));
    pthread_t threads[4];
    for (unsigned i = 0; i < 4; i++) assert(!pthread_create(&threads[i], NULL, worker, (void *)(uintptr_t)i));
    for (unsigned round = 0; round < 50; round++) {
        assert(!a20_perf_control("start", 5));
        while (counter() < 1000) sched_yield();
        assert(!a20_perf_control("stop", 4));
        uint64_t frozen = counter();
        for (unsigned i = 0; i < 20; i++) sched_yield();
        assert(counter() == frozen && frozen >= 1000);
        a20_perf_format(buf, sizeof(buf));
        assert(strstr(buf, "snapshot_frozen: 1\n"));
    }
    atomic_store(&finish, 1);
    for (unsigned i = 0; i < 4; i++) assert(!pthread_join(threads[i], NULL));
    assert(!test_preempt);
    puts("PERF_WINDOWS: read-only snapshots, strict control, tick zero, epochs, 50 concurrent freeze/restart rounds PASS");
}
