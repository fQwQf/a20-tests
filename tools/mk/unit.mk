# Fast host tests for kernel mechanisms.
SELFTEST_NAMES := iova_allocator_test kexec_fdt_test pci_segment_test \
                  udriver_policy_test aarch64_module_reloc_test
SELFTEST_BINS := $(addprefix $(TMPDIR)/unit/,$(SELFTEST_NAMES))

.PHONY: test host-tests
test host-tests: $(SELFTEST_BINS)
	@set -e; for binary in $(SELFTEST_BINS); do "$$binary"; done
	@echo 'unit: PASS'

# The IOVA allocator is a kernel translation unit; link it into its host test.
$(TMPDIR)/unit/iova_allocator_test: tests/unit/iova_allocator_test.c \
		kernel/drivers/iommu/iova.c kernel/include/drivers/iommu/iova.h
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -MMD -MP -Ikernel/include -Ikernel $(filter %.c,$^) -o $@

# Host architecture flags for kernel-header extraction tests so selftests run
# on both x86_64 and aarch64 hosts without pulling foreign inline assembly.
HOST_UNAME_M := $(shell uname -m)
ifeq ($(HOST_UNAME_M),aarch64)
SELFTEST_ARCH_FLAGS := -DCONFIG_AARCH64 -DCONFIG_LOCK_HOST_TEST=1 -Ikernel/arch/aarch64/include
else ifeq ($(HOST_UNAME_M),arm64)
SELFTEST_ARCH_FLAGS := -DCONFIG_AARCH64 -DCONFIG_LOCK_HOST_TEST=1 -Ikernel/arch/aarch64/include
else ifeq ($(HOST_UNAME_M),riscv64)
SELFTEST_ARCH_FLAGS := -DCONFIG_RISCV64 -DCONFIG_LOCK_HOST_TEST=1 -Ikernel/arch/riscv64/include
else
SELFTEST_ARCH_FLAGS := -DCONFIG_X86_64 -DCONFIG_LOCK_HOST_TEST=1 -Ikernel/arch/x86_64/include
endif

$(TMPDIR)/unit/kexec_fdt_test: tests/unit/kexec_fdt_test.c \
		kernel/core/kexec_fdt.c kernel/core/fdt_view.c \
		kernel/firmware/devicetree/node.c
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -MMD -MP -Ikernel/include -Ikernel $(filter %.c,$^) -o $@

# Native device_open segment validation and capability lookup propagation.
# device_cap.c is linked with function sections so only the exercised
# capability path and its stubs are retained.
$(TMPDIR)/unit/pci_segment_test: tests/unit/pci_segment_test.c \
		kernel/include/drivers/iommu.h \
		kernel/drivers/udriver/device_cap.c \
		kernel/abi/native/device_open_validate.h \
		kernel/include/abi/native/types.h \
		kernel/include/drivers/udriver/device_cap.h \
		kernel/include/drivers/bus/pci_bus.h
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -Wno-builtin-declaration-mismatch \
		-DBRINGUP -DCONFIG_NR_CPUS=2 $(SELFTEST_ARCH_FLAGS) \
		-ffunction-sections -fdata-sections \
		-Ikernel/include -Ikernel \
		tests/unit/pci_segment_test.c kernel/drivers/udriver/device_cap.c \
		-Wl,--gc-sections -o $@

# The policy table is included as a translation unit so its append-only list
# and bootarg parsing are exercised without the rest of udriver.c.
$(TMPDIR)/unit/udriver_policy_test: tests/unit/udriver_policy_test.c \
		kernel/include/drivers/block/udisk_dma.h \
		kernel/include/drvmod/unload_policy.h \
		kernel/drivers/udriver/udriver_policy.c \
		kernel/include/drivers/udriver/udriver_policy.h
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -Wno-builtin-declaration-mismatch \
		-DBRINGUP -DCONFIG_NR_CPUS=2 $(SELFTEST_ARCH_FLAGS) \
		-Ikernel/include -Ikernel \
		tests/unit/udriver_policy_test.c -o $@

$(TMPDIR)/unit/aarch64_module_reloc_test: tests/unit/aarch64_module_reloc_test.c \
		kernel/arch/common/module_reloc.c kernel/drvmod/loader.c \
		kernel/include/drvmod/export.h kernel/include/drvmod/reloc.h
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) $(SELFTEST_ARCH_FLAGS) -DCONFIG_NR_CPUS=2 -DARCH_ELF_MACHINE=183 \
		-ffreestanding -ffunction-sections -fdata-sections \
		-Ikernel/include -Ikernel $(filter %.c,$^) -Wl,--gc-sections -o $@

-include $(SELFTEST_BINS:=.d)
