# Host-side unit tests for pure kernel format/helper logic.  These compile
# shared headers with the host compiler and run on the build machine, so
# format regressions are caught without booting the kernel.
HOST_CC ?= $(if $(filter llvm,$(TOOLCHAIN)),$(CLANG) $(LLVM_LINK),gcc)
HOST_CFLAGS ?= -std=gnu99 -O2 -Wall -Wextra

# Every tests/tools/tests/*.c falls into one of the groups below, and only the
# first goes through the generic single-file pattern rule below:
#
#   runnable   -- self-contained, builds with $(HOST_CC) $(HOST_CFLAGS)
#                 -Ikernel/include -Ikernel and has a main().  Default.
#   PROBES     -- no main(); compiled only to expose sizeof/offsetof through
#                 nm, or cross-compiled for another ABI.
#   SCRIPTED   -- needs something the pattern rule cannot supply: a module's
#                 Rust object, a per-arch include path, or a generated header.
#                 Each is built and run by the tools/test-*-host.sh script
#                 named beside it, and check-host-scripts runs all of them.
#
# The SCRIPTED list is explicit rather than a glob so a new self-contained
# harness is still discovered automatically.  Leaving a harness out of either
# list does not silently drop it from the gate: it lands in "runnable" and
# fails the build, which is how these lists were found to be incomplete.

# Runtime probes need explicit benchmark arguments or a QEMU network peer.
# Built by tests/tools/host-tests/build-fork-exit-probes.sh and used by the BSD
# internet guest runner; executing them bare is not a host unit test.
HOST_TESTS_GUESTS := \
    tests/tools/tests/bsd_net_probe.c \
    tests/tools/tests/fork_exit_guest.c \
    tests/tools/tests/fork_exit_bench.c \
    tests/tools/tests/fork_matrix.c

HOST_TESTS_PROBES := \
    tests/tools/tests/fdt_view.c \
    tests/tools/tests/eevdf_node_layout_probe.c \
    tests/tools/tests/rust_rv32_ilp32d_abi.c \
    tests/tools/tests/rust_rv32_sync_abi.c \
    tests/tools/tests/vfs_shutdown_layout.c

# Python-owned harnesses: templates need production code substituted, and
# multi-source adapters need the real implementation linked by their unittest.
# check-a20-tests runs them; the single-file host rule cannot build them.
HOST_TESTS_FIXTURES := \
    tests/tools/tests/ahci_lifecycle_host.c \
    tests/tools/tests/cmos_rtc_snapshot_host.c \
    tests/tools/tests/coredump_x86_host.c \
    tests/tools/tests/dw_i2c_lifecycle_host.c \
    tests/tools/tests/e1000_lifecycle_host.c \
    tests/tools/tests/hda_lifecycle_host.c \
    tests/tools/tests/i2c_hid_lifecycle_host.c \
    tests/tools/tests/ls2k_gmac_lifecycle_host.c \
    tests/tools/tests/nvme_lifecycle_host.c \
    tests/tools/tests/native_fs_chroot_host.c \
    tests/tools/tests/pc_speaker_lifecycle_host.c \
    tests/tools/tests/ps2_lifecycle_host.c \
    tests/tools/tests/r8169_lifecycle_host.c \
    tests/tools/tests/rtl8139_lifecycle_host.c \
    tests/tools/tests/rtw89_broker_lifecycle_host.c \
    tests/tools/tests/starfive_gmac_lifecycle_host.c \
    tests/tools/tests/tpm_lifecycle_host.c \
    tests/tools/tests/usb_disconnect_tree_host.c \
    tests/tools/tests/vinput_lifecycle_host.c \
    tests/tools/tests/virtio_console_lifecycle_host.c \
    tests/tools/tests/virtio_rng_lifecycle_host.c \
    tests/tools/tests/virtio_scsi_lifecycle_host.c \
    tests/tools/tests/virtio_snd_lifecycle_host.c \
    tests/tools/tests/vmsvga_lifecycle_host.c \
    tests/tools/tests/xfsettingsd_lifetime_host.c \
    tests/tools/tests/perf_windows_host.c \
    tests/tools/tests/acpi_ivrs_host.c \
    tests/tools/tests/acpi_ivrs_policy_host.c \
    tests/tools/tests/acpi_ivrs_requesters_host.c \
    tests/tools/tests/amd_iommu_probe_host.c \
    tests/tools/tests/boot_report_host.c \
    tests/tools/tests/diagnostics_host.c \
    tests/tools/tests/driver_dma_buffer_host.c \
    tests/tools/tests/driver_dma_managed_host.c \
    tests/tools/tests/driver_dma_mapping_host.c \
    tests/tools/tests/driver_dma_policy_host.c \
    tests/tools/tests/driver_fence_host.c \
    tests/tools/tests/driver_firmware_host.c \
    tests/tools/tests/driver_irq_sync_host.c \
    tests/tools/tests/driver_memory_host.c \
    tests/tools/tests/driver_probe_cleanup_host.c \
    tests/tools/tests/driver_protocol_host.c \
    tests/tools/tests/driver_quiesce_host.c \
    tests/tools/tests/driver_remove_host.c \
    tests/tools/tests/driver_remove_prepare_host.c \
    tests/tools/tests/driver_resource_host.c \
    tests/tools/tests/driver_workqueue_host.c \
    tests/tools/tests/native_bus_remove_host.c \
    tests/tools/tests/riscv_iommu_queue_host.c \
    tests/tools/tests/riscv_iommu_requester_host.c \
    tests/tools/tests/riscv_iommu_watch_host.c \
    tests/tools/tests/usb_concurrency_host.c \
    tests/tools/tests/usb_endpoint_release_host.c \
    tests/tools/tests/usb_enumeration_cleanup_host.c \
    tests/tools/tests/vmo_unused_host.c \
    tests/tools/tests/xhci_bulk_host.c \
    tests/tools/tests/xhci_callback_host.c \
    tests/tools/tests/xhci_remove_host.c \
    tests/tools/tests/xhci_slot_lifetime_host.c \
    tests/tools/tests/driver_queue_host.c \
    tests/tools/tests/anon_child_mapper_host.c \
    tests/tools/tests/class_stop_host.c \
    tests/tools/tests/drm_binding_host.c \
    tests/tools/tests/driver_buffer_mapping_host.c \
    tests/tools/tests/driver_dma_vmo_host.c \
    tests/tools/tests/gpu_access_host.c \
    tests/tools/tests/physical_mapping_host.c \
    tests/tools/tests/vmo_contiguous_host.c \
    tests/tools/tests/gpu_scanout_vmo_host.c \
    tests/tools/tests/virtio_gpu_stop_host.c

