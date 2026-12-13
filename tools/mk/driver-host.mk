# Build from the OS root with the same kernel header flags as make test.
DRIVER_HOST_SRC := tests/tools/driver-host
DRIVER_HOST_OUT := $(TMPDIR)/driver-host
DRIVER_HOST_BINS := $(addprefix $(DRIVER_HOST_OUT)/,driver_descriptor_test \
                    driver_store_legacy_test pci_mmio_segment_test sdk_v2_dma_test \
                    iommu_segment_test drvmod_unload_policy_test udisk_dma_policy_test)

.PHONY: check-driver-host
full-host-tests: check-driver-host
check-driver-host: $(DRIVER_HOST_BINS)
	@set -e; for binary in $^; do "$$binary"; done
	@$(PYTHON) -m unittest discover -s $(DRIVER_HOST_SRC)
	@echo 'check-driver-host: PASS'

$(DRIVER_HOST_OUT)/sdk_v2_dma_test: $(DRIVER_HOST_OUT)/sdk_v2.o
$(DRIVER_HOST_OUT)/sdk_v2.o: kernel/drvmod/sdk_v2.c
$(DRIVER_HOST_BINS:=.o): $(DRIVER_HOST_OUT)/%.o: $(DRIVER_HOST_SRC)/%.c
$(DRIVER_HOST_BINS:=.o) $(DRIVER_HOST_OUT)/sdk_v2.o:
	@mkdir -p $(@D)
	$(HOST_CC) $(HOST_CFLAGS) $(SELFTEST_ARCH_FLAGS) -DCONFIG_NR_CPUS=2 \
		-DBRINGUP -ffreestanding -ffunction-sections -fdata-sections \
		-MMD -MP -Ikernel/include -Ikernel -c $< -o $@

$(DRIVER_HOST_BINS): $(DRIVER_HOST_OUT)/%: $(DRIVER_HOST_OUT)/%.o
	$(HOST_CC) $(HOST_CFLAGS) $^ -Wl,--gc-sections -o $@

-include $(DRIVER_HOST_BINS:=.d) $(DRIVER_HOST_OUT)/sdk_v2.d

# Requires a host compiler with ASan and UBSan.
.PHONY: check-surface-host
check-surface-host:
	$(PYTHON) tests/surface/test_surface_clocks.py --cc "$(HOST_CC)" --out "$(TMPDIR)/surface/clocks"
	$(PYTHON) tests/surface/test_wcn7850_service.py --cc "$(HOST_CC)" --out "$(TMPDIR)/surface/service"
