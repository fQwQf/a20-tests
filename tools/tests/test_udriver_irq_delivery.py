"""Pending IRQ delivery must wait for the Native queue watch to exist."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class UserDriverIRQDelivery(unittest.TestCase):
    def test_pending_interrupt_restart_and_registration_rollback(self):
        driver = (ROOT / "kernel/drivers/udriver/udriver.c").read_text()
        driver = driver.split("#define UDRIVER_IRQ_MAX", 1)[1].split("void udriver_task_cleanup", 1)[0]
        syscall = (ROOT / "kernel/abi/native/sys_native_device.c").read_text()
        syscall = syscall.split("int64_t sys_a20_device_irq_listen", 1)[1].split("int64_t sys_a20_device_irq_ack", 1)[0]
        prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define IRQF_NO_AUTO_ENABLE 1
#define IRQF_ONESHOT 2
#define A20_OBJ_DEVICE 3
#define A20_OBJ_EVENT_QUEUE 4
#define A20_RIGHT_READ 1
#define A20_EVENT_SIGNALED 0
#define A20_EVENT_MASK(n) (1ULL << (n))
#define A20_OK 0
#define A20_ERR_FAULT 2
#define A20_ERR_BAD_HANDLE 3
#define A20_ERR_ACCESS 4
#define A20_ARG(n) (args->arg[n])
#define A20_VALIDATE_AND_COPY(u, k) do { (k) = *(u); } while (0)
typedef uint64_t a20_handle_t;
typedef struct a20_eventq { int refcount, watched, posted; } a20_eventq_t;
typedef struct { int pid; } task_t;
typedef struct { void *object; uint16_t type; } a20_handle_entry_t;
typedef struct { uint64_t arg[1]; } a20_syscall_args_t;
typedef struct { uint32_t irq; a20_handle_t queue; uint64_t user_data; } a20_device_irq_listen_args_t;
struct a20_ht_internal { int dummy; };
static int g_udr_lock, lock_depth;
static struct { int irq_bindings; } g_a20_objstats;
static task_t current = {42};
static struct a20_ht_internal table;
static a20_eventq_t *selected;
static int enabled, pending, lost, fail_request, fail_watch, cancel_during_watch;
static int (*installed)(int, void *);
static void *installed_priv;
static unsigned long installed_flags;
int udriver_irq_unlisten(uint32_t irq);
static uint64_t spin_lock_irqsave(int *lock) { (void)lock; assert(!lock_depth++); return 0; }
static void spin_unlock_irqrestore(int *lock, uint64_t flags) { (void)lock; (void)flags; assert(lock_depth-- == 1); }
static void a20_objstat_add(int *value, int delta) { *value += delta; }
static void refcount_inc(int *value) { ++*value; }
static void a20_eventq_release(a20_eventq_t *queue) { assert(queue->refcount > 1); --queue->refcount; }
static void irq_disable(uint32_t irq) { assert(irq == 6); enabled = 0; }
static void irq_enable(uint32_t irq) {
    assert(irq == 6 && !lock_depth); enabled = 1;
    if (pending && installed) {
        installed(6, installed_priv);
        if (!(installed_flags & IRQF_ONESHOT)) enabled = 1;
    }
}
static void a20_event_notify(void *key, int type, int event, uint64_t tag, int unused) {
    assert(key == (void *)6 && type == A20_OBJ_DEVICE && event == A20_EVENT_SIGNALED && tag == 99);
    (void)unused;
    if (selected->watched) ++selected->posted; else ++lost;
}
static int request_irq(uint32_t irq, int (*handler)(int, void *), unsigned long flags, void *priv) {
    assert(!lock_depth && !installed);
    if (fail_request) return -1;
    installed = handler; installed_priv = priv; installed_flags = flags;
    if (!(flags & IRQF_NO_AUTO_ENABLE)) irq_enable(irq);
    return 0;
}
static void free_irq(uint32_t irq, void *priv) {
    assert(!lock_depth && installed_priv == priv); irq_disable(irq);
    installed = 0; installed_priv = 0;
}
static task_t *proc_current(void) { return &current; }
static struct a20_ht_internal *task_get_a20_ht(task_t *task) { assert(task == &current); return &table; }
static int64_t a20_handle_lookup_ref_internal(struct a20_ht_internal *ht, a20_handle_t handle,
                                             uint16_t type, int rights, a20_handle_entry_t *entry) {
    assert(ht == &table && handle == 7 && type == A20_OBJ_EVENT_QUEUE && rights == A20_RIGHT_READ);
    ++selected->refcount; entry->object = selected; entry->type = type; return 0;
}
static void a20_object_release(void *object, uint16_t type) {
    assert(type == A20_OBJ_EVENT_QUEUE); a20_eventq_release(object);
}
static int64_t a20_eventq_watch(a20_eventq_t *queue, a20_handle_t handle, void *key,
                               int type, uint64_t mask, uint64_t tag, int flags) {
    assert(queue == selected && handle == 6 && key == (void *)6 && type == A20_OBJ_DEVICE);
    assert(mask == 1 && tag == 99 && !flags);
    if (fail_watch) return -8;
    queue->watched = 1;
    if (cancel_during_watch) assert(!udriver_irq_unlisten(6));
    return 0;
}
static int64_t a20_eventq_cancel(a20_eventq_t *queue, a20_handle_t handle) {
    assert(handle == 6); queue->watched = 0; return 0;
}
'''
        main = r'''
int main(void) {
    a20_device_irq_listen_args_t request = {6, 7, 99};
    a20_syscall_args_t args = {{(uintptr_t)&request}};
    a20_eventq_t first = {1, 0, 0}, second = {1, 0, 0};
    selected = &first; pending = 1;
    assert(sys_a20_device_irq_listen(&args) == A20_OK);
    assert(first.posted == 1 && !lost && !enabled && first.refcount == 2);
    pending = 0; assert(!udriver_irq_ack(6)); assert(enabled);
    pending = 1; irq_enable(6); assert(first.posted == 2 && !enabled);
    assert(!udriver_irq_unlisten(6)); assert(first.refcount == 1 && !g_a20_objstats.irq_bindings);
    selected = &second; /* Replacement owner starts with the source pending. */
    assert(sys_a20_device_irq_listen(&args) == A20_OK);
    assert(second.posted == 1 && !lost && !enabled);
    assert(!udriver_irq_unlisten(6)); second.watched = 0;
    fail_watch = 1;
    assert(sys_a20_device_irq_listen(&args) == -8);
    assert(!installed && !enabled && second.refcount == 1 && !g_a20_objstats.irq_bindings);
    fail_watch = 0; fail_request = 1;
    assert(sys_a20_device_irq_listen(&args) == -A20_ERR_ACCESS);
    assert(second.refcount == 1 && !g_a20_objstats.irq_bindings && !lost);
    fail_request = 0; cancel_during_watch = 1;
    assert(sys_a20_device_irq_listen(&args) == -A20_ERR_BAD_HANDLE);
    assert(!second.watched && second.refcount == 1 && !g_a20_objstats.irq_bindings);
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="a20-user-irq-") as name:
            source = Path(name) / "irq.c"
            source.write_text(prefix + "\n#define UDRIVER_IRQ_MAX" + driver +
                              "\nint64_t sys_a20_device_irq_listen" + syscall + main)
            binary = source.with_suffix("")
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            str(source), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=5)
