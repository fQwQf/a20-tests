#!/bin/sh
# procfs node table + content plan: Rust unit tests + C/Rust differential.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../../.." && pwd)
out=${EVIDENCE_DIR:?set EVIDENCE_DIR to a persistent, private output directory}
RUST_RV32_TARGET=${RUST_RV32_TARGET:-$root/tools/riscv32imafdc-a20.json}
case ${BOOT_REPORT_SUPPORT:-0} in
    0) report_rust_flags=; report_c_flags=-DCONFIG_BOOT_REPORT=0 ;;
    1) report_rust_flags='--cfg a20_boot_report'; report_c_flags=-DCONFIG_BOOT_REPORT=1 ;;
    *) echo 'BOOT_REPORT_SUPPORT must be 0|1' >&2; exit 2 ;;
esac
case ${DIAGNOSTICS_SUPPORT:-0} in
    0) report_c_flags="$report_c_flags -DCONFIG_A20_DIAG_BOOT=0 -DCONFIG_A20_TRACE=0" ;;
    1) report_rust_flags="$report_rust_flags --cfg a20_porting_report --cfg a20_trace"
       report_c_flags="$report_c_flags -DCONFIG_A20_DIAG_BOOT=1 -DCONFIG_A20_TRACE=1" ;;
    *) exit 2 ;;
esac
mkdir -p "$out"
cd "$root"
sha256sum kernel/fs/procfs/procfs_node_state.rs kernel/include/fs/procfs_node_state.h \
    tests/tools/tests/procfs_node_state_host.c tests/tools/host-tests/test-procfs-node-state-host.sh \
    > "$out/source.sha256"

rustc $report_rust_flags --edition=2021 --test kernel/fs/procfs/procfs_node_state.rs \
    -o "$out/procfs-node-state-tests" > "$out/rust-test.log" 2>&1
"$out/procfs-node-state-tests" >> "$out/rust-test.log" 2>&1

{
    printf '#![no_std]\n#![allow(dead_code)]\n'
    printf 'extern "C" { fn abort() -> !; }\n'
    printf '#[panic_handler]\n'
    printf 'fn panic(_: &core::panic::PanicInfo) -> ! { unsafe { abort() } }\n'
    sed -e '1,/^#!\[cfg_attr(not(test), no_std)\]$/d' kernel/fs/procfs/procfs_node_state.rs
} > "$out/procfs-node-state-host-lib.rs"
rustc $report_rust_flags --edition=2021 --crate-name a20_procfs_node_state --crate-type staticlib \
    -C panic=abort -C opt-level=3 "$out/procfs-node-state-host-lib.rs" \
    -o "$out/liba20_procfs_node_state.a"
printf 'void rust_eh_personality(void) {}\n' > "$out/host-stub.c"

for target in ${RUST_TEST_TARGETS:-riscv64imac-unknown-none-elf riscv32imafc-unknown-none-elf x86_64-unknown-none aarch64-unknown-none}; do
    case "$target" in
        riscv32*) [ -n "${RUST_RV32_TARGET:-}" ] || continue ;;
    esac
    rustc $report_rust_flags --edition=2021 --crate-name a20_procfs_node_state -C panic=abort \
        --crate-type lib --emit=obj --target "$target" \
        kernel/fs/procfs/procfs_node_state.rs -o "$out/procfs-node-state-$target.o"
done

cc $report_c_flags -std=gnu11 -O2 -Wall -Wextra -Werror \
    -Wno-format-truncation -Wno-stringop-truncation \
    -Ikernel/include -Ikernel \
    tests/tools/tests/procfs_node_state_host.c "$out/host-stub.c" \
    "$out/liba20_procfs_node_state.a" -o "$out/procfs-node-state-c-rust"
"$out/procfs-node-state-c-rust" 200000 > "$out/differential.log" 2>&1 || {
    cat "$out/differential.log" >&2
    exit 1
}
cat "$out/differential.log"

sha256sum "$out/procfs-node-state-tests" "$out/liba20_procfs_node_state.a" \
    "$out/procfs-node-state-c-rust" > "$out/output.sha256"
echo 'procfs node state Rust host tests + C->Rust differential PASS'
