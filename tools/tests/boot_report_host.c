#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <stdarg.h>
#define ENOSPC 28
#define SPINLOCK_INIT 1
typedef int spinlock_t;
#define KLOG_REC_MSG_MAX 240
#define KLOG_REC_FAC_MAX 16
#define KLOG_REC_COUNT 128
#define KLOG_ERR 3
#define KLOG_WARN 2
#define KLOG_BOOT_REPORT_SIZE (16U * 1024U)
#define KLOG_REPORT_RECORDS 48U
#define A20OS_SYSNAME "A20OS"
#define A20OS_VERSION "test"
#define EINVAL 22
#define ENOMEM 12
/* RECORD */
static klog_record_t klog_recs[KLOG_REC_COUNT];
static uint32_t klog_rec_count, klog_rec_tail, klog_rec_seq;
static uint32_t klog_error_records, klog_warning_records;

static int held, klog_lock = 1, fail_alloc;
static const char *storage = "ram", *health = "ready";
static unsigned klog_runtime_report_max_records = 48, klog_runtime_report_context = 1;
static int boot_report_mode(void) { return 0; }
static unsigned boot_report_window_ms(void) { return 10000; }
static unsigned boot_report_settle_ms(void) { return 500; }
static uint64_t spin_lock_irqsave(int *lock) { assert(!held); held = *lock; return 0; }
static void spin_unlock_irqrestore(int *lock, uint64_t flags) { (void)flags; assert(held == *lock); held = 0; }
static void *kmalloc(size_t size) { assert(!held); return fail_alloc ? NULL : malloc(size); }
static void kfree(void *p) { assert(!held); free(p); }
static const char *klog_boot_id(void) { return "test-boot"; }
static void timekeeping_get_monotonic(uint64_t *out) { out[0] = 12; out[1] = 345000000; }
static void timekeeping_get_realtime(uint64_t *out) { out[0] = 1; out[1] = 0; }
typedef struct { int phase, protocol; } boot_context_t;
static boot_context_t boot = {5, 1};
static const boot_context_t *boot_context_get(void) { return &boot; }
static const struct { const char *name; } board = {"generic-test-board"}, *current_board = &board;
static const char *klog_disk_storage(void) { return storage; }
static const char *klog_disk_health(void) { return health; }
static const char *klog_disk_dir(void) { return "/var/log/a20"; }
static int klog_level = 1;
static void klog_emit_text(int level, const char *message, size_t len);
/* FORMATTER */
static void push(int level, const char *facility, const char *message) {
    uint64_t flags = spin_lock_irqsave(&klog_lock);
    klog_append_record(level, message, strlen(message));
    /* Facility extraction itself is checked by the event fixture. */
    snprintf(klog_recs[(klog_rec_tail + klog_rec_count - 1) % KLOG_REC_COUNT].facility,
             KLOG_REC_FAC_MAX, "%s", facility);
    spin_unlock_irqrestore(&klog_lock, flags);
}
static void klog_emit_text(int level, const char *message, size_t len) {
    uint64_t flags = spin_lock_irqsave(&klog_lock);
    klog_append_record(level, message, len);
    spin_unlock_irqrestore(&klog_lock, flags);
}
int main(void) {
    char buffer[KLOG_BOOT_REPORT_SIZE];
    boot_report_init_prepared("/bin/init", 1);
    push(1, "NET", "network ready");
    assert(!klog_has_errors());
    assert(boot_report_format(buffer, sizeof(buffer)) > 0);
    assert(strstr(buffer, "log: ram at") && strstr(buffer, "retention: volatile"));
    assert(strstr(buffer, "kernel_phase=ready") && strstr(buffer, "pid=1 image=/bin/init"));
    assert(!strstr(buffer, "ps2=") && !strstr(buffer, "xhci_fatal="));
    assert(boot_report_format(buffer, 4096) == -EINVAL);
    fail_alloc = 1; assert(boot_report_format(buffer, sizeof(buffer)) == -ENOMEM); fail_alloc = 0;
    push(1, "BUS", "[ERR] controller unavailable");
    assert(klog_has_errors());
    push(KLOG_ERR, "STORAGE", "critical storage error");
    assert(klog_has_errors());
    for (unsigned i = 0; i < 100; i++) push(1, "NET", "later informational message");
    uint32_t seq = klog_rec_seq;
    int n = boot_report_format(buffer, sizeof(buffer));
    assert(n > 0 && n < (int)sizeof(buffer));
    assert(strstr(buffer, "critical storage error") && strstr(buffer, "shown=48"));
    assert(strstr(buffer, "errors=2") && strstr(buffer, "===== END BOOT REPORT ====="));
    klog_runtime_report_context = 0;
    assert(boot_report_format(buffer, sizeof(buffer)) > 0);
    assert(strstr(buffer, "shown=2 matching=2 omitted=0"));
    assert(!strstr(buffer, "later informational message"));
    klog_runtime_report_max_records = 1;
    assert(boot_report_format(buffer, sizeof(buffer)) > 0);
    assert(strstr(buffer, "shown=1 matching=2 omitted=1"));
    assert(strstr(buffer, "critical storage error") && !strstr(buffer, "controller unavailable"));
    klog_runtime_report_max_records = 0;
    assert(boot_report_format(buffer, sizeof(buffer)) > 0);
    assert(strstr(buffer, "shown=0 matching=2 omitted=2") && strstr(buffer, "errors=2"));
    assert(!strstr(buffer, "critical storage error"));
    klog_runtime_report_max_records = 48;
    klog_runtime_report_context = 1;
    assert(klog_rec_seq == seq);
    assert(klog_rec_seq == seq);
    storage = "persistent"; health = "io-error";
    assert(boot_report_format(buffer, sizeof(buffer)) > 0);
    assert(strstr(buffer, "log: persistent") && strstr(buffer, "writer: io-error"));
    assert(!strstr(buffer, "retention: volatile"));
    for (unsigned i = 0; i < 100; i++) push(KLOG_WARN, "DRIVER", "warning");
    assert(boot_report_format(buffer, sizeof(buffer)) > 0);
    assert(strstr(buffer, "overwritten=75") && strstr(buffer, "warnings=100"));
    assert(!klog_has_errors());
    char longest[KLOG_REC_MSG_MAX];
    memset(longest, 'x', sizeof(longest) - 1); longest[sizeof(longest) - 1] = 0;
    for (unsigned i = 0; i < KLOG_REPORT_RECORDS; i++)
        push(KLOG_ERR, "LONGESTFACILITY", longest);
    n = boot_report_format(buffer, sizeof(buffer));
    assert(n > 0 && n < (int)sizeof(buffer) && strstr(buffer, "===== END BOOT REPORT ====="));
    seq = klog_rec_seq;
    assert(klog_event_write(0, "DEBUG", "filtered") == 0 && klog_rec_seq == seq);
    assert(klog_event_write(KLOG_WARN, "NEW-SUBSYSTEM-LONG", "value=%u\n", 42) > 0);
    const klog_record_t *last = &klog_recs[(klog_rec_tail + klog_rec_count - 1) % KLOG_REC_COUNT];
    assert(last->level == KLOG_WARN && !strncmp(last->facility, "NEW-SUBSYSTEM-LONG", 15));
    assert(strstr(last->msg, "value=42"));
    assert(klog_event_write(KLOG_ERR, NULL, "raw failure %d\n", 3) == 14);
    last = &klog_recs[(klog_rec_tail + klog_rec_count - 1) % KLOG_REC_COUNT];
    assert(last->level == KLOG_ERR && !strcmp(last->facility, "kernel"));
    assert(!strcmp(last->msg, "raw failure 3\n"));
    char oversized[1400];
    memset(oversized, 'x', sizeof(oversized) - 1);
    oversized[sizeof(oversized) - 1] = 0;
    assert(klog_event_write(KLOG_WARN, "LONG", "%s", oversized) == 1023);
    assert(!held); return 0;
}