# Harnesses that need a dedicated runner, or that still need updating after the
# net/SSI refactor.  They are excluded from the generic pattern rule; several
# are exercised by their own make targets or scripts (check-cluster-unit,
# check-native-spawn-admission, tests/tools/tests/net_backend_host.sh,
# tests/tools/host-tests/test-bsd-runtime-host.py).
HOST_TESTS_UNBUILT := \
    tests/tools/tests/bsd_clock_host.c \
    tests/tools/tests/bsd_memory_host.c \
    tests/tools/tests/cow_clone_range_host.c \
    tests/tools/tests/cow_snapshot_token_host.c \
    tests/tools/tests/drm_scanout_mapping_host.c \
    tests/tools/tests/drm_scanout_host.c \
    tests/tools/tests/hyp_s2_host.c \
    tests/tools/tests/hyp_sbi_host.c \
    tests/tools/tests/mincore_file_cache_host.c \
    tests/tools/tests/mmtlb_hold_release_host.c \
    tests/tools/tests/net_backend_host.c \
    tests/tools/tests/procfs_diag_snapshot_host.c \
    tests/tools/tests/pt_cache_owner_host.c \
    tests/tools/tests/pt_map_owner_host.c \
    tests/tools/tests/test_clx_board_uart.c \
    tests/tools/tests/test_clx_memory.c \
    tests/tools/tests/test_native_spawn_admission.c \
    tests/tools/tests/x86_pte_block_encoder_host.c

# SCRIPTED, grouped by the driver script that runs them.
HOST_TESTS_SCRIPTED := \
    tests/tools/tests/dma_buffer_unused_host.c \
    tests/tools/tests/test_acpi_tables.c \
    tests/tools/tests/test_uacpi_namespace.c \
    tests/tools/tests/uacpi_host_test_osl.c \
    tests/tools/tests/host_sunxi_mmc.c \
    tests/tools/tests/block_cache_state_host.c \
    tests/tools/tests/rtw89_runtime_host.c \
    tests/tools/tests/completion_state_host.c \
    tests/tools/tests/envelope_policy_host.c \
    tests/tools/tests/ext4_sync_c_scope_host.c \
    tests/tools/tests/ext4_sync_callback_host.c \
    tests/tools/tests/mntns_lifecycle_host.c \
    tests/tools/tests/mount_state_host.c \
    tests/tools/tests/mutate_state_host.c \
    tests/tools/tests/page_cache_state_host.c \
    tests/tools/tests/path_state_host.c \
    tests/tools/tests/path_walk_state_host.c \
    tests/tools/tests/procfs_node_state_host.c \
    tests/tools/tests/procfs_state_host.c \
    tests/tools/tests/rt_throttle_accounting.c \
    tests/tools/tests/rw_mutex_state_host.c \
    tests/tools/tests/test_bcache_flush_adapter.c \
    tests/tools/tests/test_bcache_user_flush.c \
    tests/tools/tests/test_cow_clone.c \
    tests/tools/tests/test_cow_fault.c \
    tests/tools/tests/test_cow_status.c \
    tests/tools/tests/test_fault_status.c \
    tests/tools/tests/test_madvise_policy.c \
    tests/tools/tests/test_mempolicy_state.c \
    tests/tools/tests/test_mmap_policy.c \
    tests/tools/tests/test_mprotect_txn.c \
    tests/tools/tests/test_mremap_dontunmap_txn.c \
    tests/tools/tests/test_mseal_policy.c \
    tests/tools/tests/test_munmap_txn.c \
    tests/tools/tests/test_oom_policy.c \
    tests/tools/tests/test_swap_slots.c \
    tests/tools/tests/test_uxfs_flush_client.c \
    tests/tools/tests/test_vmar_policy.c \
    tests/tools/tests/test_wx_aslr_policy.c \
    tests/tools/tests/ufs_close_token_host.c \
    tests/tools/tests/uxfs_lifetime_state_host.c \
    tests/tools/tests/uxfs_rpc_state_host.c \
    tests/tools/tests/vfile_lifecycle_host.c \
    tests/tools/tests/vfs_shutdown_abi_host.c \
    tests/tools/tests/vnode_identity_bench.c \
    tests/tools/tests/vnode_identity_host.c \
    tests/tools/tests/wait4_host.c \
    tests/tools/tests/wait_queue_state_host.c \
    tests/tools/tests/wait_timer_host.c

