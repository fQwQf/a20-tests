"""BSD connect waits keep deadlines/signals without losing a completion."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.tools.tests.test_usb_hid_readiness import function

ROOT = Path(__file__).resolve().parents[3]

MODEL = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <limits.h>
#include <string.h>
#include <errno.h>
#define ERESTARTSYS 512
#define PROC_WAIT_INTERRUPTIBLE 1
enum {PROC_WAKE_EVENT, PROC_WAKE_TIMEOUT, PROC_WAKE_SIGNAL, PROC_WAKE_CANCEL};
enum {SUCCESS, TIMEOUT, SIGNAL, EARLY, AFTER_LINK, SPURIOUS, NO_TASK, LINK_FAIL};
typedef int proc_wake_reason_t;
typedef struct {int held;} spinlock_t;
typedef struct {int linked;} wait_queue_entry_t;
typedef struct {wait_queue_entry_t *entry;} wait_queue_t;
typedef struct {spinlock_t lock; unsigned done; wait_queue_t waiters;} completion_t;
typedef struct {void *task;} proc_wait_token_t;
struct bsd_socket;
typedef struct {
 int nonblock,tcp_connecting,connected,ever_connected,peer_closed,pending_error;
 uint64_t timeout;
 wait_queue_t read_waitq,write_waitq;
 struct bsd_socket *transport_private;
} net_socket_t;
typedef struct bsd_socket {
 net_socket_t *socket;
 int fd,connecting,connect_result;
 completion_t connect_done;
} bsd_socket_t;
typedef struct {int fd; const void *address; size_t length;} address_job_t;
static bsd_socket_t state;
static net_socket_t sock;
static int connecting_count,mode,executor_result,prepared,finished,commits,links;
static int net_locked,pending_signal,after_link,task;
static uint64_t now,park_deadline;
static void connect_finish(bsd_socket_t *,int);
static uint64_t timer_get_ticks(void){return now;}
static uint64_t net_socket_timeout_snapshot(net_socket_t *s,int write){assert(write);return s->timeout;}
static int net_task_has_unblocked_signal(void *t){assert(t==&task);return pending_signal;}
static void *proc_current(void){return &task;}
static uint64_t net_sock_lock(net_socket_t *s){assert(s==&sock&&!net_locked);net_locked=1;return 0;}
static void net_sock_unlock(net_socket_t *s,uint64_t irq){(void)irq;assert(s==&sock&&net_locked);net_locked=0;}
static uint64_t spin_lock_irqsave(spinlock_t *l){assert(!l->held);l->held=1;return 0;}
static void spin_unlock_irqrestore(spinlock_t *l,uint64_t irq){
 (void)irq;assert(l->held);l->held=0;
 if(after_link&&state.connect_done.waiters.entry){after_link=0;connect_finish(&state,0);}
}
static void completion_init(completion_t *c){memset(c,0,sizeof(*c));}
static unsigned wait_queue_wake_all(wait_queue_t *q,uintptr_t key,int reason){
 (void)key;(void)reason;
 if(!q->entry)return 0;
 q->entry->linked=0;q->entry=NULL;return 1;
}
static void complete_all(completion_t *c){
 uint64_t irq=spin_lock_irqsave(&c->lock);c->done=UINT_MAX;
 spin_unlock_irqrestore(&c->lock,irq);
 wait_queue_wake_all(&c->waiters,0,PROC_WAKE_EVENT);
}
static proc_wait_token_t proc_park_prepare(int flags,uint64_t deadline){
 assert(flags==PROC_WAIT_INTERRUPTIBLE&&!net_locked&&!state.connect_done.lock.held);
 if(mode==NO_TASK)return (proc_wait_token_t){0};
 prepared++;park_deadline=deadline;
 if(mode==EARLY)connect_finish(&state,0);
 return (proc_wait_token_t){&task};
}
static int proc_park_cancel(proc_wait_token_t t){assert(t.task==&task&&!state.connect_done.lock.held);return 0;}
static void proc_park_finish(proc_wait_token_t t){
 assert(t.task==&task&&!state.connect_done.lock.held&&!state.connect_done.waiters.entry);finished++;
}
static bool wait_queue_link(wait_queue_t *q,wait_queue_entry_t *e,proc_wait_token_t t,uintptr_t key){
 (void)key;assert(t.task==&task&&state.connect_done.lock.held&&!q->entry);
 if(mode==LINK_FAIL)return false;
 links++;e->linked=1;q->entry=e;return true;
}
static void wait_queue_unlink(wait_queue_t *q,wait_queue_entry_t *e){
 assert(!state.connect_done.lock.held);
 if(q->entry==e)q->entry=NULL;
 e->linked=0;
}
static int proc_wake_reason_is_task_interrupt(int reason){return reason==PROC_WAKE_SIGNAL;}
static proc_wake_reason_t proc_park_commit(proc_wait_token_t t){
 assert(t.task==&task&&!net_locked&&!state.connect_done.lock.held);
 assert(++commits<4);
 if(mode==TIMEOUT){assert(park_deadline==300);now=park_deadline;return PROC_WAKE_TIMEOUT;}
 if(mode==SIGNAL)return PROC_WAKE_SIGNAL;
 if(mode==SPURIOUS&&commits==1)return PROC_WAKE_EVENT;
 if(!state.connect_done.done)connect_finish(&state,0);
 return PROC_WAKE_EVENT;
}
static bsd_socket_t *bsd(net_socket_t *s){return s->transport_private;}
static int connect_job(void *arg){(void)arg;return 0;}
static int a20_bsd_executor_call(int (*fn)(void *),void *arg){
 address_job_t *job=arg;assert(fn==connect_job&&job->fd==7&&job->length==4);
 return executor_result;
}
'''

CHECKS = r'''
static void reset(int scenario){
 memset(&state,0,sizeof(state));memset(&sock,0,sizeof(sock));
 state.socket=&sock;state.fd=7;sock.transport_private=&state;sock.timeout=200;
 mode=scenario;executor_result=-EINPROGRESS;now=100;
 connecting_count=prepared=finished=commits=links=net_locked=pending_signal=after_link=0;
}
static int run(void){char address[4]={0};return connect_transport(&sock,address,4,NULL,0);}
static void balanced(void){assert(prepared==finished&&!state.connect_done.waiters.entry&&!net_locked&&!state.connect_done.lock.held);}
int main(void){
 reset(TIMEOUT);assert(run()==-EINPROGRESS&&now==300);balanced();
 assert(state.connecting&&sock.tcp_connecting&&connecting_count==1);
 assert(run()==-EALREADY);connect_finish(&state,0);
 assert(sock.connected&&sock.ever_connected&&!state.connecting&&!connecting_count);
 reset(SUCCESS);assert(run()==0&&sock.connected);balanced();
 reset(SUCCESS);sock.timeout=0;assert(run()==0&&park_deadline==0);balanced();
 reset(SIGNAL);assert(run()==-ERESTARTSYS&&state.connecting);balanced();
 reset(SIGNAL);pending_signal=1;assert(run()==-ERESTARTSYS&&commits==0);balanced();
 reset(EARLY);assert(run()==0&&links==0&&commits==0);balanced();
 reset(AFTER_LINK);after_link=1;assert(run()==0&&sock.connected&&links==1);balanced();
 reset(SPURIOUS);assert(run()==0&&commits==2&&links==2);balanced();
 reset(NO_TASK);assert(run()==-EAGAIN&&state.connecting);balanced();
 reset(LINK_FAIL);assert(run()==-EAGAIN&&state.connecting);balanced();
 reset(SUCCESS);sock.nonblock=1;assert(run()==-EINPROGRESS&&prepared==0&&state.connecting);balanced();
 reset(SUCCESS);executor_result=-ECONNREFUSED;
 assert(run()==-ECONNREFUSED&&!state.connecting&&!sock.tcp_connecting&&!connecting_count&&prepared==0);balanced();
 return 0;
}
'''


class BsdConnectWait(unittest.TestCase):
    def test_deadline_signal_and_completion_windows(self):
        source = (ROOT / 'kernel/net/backends/bsd/transport.c').read_text()
        source = source.replace('static void connect_clear(bsd_socket_t *state);', '')
        bodies = '\n'.join(function(source, name) for name in
                           ('connect_clear', 'connect_finish', 'connect_wait', 'connect_transport'))
        with tempfile.TemporaryDirectory(prefix='a20-bsd-connect-') as temp:
            c, exe = Path(temp) / 'check.c', Path(temp) / 'check'
            c.write_text(MODEL + bodies + CHECKS)
            compiled = subprocess.run(['cc', '-std=gnu11', '-O1', '-Wall', '-Wextra',
                                       '-Werror', '-fsanitize=undefined', str(c), '-o', str(exe)],
                                      capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            subprocess.run([str(exe)], check=True, timeout=5, capture_output=True)
