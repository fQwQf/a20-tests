#!/usr/bin/env python3
"""Replayable stage-0 Linux/A20OS differential record.

Runs the host Linux reference probe, then checks the corresponding A20OS
observations in existing guest smoke logs.  It does not launch QEMU; the
smoke commands are printed so the two sides can be replayed independently.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PROBE = Path(__file__).with_name("stage0_linux_probe.py")

# Host probe case -> guest log and marker.  Markers are emitted by the
# existing guest suites, not added by this script.
GUEST = {
    "open_excl_existing": ("native-ipc-riscv64.log", "[OPEN-EXCL] PASS"),
    "open_trunc": ("native-ipc-riscv64.log", "[OPEN-TRUNC] PASS"),
    "open_relative_dir": ("native-ipc-riscv64.log", "[OPEN-RELDIR] PASS"),
    "open_path": ("native-ipc-riscv64.log", "[OPEN-PATH] PASS"),
    "emfile_no_create": ("native-ipc-riscv64.log", "[EMFILE-SIDEEFFECT] PASS"),
    "dup_shared_offset": ("native-ipc-riscv64.log", "[SHARE-FORK] PASS"),
    "poll_timeout_zero": ("poll-edge-riscv64.log", "POLL_EDGE: poll_timeouts ok"),
    "epoll_lt": ("poll-edge-riscv64.log", "POLL_EDGE: epoll_et_lt ok"),
    "epoll_et": ("poll-edge-riscv64.log", "POLL_EDGE: epoll_et_lt ok"),
    "epoll_oneshot": ("poll-edge-riscv64.log", "POLL_EDGE: epoll_oneshot ok"),
    "epoll_dup_alias": ("poll-edge-riscv64.log", "POLL_EDGE: epoll_dup ok"),
}

NATIVE = [
    ("native_bad_handle_after_close", "native-futex-riscv64.log",
     "NATIVE_FILES: PASS bytes=2048 fnv=60f4edc5",
     "fixture checks BAD_HANDLE after close"),
    ("native_stat_only_read", "native-futex-riscv64.log",
     "NATIVE_FILES: PASS bytes=2048 fnv=60f4edc5",
     "fixture checks ACCESS for STAT-only handle"),
    ("native_missing_path", "native-futex-riscv64.log",
     "NATIVE_FILES: PASS bytes=2048 fnv=60f4edc5",
     "fixture checks NOT_FOUND for missing path"),
    ("native_queue_full", "native-ipc-riscv64.log",
     "[RES-QUEUE] PASS delivered=2 dropped=1",
     "2 delivered, 1 dropped, waiter woken"),
    ("native_user_copy_fault", "native-ipc-riscv64.log",
     "NATIVE_IPC: recv-txn partial-copy PASS",
     "post-dequeue usercopy rollback"),
    ("native_cancel_destroy", "native-ipc-riscv64.log",
     "[WAIT-DESTROY] PASS",
     "weak watch removed on target destruction"),
    ("native_watch_update_alias", "native-ipc-riscv64.log",
     "[DUAL-ABI-WAIT] PASS",
     "alias watch update delivers the last registration"),
    ("native_cancel", "native-ipc-riscv64.log",
     "[WAIT-CANCEL-RACE] PASS",
     "cancel and notify callback race completes"),
    ("native_queued_events", "native-ipc-riscv64.log",
     "[RES-QUEUE] PASS delivered=2 dropped=1",
     "already queued events delivered before overflow"),
]


def read_logs(logdir: Path) -> dict[str, str]:
    logs = {}
    for name in {name for name, _ in GUEST.values()} | {
            name for _, name, _, _ in NATIVE}:
        path = logdir / name
        logs[name] = path.read_text(errors="replace") if path.is_file() else ""
    return logs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", default=str(ROOT / ".kernel-build/smoke"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    host = subprocess.run([sys.executable, "-I", str(PROBE)],
                          check=False, text=True, capture_output=True)
    if host.returncode != 0:
        print(host.stderr, file=sys.stderr)
        return host.returncode
    host_rows = [json.loads(line) for line in host.stdout.splitlines()
                 if line.strip()]
    logs = read_logs(Path(args.logs))
    rows = []
    for row in host_rows:
        name = row["case"]
        log, marker = GUEST[name]
        guest_ok = marker in logs.get(log, "")
        rows.append({"case": name, "kind": "linux",
                     "host": row["linux"], "guest_log": log,
                     "guest_marker": marker, "guest_ok": guest_ok})
    for name, log, marker, detail in NATIVE:
        rows.append({"case": name, "kind": "native", "host": "n/a",
                     "guest_log": log, "guest_marker": marker,
                     "guest_ok": marker in logs.get(log, ""),
                     "detail": detail})

    if args.json:
        print(json.dumps(rows, indent=2, sort_keys=True))
    else:
        print("case\tkind\thost_linux\tguest_marker\tresult\tdetail")
        for row in rows:
            print("\t".join([
                row["case"], row["kind"], row["host"],
                f"{row['guest_log']}: {row['guest_marker']}",
                "PASS" if row["guest_ok"] else "MISSING",
                row.get("detail", ""),
            ]))
    print("\nreplay host: python3 -I tests/tools/host-tests/stage0_linux_probe.py")
    print("replay guest: python3 tests/tools/smoke.py smoke-native-ipc")
    print("replay guest: python3 tests/tools/smoke.py smoke-poll-edge")
    print("replay guest: python3 tests/tools/smoke.py smoke-native-handle")
    print("replay guest: python3 tests/tools/smoke.py smoke-native-futex")
    return 0 if all(row["guest_ok"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
