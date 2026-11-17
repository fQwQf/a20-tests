SMOKE_TIMEOUT ?= 20s
# The DNAT gate boots a guest, waits for it to install a NAT rule, and then
# needs the host-side probe's own retry window on top, so it needs more than
# the single-shot serial gates use.
SMOKE_TIMEOUT_NAT ?= 90s
# TCG boot can take longer than two seconds after a full image rebuild.  Wait
# until the interactive mksh has had time to print its prompt before injecting
# smoke commands; PASS markers and clean poweroff still decide the result.
SMOKE_INPUT_DELAY ?= 8
# A 4-core TCG run plus net_stress_test's 4 concurrent x 4 MiB transfers is
# much slower than the single-core defaults, so it needs its own budget.
SMOKE_TIMEOUT_SMP ?= 180s
# The ext4 journal gate runs eight TCG boots and four host fsck passes, so it
# needs far longer than a single smoke boot and a longer settle time than the
# interactive-shell default.
SMOKE_TIMEOUT_EXT4 ?= 180
SMOKE_INPUT_DELAY_EXT4 ?= 22
# The AHCI gate boots x86_64 with an extra controller behind the root bus and
# runs the fsync test against it, so it needs both a later shell injection
# point (two HBAs are probed before the shell prompt) and a longer budget than
# a single-device boot.
SMOKE_TIMEOUT_AHCI ?= 120s
SMOKE_INPUT_DELAY_AHCI ?= 20
# The e1000 gate boots x86_64, injects a listener, and then needs the host-side
# probe's own retry window on top (the guest must have booted and opened the port
# before a connection can land).  It also probes a second PCI function behind the
# root bus before the shell prompt appears, so its injection point is later than
# the single-device default for the same reason AHCI's is.
SMOKE_TIMEOUT_E1000 ?= 120s
SMOKE_INPUT_DELAY_E1000 ?= 20
# Same shape as the e1000 gate and the same reason for each value: the rtl8139
# probe's own retry window sits on top of the guest's boot time, and the guest
# needs to enumerate a PCI function, ring programming and a listener open
# before the forwarded connection can land.
SMOKE_TIMEOUT_RTL8139 ?= 120s
SMOKE_INPUT_DELAY_RTL8139 ?= 20
# virtio-console: the host probe first waits for the guest to publish
# "VPORT_TEST: READY" (boot, DriverStore activation of virtio-console.a20drv,
# /dev/vport0 open), then holds its own 90 s window for the echo.
SMOKE_TIMEOUT_VPORT ?= 150s
SMOKE_INPUT_DELAY_VPORT ?= 20
SMOKE_LOG_DIR ?= .kernel-build/smoke
STEP35_TIMEOUT ?= 300s
STEP35_LOG_DIR ?= .kernel-build/smoke/step35
