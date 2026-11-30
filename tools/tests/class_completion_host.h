/* Host scheduler substitute for framework tests that compile driver_protocol.c. */
#include <pthread.h>

#ifndef CLASS_COMPLETION_LINKAGE
#define CLASS_COMPLETION_LINKAGE
#endif

static pthread_mutex_t completion_mutex = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t completion_changed = PTHREAD_COND_INITIALIZER;
extern void host_class_completion_waiting(void) __attribute__((weak));

CLASS_COMPLETION_LINKAGE void completion_init(completion_t *completion)
{
    completion->done = 0;
}

CLASS_COMPLETION_LINKAGE void complete(completion_t *completion)
{
    pthread_mutex_lock(&completion_mutex);
    completion->done++;
    pthread_cond_broadcast(&completion_changed);
    pthread_mutex_unlock(&completion_mutex);
}

CLASS_COMPLETION_LINKAGE void wait_for_completion(completion_t *completion)
{
    pthread_mutex_lock(&completion_mutex);
    while (!completion->done) {
        if (host_class_completion_waiting)
            host_class_completion_waiting();
        pthread_cond_wait(&completion_changed, &completion_mutex);
    }
    completion->done--;
    pthread_mutex_unlock(&completion_mutex);
}