HOST_TESTS_SRC := $(filter-out $(HOST_TESTS_GUESTS) $(HOST_TESTS_PROBES) $(HOST_TESTS_SCRIPTED) \
                               $(HOST_TESTS_FIXTURES) $(HOST_TESTS_UNBUILT),\
                               $(wildcard tests/tools/tests/*.c))
HOST_TESTS_BIN := $(patsubst tests/tools/tests/%.c,$(TMPDIR)/a20-host-%,$(HOST_TESTS_SRC))
HOST_TESTS_BIN += $(TMPDIR)/a20-host-test_lwip_allocator_single_lane

# Production firmware/provider/driver graph fixtures, including the real AML
# interpreter. Python owns their multi-source host compilation and UBSan runs.
# Reusable PC driver contracts; no block-device writes or physical reset.
.PHONY: check-pc-drivers
check-pc-drivers: check-component-registry
	$(PYTHON) -m unittest tests.tools.tests.test_driver_queue tests.tools.tests.test_driver_protocol tests.tools.tests.test_driver_fence tests.tools.tests.test_i2c_transport_lifetime \
	  tests.tools.tests.test_firmware_gpio_input tests.tools.tests.test_pc_network_lifetime \
	  tests.tools.tests.test_pc_module_boundary \
	  tests.tools.tests.test_xhci_endpoint_types tests.tools.tests.test_xhci_remove \
	  tests.tools.tests.test_usb_concurrency tests.tools.tests.test_xhci_callback_lifetime tests.tools.tests.test_usb_endpoint_release tests.tools.tests.test_driver_dma_buffer tests.tools.tests.test_xhci_bulk_lifetime tests.tools.tests.test_driver_buffer_mapping tests.tools.tests.test_driver_dma_vmo tests.tools.tests.test_driver_resident_mapping tests.tools.tests.test_gpu_access tests.tools.tests.test_physical_mapping tests.tools.tests.test_vmo_contiguous tests.tools.tests.test_vmo_resident tests.tools.tests.test_gpu_scanout_vmo tests.tools.tests.test_virtio_gpu_stop tests.tools.tests.test_class_stop tests.tools.tests.test_drm_binding \
	  tests.tools.tests.test_xhci_event_owner_race tests.tools.tests.test_xhci_firmware_policy \
	  tests.tools.tests.test_usb_enumeration_cleanup tests.tools.tests.test_smoke_qmp \
	  tests.tools.tests.test_usb_hid_protocol tests.tools.tests.test_usb_hid_readiness \
	  tests.tools.tests.test_usb_hid_console tests.tools.tests.test_usb_keyboard_leds \
	  tests.tools.tests.test_input_mt_state tests.tools.tests.test_evdev_mt_libevdev \
	  tests.tools.tests.test_wifi_broker tests.tools.tests.test_wifi_gui \
	  tests.tools.tests.test_wifi_hardware_address tests.tools.tests.test_wifi_connect_reuse \
	  tests.tools.tests.test_rtw89_runtime tests.tools.tests.test_drm_console_owner \
	  tests.tools.tests.test_desktop_session_log tests.tools.tests.test_session_power \
	  tests.tools.tests.test_laptop_recovery

.PHONY: check-firmware-model
check-firmware-model:
	$(PYTHON) -m unittest tests.tools.tests.test_driver_queue tests.tools.tests.test_driver_protocol tests.tools.tests.test_driver_fence tests.tools.tests.test_firmware_model \
	  tests.tools.tests.test_driver_irq_sync tests.tools.tests.test_udriver_irq_delivery tests.tools.tests.test_drvctl_descriptor_host \
	  tests.tools.tests.test_devicetree tests.tools.tests.test_acpi_tables \
	  tests.tools.tests.test_uacpi_namespace tests.tools.tests.test_pci_resources \
	  tests.tools.tests.test_e1000_interrupt_setup tests.tools.tests.test_ahci_pci_policy \
	  tests.tools.tests.test_xhci_firmware_policy tests.tools.tests.test_usb_enumeration_cleanup \
	  tests.tools.tests.test_usb_hid_readiness \
	  tests.tools.tests.test_xhci_endpoint_types tests.tools.tests.test_xhci_remove \
	  tests.tools.tests.test_usb_concurrency tests.tools.tests.test_xhci_callback_lifetime tests.tools.tests.test_usb_endpoint_release tests.tools.tests.test_driver_dma_buffer tests.tools.tests.test_xhci_bulk_lifetime tests.tools.tests.test_driver_buffer_mapping tests.tools.tests.test_driver_dma_vmo tests.tools.tests.test_driver_resident_mapping tests.tools.tests.test_gpu_access tests.tools.tests.test_physical_mapping tests.tools.tests.test_vmo_contiguous tests.tools.tests.test_vmo_resident tests.tools.tests.test_gpu_scanout_vmo tests.tools.tests.test_virtio_gpu_stop tests.tools.tests.test_class_stop tests.tools.tests.test_drm_binding \
	  tests.tools.tests.test_driver_dma_mapping tests.tools.tests.test_riscv_iommu_requester \
	  tests.tools.tests.test_riscv_iommu_queue \
	  tests.tools.tests.test_alsa_lib_protocol \
	  tests.tools.tests.test_hda_pcm_readiness \
	  tests.tools.tests.test_arch_layout tests.tools.tests.test_arch_mmio \
	  tests.tools.tests.test_arch_fdt_memory tests.tools.tests.test_board_module_devices \
	  tests.tools.tests.test_pine_a64_fdt tests.tools.tests.test_quartz64_zero_fdt \
	  tests.tools.tests.test_lichee_pi_zero_fdt tests.tools.tests.test_riscv_fdt_memory \
	  tests.tools.tests.test_ssi_arch_state tests.tools.tests.test_elf_load_span \
	  tests.tools.tests.test_mcu_heap_backend tests.tools.tests.test_x86_boot_memory \
	  tests.tools.tests.test_x86_baytrail_tsc \
	  tests.tools.tests.test_drm_scanout tests.tools.tests.test_xfce_renderer \
	  tests.tools.tests.test_drm_scanout_mapping \
	  tests.tools.tests.test_aarch64_uefi_memory tests.tools.tests.test_aarch64_uefi_loader \
	  tests.tools.tests.test_class_binding tests.tools.tests.test_native_bus_lifetime \
	  tests.tools.tests.test_driver_remove tests.tools.tests.test_native_bus_remove \
	  tests.tools.tests.test_sunxi_mmc tests.tools.tests.test_sdhci \
	  tests.tools.tests.test_dw_sdio tests.tools.tests.test_ls2k0300_liointc \
	  tests.tools.tests.test_board_shell_profiles tests.tools.tests.test_pc_package_paths \
	  tests.tools.tests.test_serial_shell_smoke tests.tools.tests.test_uart_readiness \
	  tests.tools.tests.test_arm32_poll_abi tests.tools.tests.test_fault_ffi_width \
	  tests.tools.tests.test_vma_release_ffi_width \
	  tests.tools.tests.test_boot_framebuffer \
	  tests.tools.tests.test_dt_framebuffer tests.tools.tests.test_simplefb_lifecycle \
	  tests.tools.tests.test_lsdc_boot tests.tools.tests.test_ls2k0300_scanout \
	  tests.tools.tests.test_quartz64_zero_video \
	  tests.tools.tests.test_sunxi_audio \
	  tests.tools.tests.test_rk817_audio \
	  tests.tools.tests.test_board_audio_enumeration \
	  tests.tools.tests.test_sg2002_audio tests.tools.tests.test_riscv_dma_cache \
	  tests.tools.tests.test_dma_arch_readiness \
	  tests.tools.tests.test_module_clock \
	  tests.tools.tests.test_videoplay tests.tools.tests.test_media_mount \
	  tests.tools.tests.test_ramfs_distro_mount \
	  tests.tools.tests.test_uefi_esp_image tests.tools.tests.test_uefi_world \
	  tests.tools.tests.test_memcpy_boundaries
	$(PYTHON) -m unittest tests.tools.tests.test_sleep_abi

.PHONY: full-host-tests check-instances check-instance-matrix \
        check-component-registry regen-driver-fragment \
        check-trim-registry regen-trim-fragment \
        check-smoke-cases \
        check-flash-backend-registry check-manifests \
        check-a20-tests check-pt-mcs-preempt-window check-proc-wait-window \
        check-tg-leader-lifetime

# Instance/manifest gates (docs/zh/dev/instances.md).  check-instance-matrix pins the
# hosted-arch matrix: every SUPPORTED_HOSTED_ARCHES member must be covered by
# at least one valid instance, so the matrix and instances/ cannot drift.
check-smoke-cases:
	@$(PYTHON) tests/tools/smoke_audit.py

# Unit tests for the a20 toolchain itself (tests/tools/tests/test_a20.py).  Stdlib
# unittest, matching the tool's zero-dependency promise.  Runs from a checkout
# with no submodules, same as the manifest gates.
#
# user/svc/a20_services_idl.h is a prerequisite, not an accident: the header is
# generated and gitignored, and test_a20idl.py compiles probes that include it.
# Without the prerequisite the gate only passed on a tree where some earlier
# target had happened to generate it, so it failed on every clean checkout --
# including CI's toolchain-gates job, which runs nothing else that would create
# it.  The literal path (not $(A20_SERVICES_IDL_HDR)) is deliberate for the same
# reason as the IDL wire rule below: this file is included before
# tools/mk/targets-native.mk defines that variable.
check-a20-tests: user/svc/a20_services_idl.h
	@$(PYTHON) -m unittest discover --top-level-directory . --start-directory tests/tools/tests --pattern 'test_*.py'
	@echo "check-a20-tests: PASS"
# DRM ioctl numbers and wire struct layouts vs the Linux UAPI.  A wrong number
# never matches the dispatch switch, so the ioctl falls through to the default
# arm and userspace sees EINVAL/ENOTTY -- which reads as a Mesa or libdrm bug
# rather than as a wrong constant in a header.  Gate it so that class of
# mistake cannot land again.  Skips where no UAPI headers are installed.
.PHONY: check-drm-abi
check-drm-abi:
	@tools/check/check_drm_abi.sh

full-host-tests: check-pt-mcs-preempt-window check-proc-wait-window \
            check-wait4-controller check-tg-leader-lifetime check-fdt-view \
            check-host-scripts $(HOST_TESTS_BIN)
	@set -e; for t in $(HOST_TESTS_BIN); do echo "== $$t =="; "$$t"; done
	@echo "full-host-tests: PASS"

# The harnesses in HOST_TESTS_SCRIPTED are not built by the pattern rule; run
# their driver scripts so being outside HOST_TESTS_BIN does not mean being
# outside the gate.
check-host-scripts:
	@tests/tools/run-host-scripts.sh

$(TMPDIR)/a20-host-%: tests/tools/tests/%.c
	$(HOST_CC) $(HOST_CFLAGS) -Ikernel/include -Ikernel $< -o $@

# The IDL wire tests need the Native SDK type header, which the generic rule's
# -Ikernel/include -Ikernel does not reach, and a generated IDL header.  The
# literal user/svc/a20_services_idl.h (not $(A20_SERVICES_IDL_HDR)) is
# deliberate: this file is included before tools/mk/targets-native.mk defines it.
# HOST_TESTS_SRC is a $(wildcard tests/tools/tests/*.c), so both binaries below are
# already in HOST_TESTS_BIN and `make full-host-tests` runs them; the explicit rules
# exist only to override the pattern rule's include path and to generate the
# mixed-width header first.
#
# test_a20_idl_wire pins the v1 bytes (the shipped header).
# test_a20_idl_mixed compiles a header generated from a synthetic IDL whose
# message is NOT packed on any target, which is the only way to catch a codec
# that quietly defers to host struct layout -- and, before this existed, the
# only way to notice a u8 field that emitted non-C.  tests/tools/tests/idl_mixed.idl
# has a .idl suffix so the wildcard above does not try to compile it as a test.
$(TMPDIR)/a20idl_mixed.h: tests/tools/tests/idl_mixed.idl tools/a20idl.py
	$(PYTHON) tools/a20idl.py tests/tools/tests/idl_mixed.idl $@

$(TMPDIR)/a20-host-test_a20_idl_wire: tests/tools/tests/test_a20_idl_wire.c user/svc/a20_services_idl.h user/svc/a20_services.idl tools/a20idl.py
	$(HOST_CC) $(HOST_CFLAGS) -Iuser/liba20rt -Iuser/svc $< -o $@

$(TMPDIR)/a20-host-test_a20_idl_mixed: tests/tools/tests/test_a20_idl_mixed.c $(TMPDIR)/a20idl_mixed.h
	$(HOST_CC) $(HOST_CFLAGS) -Iuser/liba20rt -I$(TMPDIR) $< -o $@

# The flat-space policy is Rust, so this harness links the Rust object; the C
# file provides only the bridges.  During the takeover the same harness was also
# compiled against the C implementation and both sides passed
# (tests/tools/host-tests/test-flat-policy-host.sh, .kernel-build/evidence/fl-slice-evidence.txt).
$(TMPDIR)/a20-host-test_flat_user: tests/tools/tests/test_flat_user.c kernel/mm/flat_user.c tests/tools/tests/flat_user_shim.h kernel/mm/flat_policy.rs
	rustc --edition=2021 --crate-type lib --emit=obj --target x86_64-unknown-linux-gnu \
		-C panic=abort -C opt-level=1 kernel/mm/flat_policy.rs -o $(TMPDIR)/flat_policy_host.o
	$(HOST_CC) $(HOST_CFLAGS) -pthread -DA20_FLAT_HOST_TEST -Ikernel/include \
		-include tests/tools/tests/flat_user_shim.h $(filter %.c,$^) $(TMPDIR)/flat_policy_host.o -o $@

$(TMPDIR)/a20-host-test_native_runtime: tests/tools/tests/test_native_runtime.c kernel/core/runtime.c kernel/abi/native/sys_runtime.c tests/tools/tests/native_runtime_shim.h tests/tools/tests/native_task_object_shim.h
	$(HOST_CC) $(HOST_CFLAGS) -pthread -Ikernel/include -Ikernel \
		-include tests/tools/tests/native_runtime_shim.h $(filter %.c,$^) -o $@

$(TMPDIR)/a20-host-test_native_task_object: tests/tools/tests/test_native_task_object.c kernel/proc/task_object.c kernel/proc/pid.c kernel/ipc/a20_object.c tests/tools/tests/native_task_object_shim.h
	$(HOST_CC) $(HOST_CFLAGS) -pthread -Ikernel/include -Ikernel \
		-include tests/tools/tests/native_task_object_shim.h $(filter %.c,$^) -o $@

$(TMPDIR)/a20-host-test_native_spawn_admission: tests/tools/tests/test_native_spawn_admission.c kernel/abi/native/sys_spawn_flat.c tests/tools/tests/native_spawn_shim.h
	$(HOST_CC) $(HOST_CFLAGS) -DCONFIG_NATIVE_FLAT_FILES -Ikernel/include -Ikernel/abi/native \
		-include tests/tools/tests/native_spawn_shim.h $(filter %.c,$^) -o $@

$(TMPDIR)/a20-host-test_native_thread_admission: tests/tools/tests/test_native_thread_admission.c kernel/abi/native/sys_thread_create.c tests/tools/tests/native_thread_shim.h
	$(HOST_CC) $(HOST_CFLAGS) -Ikernel/include -Ikernel/abi/native \
		-include tests/tools/tests/native_thread_shim.h $(filter %.c,$^) -o $@

# The MCU protocol harness uses architecture type definitions but executes
# no target assembly. The generic host rule lacks this include directory.
$(TMPDIR)/a20-host-test_clx_fragment $(TMPDIR)/a20-host-test_mcu_leaf $(TMPDIR)/a20-host-test_clx_uart_pair $(TMPDIR)/a20-host-test_clx_oneway $(TMPDIR)/a20-host-test_clx_fuzz: $(TMPDIR)/a20-host-%: tests/tools/tests/%.c
	$(HOST_CC) $(HOST_CFLAGS) -Ikernel/arch/riscv64/include \
		-Ikernel/include -Ikernel $< -o $@

$(TMPDIR)/a20-host-test_clx_oneway: tests/tools/tests/test_clx_uart_pair.c kernel/mcu/leaf.c kernel/cluster/uart.c

.PHONY: check-cluster-unit check-cluster-udp check-cluster-loopback check-cluster-reliable
check-cluster-unit:
	@$(PYTHON) tests/tools/cluster/check-cluster-unit.py

check-cluster-udp:
	@$(PYTHON) tests/tools/cluster/check-cluster-udp.py

check-cluster-loopback:
	@$(PYTHON) tests/tools/cluster/check-cluster-loopback.py

# Exercise the actual vendored lwIP heap and pbuf code under host threads. The
# host ports supply architecture types, CPU identity and lock shims; allocator and
# reference-count algorithms come from the kernel's lwIP sources.
$(TMPDIR)/a20-host-test_lwip_allocator_concurrency \
$(TMPDIR)/a20-host-test_lwip_allocator_single_lane: \
        tests/tools/tests/test_lwip_allocator_concurrency.c \
        kernel/net/backends/native/protocol/src/core/mem.c \
        kernel/net/backends/native/protocol/src/core/memp.c \
        kernel/net/backends/native/protocol/src/core/pbuf.c \
        kernel/net/backends/lwip/lwip_compat.c \
        kernel/net/backends/lwip/port/arch/heap.h \
        tests/tools/tests/lwip_host_port/core/lock.h \
        tests/tools/tests/lwip_host_port/arch/cc.h \
        tests/tools/tests/lwip_host_port/lwipopts.h \
        tests/tools/tests/net_lane_host_port/core/cpu.h
	$(HOST_CC) $(HOST_CFLAGS) -pthread -ffunction-sections -fdata-sections \
	  -DCONFIG_X86_64 -DCONFIG_NR_CPUS=9 \
	  -DCONFIG_NET_LANES=$(if $(findstring single_lane,$@),1,4) \
	  -Itests/tools/tests/lwip_host_port \
	  -Itests/tools/tests/net_lane_host_port \
	  -Ikernel/net/backends/native/protocol/src/include -Ikernel/include -Ikernel \
	  $(filter %.c,$^) -Wl,--gc-sections -o $@

# Compile the real lane queue implementation, with only CPU identity shimmed.
$(TMPDIR)/a20-host-test_net_lane_concurrency: tests/tools/tests/test_net_lane_concurrency.c \
        kernel/net/backends/lwip/net_lane.c kernel/include/net/net_lane.h kernel/include/net/profile.h
	$(HOST_CC) $(HOST_CFLAGS) -pthread -DCONFIG_NET_LANES=4 -DCONFIG_NR_CPUS=4 \
	  -Itests/tools/tests/net_lane_host_port -Ikernel/include -Ikernel \
	  tests/tools/tests/test_net_lane_concurrency.c kernel/net/backends/lwip/net_lane.c -o $@

# Exercise the real spin_lock_at() inline body.  The host exchange seam injects
# a simulated IRQ at lock acquisition and verifies that preemption was already
# disabled, while the contention seam verifies failed waiters remain switchable.
$(TMPDIR)/a20-host-test_spinlock_preempt_window: \
        tests/tools/tests/test_spinlock_preempt_window.c \
        kernel/core/preempt.c \
        kernel/include/core/lock.h \
        tests/tools/tests/lock_host_port/core/types.h \
        tests/tools/tests/lock_host_port/core/consts.h \
        tests/tools/tests/lock_host_port/core/defs.h \
        tests/tools/tests/lock_host_port/core/klog.h \
        tests/tools/tests/lock_host_port/core/cpu.h \
        tests/tools/tests/lock_host_port/core/timer.h \
        tests/tools/tests/lock_host_port/core/preempt.h
	$(HOST_CC) $(HOST_CFLAGS) -DCONFIG_KERNEL_PREEMPT=1 \
	  -Itests/tools/tests/lock_host_port -Ikernel/include \
	  tests/tools/tests/test_spinlock_preempt_window.c -o $@

# Extract and execute the production PT MCS lock bodies with a deterministic
# CPU-migration seam.  The negative control removes mcs_lock's pin and must
# trip the production non-LIFO guard on unlock.
check-pt-mcs-preempt-window:
	$(PYTHON) tests/tools/tests/test_pt_mcs_preempt_window.py

# Extract and run proc_wait4 with deterministic child-exit timing seams.  This
# guards both wait registration lost-wakeup and zombie-leader/live-thread
# semantics without booting a guest.
check-proc-wait-window:
	$(PYTHON) tests/tools/tests/test_wait_registration_window.py

# Run the wait4 decision scenario table (matching, reap/report classification,
# status encoding, transaction order) against the production Rust controller
# linked into the extracted C adapter.
check-wait4-controller:
	$(PYTHON) tests/tools/tests/test_wait4_host.py

# Prove the task-group leader remains alive while linked members can still
# update its embedded tg_next chain, using the production link/unlink bodies.
check-tg-leader-lifetime:
	$(PYTHON) tests/tools/tests/test_tg_leader_lifetime.py

# Minimal ISO9660 test image for the isofs driver (no mkisofs/xorriso needed).
$(ISOFS_IMG): tools/fs/mkisofs_test.c
	@mkdir -p $(BUILD_DIR) $(TMPDIR)
	$(HOST_CC) $(HOST_CFLAGS) $< -o $(TMPDIR)/a20-mkisofs
	$(TMPDIR)/a20-mkisofs $@

check-abi-boundary:
	@$(PYTHON) tools/xlator/gen_linux_syscall_coverage.py --check

# ----------------------------------------------------------------
# `make check` -- the fast host-side test tier
# ----------------------------------------------------------------
# Local aggregate of host checks; CI exposes its chosen gates as named steps.
# Keeping the list in one variable (rather than as bare prerequisites) is what
# lets the recipe below report per-gate results and let `make help` print the
# same local list. The CI tier and its dependencies are documented in
# docs/zh/packaging/ci.md.
#
# This tier does not boot QEMU. The kept behavioral harnesses also compile
# cross-ABI probes, requiring the documented Rust targets/rust-src and RISC-V
# bare-metal tools; a checkout alone does not supply these dependencies.
INTEGRATION_HOST_GATES := \
    check-manifests \
    check-a20-tests \
    check-smoke-cases \
    full-host-tests \
    check-cluster-unit \
    check-cluster-fuzz \
    check-cluster-wakeup \
    check-slab-cpu-window \
    check-virtio-net-completion \
    check-drm-abi \
    check-abi-boundary \
    test-nat-rewrite \
    test-signal-core \
    test-ckpt-image

# Recurse per gate instead of listing them as prerequisites.  A single make
# would run them in parallel under -j and stop at the first failure; one
# $(MAKE) per gate keeps the jobserver honest (so `make -j check` does not
# oversubscribe), keeps the order deterministic, and lets every gate run so a
# single `make check` reports *all* the drift in the tree rather than the first
# symptom of it.
.PHONY: check-integration-host
check-integration-host:
	@failed=''; \
	for gate in $(INTEGRATION_HOST_GATES); do \
	  printf '\n=== %s ===\n' "$$gate"; \
	  $(MAKE) --no-print-directory $$gate || failed="$$failed $$gate"; \
	done; \
	printf '\n'; \
	if [ -n "$$failed" ]; then \
	  echo "check-integration-host: FAIL --$$failed"; \
	  echo "  ($(words $(INTEGRATION_HOST_GATES)) local host gates run; see docs/zh/packaging/ci.md)"; \
	  exit 1; \
	fi; \
	echo "check-integration-host: PASS -- all $(words $(INTEGRATION_HOST_GATES)) host-side gates green"

# ----------------------------------------------------------------
# NAT rewrite host tests
# ----------------------------------------------------------------
# The SNAT/MASQUERADE half of netfilter has no end-to-end gate and cannot have
# one on QEMU's user-mode network: there is no peer behind the guest's own NAT to
# send a reply.  So the address rewrite, the port rewrite and the reply-direction
# match are asserted here, on the host, against the shipped C reference or the
# selected Rust implementation through its production C ABI shim. In `make
# check` because it takes about a second and needs no target runtime.
.PHONY: test-ckpt-image
test-ckpt-image:
	@sh tests/tools/host-tests/test-ckpt-image-host.sh
	@echo "test-ckpt-image: PASS"

.PHONY: test-nat-rewrite
test-nat-rewrite:
	@sh tests/tools/host-tests/test-nat-rewrite-host.sh $(NETFILTER_REWRITE_IMPL)
	@echo "test-nat-rewrite ($(NETFILTER_REWRITE_IMPL)): PASS"

# ----------------------------------------------------------------
# Signal decision-core host tests
# ----------------------------------------------------------------
# The signal core is pure decision logic, so its Rust unit/oracle vectors and
# the C<->Rust differential sweep run on the host in about a second and need no
# target runtime. Also re-runs the frozen Python/C oracle models.
.PHONY: test-signal-core
test-signal-core:
	@sh tests/tools/host-tests/test-signal-core-host.sh
	@echo "test-signal-core: PASS"

check-cluster-reliable:
	$(PYTHON) tests/tools/cluster/check-cluster-udp.py --faults --restart --log-dir .kernel-build/cluster/reliable

.PHONY: check-cluster-send check-cluster-smp
check-cluster-smp:
	NR_CPUS=2 $(PYTHON) tests/tools/cluster/check-cluster-udp.py --send --faults --random-loss 0.1 --profile 3 --timeout 240 --log-dir .kernel-build/cluster/send-smp2

check-cluster-send:
	$(PYTHON) tests/tools/cluster/check-cluster-udp.py --send --faults --random-loss 0.1 --profile 3 --timeout 240 --log-dir .kernel-build/cluster/send-server
	$(PYTHON) tests/tools/cluster/check-cluster-udp.py --send --routed --faults --profile 3 --peer-profile 2 --timeout 180 --log-dir .kernel-build/cluster/send-routed-mixed
	$(PYTHON) tests/tools/cluster/check-cluster-gateway.py --send --timeout 180

.PHONY: check-cluster-mesh
check-cluster-mesh:
	$(PYTHON) tests/tools/cluster/check-cluster-mesh.py

.PHONY: check-cluster-fuzz
check-cluster-fuzz:
	$(PYTHON) tests/tools/cluster/check-cluster-fuzz.py

.PHONY: check-cluster-fuzz-smoke check-cluster-performance
check-cluster-fuzz-smoke:
	$(PYTHON) tests/tools/cluster/check-cluster-fuzz.py --seconds 300

check-cluster-performance:
	$(PYTHON) tests/tools/cluster/check-cluster-performance.py

.PHONY: check-cluster-load
check-cluster-load:
	$(PYTHON) tests/tools/cluster/check-cluster-load.py

.PHONY: check-virtio-net-completion
check-virtio-net-completion:
	$(PYTHON) tests/tools/net/check-virtio-net-completion.py

.PHONY: check-cluster-wakeup
check-cluster-wakeup:
	$(PYTHON) tests/tools/cluster/check-cluster-wakeup.py

.PHONY: check-slab-cpu-window
check-slab-cpu-window:
	$(PYTHON) tests/tools/mm/check-slab-cpu-window.py

.PHONY: check-cluster-uart
check-cluster-uart:
	$(PYTHON) tests/tools/cluster/check-cluster-uart.py

.PHONY: check-cluster-gateway
check-cluster-gateway:
	$(PYTHON) tests/tools/cluster/check-cluster-gateway.py

.PHONY: demo-wordcount
demo-wordcount:
	$(PYTHON) tests/tools/cluster/check-cluster-wordcount.py
	$(PYTHON) tests/tools/cluster/check-cluster-wordcount.py --mixed

.PHONY: check-cluster-hardening
check-cluster-hardening:
	$(PYTHON) tests/tools/cluster/check-cluster-udp.py --faults --restart --stress --random-loss 0.1 --corrupt --timeout 420 --log-dir .kernel-build/cluster/random-loss1000
	$(PYTHON) tests/tools/cluster/check-cluster-udp.py --faults --restart --random-delay --corrupt --hello-flood --timeout 240 --log-dir .kernel-build/cluster/delay-crc-flood
	$(PYTHON) tests/tools/cluster/check-cluster-udp.py --faults --partition --slow-consumer --timeout 150 --log-dir .kernel-build/cluster/partition-slow

.PHONY: check-cluster-instance
check-cluster-instance:
	$(PYTHON) tests/tools/cluster/check-cluster-instance.py

.PHONY: check-cluster-objects
check-cluster-objects:
	$(PYTHON) tests/tools/cluster/check-cluster-objects.py

.PHONY: check-cluster-apps
check-cluster-apps:
	$(PYTHON) tests/tools/cluster/check-cluster-apps.py
