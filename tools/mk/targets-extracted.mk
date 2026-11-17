# Test rules extracted from mixed OS build fragments.
check-net-backend-host:
	sh tests/tools/tests/net_backend_host.sh
check-cluster-ssi:
	$(PYTHON) tests/tools/cluster/check-cluster-ssi.py
check-cluster-ssi-network:
	$(PYTHON) tests/tools/cluster/check-cluster-ssi-network.py
smoke-mlibc-sbase:
	$(PYTHON) tests/tools/smoke.py smoke-mlibc-sbase

smoke-mlibc:
	$(PYTHON) tests/tools/smoke.py smoke-mlibc

smoke-mlibc-fork:
	$(PYTHON) tests/tools/smoke.py smoke-mlibc-fork

smoke-mlibc-dynamic:
	$(PYTHON) tests/tools/smoke.py smoke-mlibc-dynamic

smoke-mlibc-mksh:
	$(PYTHON) tests/tools/smoke.py smoke-mlibc-mksh

smoke-native-libc:
	$(PYTHON) tests/tools/smoke.py smoke-native-libc --arch $(ARCH)

check-cluster-memory:
	$(PYTHON) tests/tools/cluster/check-cluster-memory.py

check-cluster-memory-network:
	$(PYTHON) tests/tools/cluster/check-cluster-memory-network.py
check-boot-report:
	$(PYTHON) -m unittest tests.tools.tests.test_boot_report tests.tools.tests.test_a20log
	EVIDENCE_DIR="$(CURDIR)/.kernel-build/smoke/boot-report-procfs" \
	    RUST_TEST_TARGETS=riscv64imac-unknown-none-elf BOOT_REPORT_SUPPORT=1 sh tests/tools/host-tests/test-procfs-node-state-host.sh
	$(PYTHON) tests/tools/qemu/check_boot_report.py --x86

check-observability-host:
	$(PYTHON) -m unittest tests.tools.tests.test_perf_windows tests.tools.tests.test_diagnostics tests.tools.tests.test_lock_metrics tests.tools.tests.test_observe tests.tools.tests.test_procfs_diag_snapshot tests.tools.tests.test_boot_report
	EVIDENCE_DIR=$(OBSERVABILITY_GATE_DIR)/procfs DIAGNOSTICS_SUPPORT=1 BOOT_REPORT_SUPPORT=1 RUST_TEST_TARGETS=riscv64imac-unknown-none-elf sh tests/tools/host-tests/test-procfs-node-state-host.sh

check-observability: check-observability-host
	$(MAKE) ARCH=riscv64 BUILD_DIR=$(OBSERVABILITY_GATE_DIR)/dev RAMFS_USER=1 LOG_BOOT_REPORT=1 DIAG_BOOT=1 DIAG_TRACE=1 DIAG_TRACE_BOOT=1 DIAG_TRACE_MASK=3 kernel-only
	$(PYTHON) tests/tools/qemu/check_observability_elf.py --mode enabled --kernel $(OBSERVABILITY_GATE_DIR)/dev/kernel.elf
	$(PYTHON) tests/tools/qemu/check_observability.py --arch riscv64 --diagnostics --kernel $(OBSERVABILITY_GATE_DIR)/dev/kernel.elf --output $(OBSERVABILITY_GATE_DIR)/riscv64-guest
	$(MAKE) ARCH=x86_64 BUILD_DIR=$(OBSERVABILITY_GATE_DIR)/x86 RAMFS_USER=1 DRIVER_DEPLOYMENT=embedded LOG_BOOT_REPORT=1 DIAG_BOOT=1 DIAG_TRACE=1 DIAG_TRACE_BOOT=1 DIAG_TRACE_MASK=3 kernel-only
	$(PYTHON) tests/tools/qemu/check_observability_elf.py --mode enabled --kernel $(OBSERVABILITY_GATE_DIR)/x86/kernel.elf
	$(PYTHON) tests/tools/qemu/check_observability.py --arch x86_64 --diagnostics --kernel $(OBSERVABILITY_GATE_DIR)/x86/kernel.elf --output $(OBSERVABILITY_GATE_DIR)/x86_64-guest
	$(MAKE) ARCH=riscv64 BUILD_DIR=$(OBSERVABILITY_GATE_DIR)/cut RAMFS_USER=1 LOG_ENABLED=0 LOG_PERSISTENT=0 LOG_BOOT_REPORT=0 METRICS_ENABLED=0 DIAG_BOOT=0 DIAG_TRACE=0 kernel-only
	$(PYTHON) tests/tools/qemu/check_observability_elf.py --mode off --kernel $(OBSERVABILITY_GATE_DIR)/cut/kernel.elf
	$(PYTHON) tests/tools/qemu/check_observability.py --arch riscv64 --cut --kernel $(OBSERVABILITY_GATE_DIR)/cut/kernel.elf --output $(OBSERVABILITY_GATE_DIR)/off-guest
