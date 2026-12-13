/* Exercise the actual runtime index with deployed board descriptors. */
#include <assert.h>

#include "../../../kernel/drivers/core/driver_manager.c"

static struct driver_index_entry allocated;

void *kcalloc(size_t count, size_t size)
{
    assert(count == 1 && size == sizeof(allocated));
    memset(&allocated, 0, sizeof(allocated));
    return &allocated;
}

void mutex_lock(mutex_t *lock) { (void)lock; }
void mutex_unlock(mutex_t *lock) { (void)lock; }

static void check_index(const a20_driver_descriptor_t *desc,
                        const a20_driver_id_table_t *ids,
                        const a20_driver_match_table_t *extra,
                        uint32_t expected_count)
{
    g_driver_index = NULL;
    manager_index_add("/extra/lib/drivers/fixture.a20drv", "fixture.a20drv",
                      desc, ids, extra);
    assert(g_driver_index == &allocated);
    assert(allocated.desc.match_count == expected_count);
    assert(allocated.has_ids == (ids != NULL));
    assert(allocated.has_matches == (extra != NULL));
}

int main(void)
{
    const a20_driver_descriptor_t legacy = {
        .placement = A20_DRIVER_PLACEMENT_KERNEL_MODULE,
        .abi = A20_DRIVER_ABI,
        .name = "surface-touchpad",
        .match_count = 1,
        .match = {A20_DRIVER_MATCH(A20_DRIVER_BUS_MMIO, 0, 0)},
    };
    check_index(&legacy, NULL, NULL, 0);
    assert(manager_entry_matches_device(&allocated, A20_DRIVER_BUS_MMIO,
                                        0x0088c000, 0));

    a20_driver_descriptor_t desc = legacy;
    desc.match_count = 0;
    check_index(&desc, NULL, NULL, 0);
    desc.match_count = 1;
    desc.match[0].vendor = 0x0088c000;
    check_index(&desc, NULL, NULL, 1);
    assert(!manager_entry_matches_device(&allocated, A20_DRIVER_BUS_MMIO,
                                         0x008a0000, 0));

    desc = legacy;
    desc.match[0].device = 1;
    check_index(&desc, NULL, NULL, 1);
    desc = legacy;
    desc.match_count = 2;
    desc.match[1] = (a20_driver_match_t)A20_DRIVER_MATCH(A20_DRIVER_BUS_PCI, 0x1234, 0x5678);
    check_index(&desc, NULL, NULL, 2);

    desc = legacy;
    desc.placement = A20_DRIVER_PLACEMENT_USER_SERVICE;
    check_index(&desc, NULL, NULL, 1);
    desc = legacy;
    desc.abi = A20_DRIVER_ABI_SDK_V2;
    check_index(&desc, NULL, NULL, 1);

    const a20_driver_id_table_t ids = {
        .count = 1, .ids = {A20_DRIVER_ID(A20_DRIVER_BUS_DT, "hid-over-spi")},
    };
    const a20_driver_match_table_t extra = {
        .count = 1, .match = {A20_DRIVER_MATCH(A20_DRIVER_BUS_PCI, 0x1234, 0x5678)},
    };
    check_index(&legacy, &ids, NULL, 1);
    check_index(&legacy, NULL, &extra, 1);
    puts("DRIVER_STORE_LEGACY_TEST: PASS");
    return 0;
}
