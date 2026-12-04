/* The wait harnesses supply deterministic samples in place of the scheduler. */
void proc_thread_usage(task_t *t, proc_usage_t *out)
{
    *out = (proc_usage_t){.user = t->total_time, .system = t->stime_ticks};
}

static void proc_usage_add(proc_usage_t *sum, const proc_usage_t *part)
{
    sum->user += part->user;
    sum->system += part->system;
}

static void proc_group_usage_locked(task_t *t, proc_usage_t *self, proc_usage_t *children)
{
    *children = t->children_usage;
    proc_thread_usage(t, self);
}