smoke-mesa-attach: DISPLAY_MODE=gui
smoke-mesa-attach: QEMU_GUI_DISPLAY=egl-headless
smoke-mesa-attach: $(FAT32_IMG) $(KERNEL_ELF)
	$(PYTHON) tools/packaging/mkrootfs.py --arch $(ARCH) \
		--world packages/world/mesa-probe.world \
		--overlay tests/tools/tests/mesa-probe-overlay \
		$(if $(filter-out 0,$(shell id -u)),--usermode,) \
		$(if $(PKG_SIGN_KEY),--keys-dir $(abspath $(PKG_KEYS_DIR)),--allow-untrusted) \
		--output $(SMOKE_MESA_IMG) --size-mb 1024
	@$(PYTHON) tests/tools/smoke.py mesa-attach \
		--label "$(ARCH)" \
		--log-dir "$(SMOKE_LOG_DIR)" \
		--qemu "$(QEMU)" \
		$(addprefix --qemu-flag=,$(QEMU_FLAGS_NO_SDCARD)) \
		--img "$(SMOKE_MESA_IMG)" \
		--blk-second "$(QEMU_BLK_SECOND)" \
		--kernel "$(KERNEL_ELF)" \
		--timeout 900s \
		$(if $(filter 1,$(MESA_REQUIRE_VIRGL_ATTACH)),--require-virgl-attach,) \
		--input-delay "$(SMOKE_INPUT_DELAY)"

smoke-devtools: $(FAT32_IMG) $(KERNEL_ELF)
	$(PYTHON) tools/packaging/mkrootfs.py --arch $(ARCH) \
		--world packages/world/devtools-smoke.world \
		--overlay tests/tools/tests/devtools-overlay \
		$(if $(filter-out 0,$(shell id -u)),--usermode,) \
		$(if $(PKG_SIGN_KEY),--keys-dir $(abspath $(PKG_KEYS_DIR)),--allow-untrusted) \
		--output $(SMOKE_DEVTOOLS_IMG) --size-mb 768
	@$(PYTHON) tests/tools/smoke.py devtools \
		--label "$(ARCH)" \
		--log-dir "$(SMOKE_LOG_DIR)" \
		--qemu "$(QEMU)" \
		$(addprefix --qemu-flag=,$(QEMU_FLAGS_NO_SDCARD)) \
		--img "$(SMOKE_DEVTOOLS_IMG)" \
		--blk-second "$(QEMU_BLK_SECOND)" \
		--kernel "$(KERNEL_ELF)" \
		--timeout 900s \
		--input-delay "$(SMOKE_INPUT_DELAY)"
ifeq ($(DRIVER_DEPLOYMENT),generic)
smoke-drvmod-riscv64:
	$(PYTHON) tests/tools/smoke.py smoke-drvmod-riscv64

smoke-drvmod-aarch64:
	$(PYTHON) tests/tools/smoke.py smoke-drvmod-aarch64

smoke-drvmod-loongarch64:
	$(PYTHON) tests/tools/smoke.py smoke-drvmod-loongarch64

smoke-drvmod-x86_64:
	$(PYTHON) tests/tools/smoke.py smoke-drvmod-x86_64

smoke-drvmod: smoke-drvmod-riscv64 smoke-drvmod-x86_64 smoke-drvmod-aarch64 smoke-drvmod-loongarch64

else
smoke-drvmod-riscv64 smoke-drvmod-aarch64 smoke-drvmod-loongarch64 smoke-drvmod-x86_64 smoke-drvmod:
	@echo "driver module smokes require DRIVER_DEPLOYMENT=generic"
	@false

endif

check-smp-native:
	$(PYTHON) tests/tools/qemu/check-smp-native.py
smoke-native-suite:
	$(PYTHON) tests/tools/smoke.py native-suite --arch $(ARCH)

smoke-native-fs-all:
	$(PYTHON) tests/tools/smoke.py smoke-native-fs-all --arch $(ARCH)

