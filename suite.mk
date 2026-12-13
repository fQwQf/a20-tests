# Loaded by the OS only for explicitly requested integration goals.
export PYTHONPATH := $(CURDIR)/tests/tools:$(CURDIR)/tools:$(CURDIR)/tools/cli:$(CURDIR)$(if $(PYTHONPATH),:$(PYTHONPATH))
include tests/tools/mk/config.mk
ifndef SELFTEST_BINS
include tests/tools/mk/unit.mk
endif
include tests/tools/mk/driver-host.mk
include tests/tools/mk/targets-gates.mk
include tests/tools/mk/targets-smoke.mk
include tests/tools/mk/targets-steps.mk
include tests/tools/mk/targets-bench.mk
include tests/tools/mk/execution.mk
include tests/tools/mk/targets-extracted.mk

.PHONY: tests-help tests-nightly tests-release
tests-help:
	@printf '%s\n' 'Optional a20-tests (pinned submodule)' \
	  'make test                    five kernel mechanism host tests' \
	  'make check-driver-host       driver ABI, PCI MMIO, DMA and SDK isolation' \
	  'make check-surface-host      Surface clocks and Wi-Fi service (ASan/UBSan)' \
	  'make check-smoke-cases       audit make/case wiring without QEMU' \
	  'make check-a20-tests         suite/tool unit tests (additional tools needed)' \
	  'make full-host-tests         full host and cross-ABI harnesses' \
	  'make tests-nightly           representative QEMU boot tests' \
	  'make smoke-<case>            run a specific legacy integration case' \
	  'make tests-release           explicit acceptance target list' \
	  'RELEASE_TEST_TARGETS="..."   override acceptance policy'

tests-nightly: smoke-quickstart smoke-x86_64

# This is a baseline policy; hardware, cluster and GPU acceptance must select
# their actual environment and targets explicitly. No unverified full-coverage claim.
RELEASE_TEST_TARGETS ?= tests-nightly smoke-abi-linux
tests-release: $(RELEASE_TEST_TARGETS)