smoke-native-ufs:
	$(PYTHON) tests/tools/smoke.py smoke-native-ufs --arch $(ARCH)

smoke-dual-input:
	$(PYTHON) tests/tools/smoke.py smoke-dual-input

smoke-native-ubd:
	$(PYTHON) tests/tools/smoke.py smoke-native-ubd --arch $(ARCH)

smoke-native-isolation:
	$(PYTHON) tests/tools/smoke.py smoke-native-isolation --arch $(ARCH)

smoke-native-registry:
	$(PYTHON) tests/tools/smoke.py smoke-native-registry --arch $(ARCH)

smoke-native-rtcd:
	$(PYTHON) tests/tools/smoke.py smoke-native-rtcd --arch $(ARCH)

smoke-native-shmring:
	$(PYTHON) tests/tools/smoke.py smoke-native-shmring --arch $(ARCH)

smoke-clock-vdso:
	$(PYTHON) tests/tools/smoke.py smoke-clock-vdso

smoke-native-svc:
	$(PYTHON) tests/tools/smoke.py smoke-native-svc --arch $(ARCH)

smoke-native-rust-peer:
	$(PYTHON) tests/tools/smoke.py smoke-native-rust-peer --arch $(ARCH)

smoke-native-rust-idl-service:
	$(PYTHON) tests/tools/smoke.py smoke-native-rust-idl-service --arch $(ARCH)

smoke-native-contract:
	$(PYTHON) tests/tools/smoke.py smoke-native-contract --arch $(ARCH)

smoke-native-cluster:
	$(PYTHON) tests/tools/smoke.py smoke-native-cluster --arch $(ARCH)

smoke-native-personality:
	$(PYTHON) tests/tools/smoke.py smoke-native-personality --arch $(ARCH)

smoke-abi-behavior-both:
	$(PYTHON) tests/tools/smoke.py smoke-abi-behavior-both

smoke-abi-behavior-linux:
	$(PYTHON) tests/tools/smoke.py smoke-abi-behavior-linux

smoke-idl-ack-aarch64:
	sh tools/xlator/run-idl-ack-matrix.sh aarch64

smoke-native-linux:
	$(PYTHON) tests/tools/smoke.py smoke-native-linux --arch $(ARCH)

smoke-native-ipc:
	$(PYTHON) tests/tools/smoke.py smoke-native-ipc --arch $(ARCH)

smoke-native-ipc-wake-race:
	$(PYTHON) tests/tools/smoke.py smoke-native-ipc-wake-race

smoke-native-ipc-queued-reply:
	$(PYTHON) tests/tools/smoke.py smoke-native-ipc-queued-reply

smoke-native-signal:
	$(PYTHON) tests/tools/smoke.py smoke-native-signal --arch $(ARCH)

smoke-native-dynlink:
	$(PYTHON) tests/tools/smoke.py smoke-native-dynlink --arch $(ARCH)

smoke-native-mm:
	$(PYTHON) tests/tools/smoke.py smoke-native-mm --arch $(ARCH)

smoke-native-futex:
	$(PYTHON) tests/tools/smoke.py smoke-native-futex --arch $(ARCH)

smoke-native-deepen:
	$(PYTHON) tests/tools/smoke.py smoke-native-deepen --arch $(ARCH)

smoke-native-pager-rust:
	$(PYTHON) tests/tools/smoke.py smoke-native-pager-rust --arch $(ARCH)

smoke-native-ext:
	$(PYTHON) tests/tools/smoke.py smoke-native-ext --arch $(ARCH)

smoke-native-debug:
	$(PYTHON) tests/tools/smoke.py smoke-native-debug --arch $(ARCH)

smoke-native-cluster-supervisor:
	$(PYTHON) tests/tools/smoke.py smoke-native-cluster-supervisor

check-native-sync:
	$(PYTHON) tests/tools/native/check-native-sync.py --task-objects-impl $(TASK_OBJECTS_IMPL)

check-native-thread-admission:
	$(PYTHON) tests/tools/native/check-native-thread-admission.py

check-native-task-object:
	$(PYTHON) tests/tools/native/check-native-task-object.py

check-native-runtime:
	$(PYTHON) tests/tools/native/check-native-runtime.py

check-native-spawn-admission:
	$(PYTHON) tests/tools/native/check-native-spawn-admission.py

check-native-exec-features:
	$(PYTHON) tests/tools/native/check-native-exec-features.py
