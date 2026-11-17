#!/usr/bin/env python3
"""Validate diskless RAMFS shell commands on QEMU; this does not emulate a physical board."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import argparse
import contextlib
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str((_a20_suite_tools.parent.parent / "tools") / "cli"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from a20_resource import Policy, Requirement, gate

MARKERS = ("A20_EXEC_ONE", "A20_EXEC_TWO", "A20_UNAME_OK", "A20_SLEEP_OK",
           "A20_SUBSHELL_OK", "A20_FILE_CONTENT", "A20_FILES_OK", "A20_SYNC_OK")
BUSYBOX_MARKERS = ("A20_BUSYBOX_LINKS", "A20_BUSYBOX_PIPE", "A20_BUSYBOX_LOOP", "A20_BUSYBOX_RESPAWN")


def has_prompt(output):
    return re.search(rb"(?:^|[\r\n])# ", output) is not None


def commands(shutdown, fpu=False, stress_forks=0, timers=False, busybox=False, fp_signals=False):
    script = (
        "/bin/echo A20_EXEC_ONE", "/bin/echo A20_EXEC_TWO",
        "/bin/uname -s > /tmp/a20-uname && test -s /tmp/a20-uname && echo A20_UNAME_OK",
        "/bin/sleep 1 && echo A20_SLEEP_OK", "(echo A20_SUBSHELL_OK)",
        "/bin/mkdir /tmp/a20-shell && /bin/echo A20_FILE_CONTENT > /tmp/a20-shell/original "
        "&& /bin/cp /tmp/a20-shell/original /tmp/a20-shell/copy "
        "&& /bin/cat /tmp/a20-shell/copy "
        "&& /bin/rm /tmp/a20-shell/original /tmp/a20-shell/copy "
        "&& test ! -e /tmp/a20-shell/copy && echo A20_FILES_OK",
        "/bin/sync && echo A20_SYNC_OK", "/bin/" + shutdown,
    )
    # Split every marker with shell quoting on the serial wire. Even wrapped
    # command echoes cannot supply an intact marker to the output oracle.
    if busybox:
        # A new prompt after exit proves PID 1 restarted the shell.
        script = script[:-1] + ("exit", "echo A20_BUSYBOX_RESPAWN", script[-1])
        script = (
            'test -L /bin/init && test -L /bin/sh && test -L /bin/cp '
            '&& test ! -e /bin/mksh && echo A20_BUSYBOX_LINKS',
            "printf 'a\\nb\\n' | grep b | wc -l | grep -q 1 && echo A20_BUSYBOX_PIPE",
            'i=0; while test "$i" -lt 8; do i=$((i+1)); done; '
            'test "$i" -eq 8 && echo A20_BUSYBOX_LOOP',
        ) + script
    for marker in MARKERS + BUSYBOX_MARKERS:
        script = tuple(line.replace(marker, marker[:4] + "'" + marker[4:] + "'")
                       for line in script)
    probes = (("/bin/fork_fpu_probe",) if fpu else ())
    if fp_signals:
        probes += ("/bin/arm_fp_signal_test",)
    if timers:
        probes += ("/bin/timer_preempt", "/bin/timer_idle")
    if stress_forks:
        probes += (f'i=0; while test "$i" -lt {stress_forks}; do '
                   '/bin/echo child > /tmp/a20-child || break; i=$((i+1)); done; '
                   f'test "$i" -eq {stress_forks} && echo A20_\'STRESS_OK\'',)
    return probes + script


def validate_output(text, status, shutdown, fpu=False, stress_forks=0, timers=False, busybox=False, fp_signals=False):
    lines = text.replace("\r", "").splitlines()
    busybox = busybox or "A20OS BusyBox RAMFS" in lines
    missing = [marker for marker in MARKERS if marker not in lines]
    if fpu and "FORK_FPU: PASS" not in lines:
        missing.append("FORK_FPU: PASS")
    if fp_signals and "ARM_FP_SIGNAL: rounds=1000 signals=1000 PASS" not in lines:
        missing.append("ARM_FP_SIGNAL: rounds=1000 signals=1000 PASS")
    if stress_forks and "A20_STRESS_OK" not in lines:
        missing.append("A20_STRESS_OK")
    if timers:
        missing += [marker for marker in ("TIMER_PREEMPT: PASS", "TIMER_IDLE: PASS") if marker not in lines]
    final = "Rebooting system." if shutdown == "reboot" else "System is going down for power-off NOW."
    shutdown_ok = final in lines
    if "[init] BusyBox user tools ready" in lines:
        shutdown_ok = "[init] shutting down" in lines
    if busybox:
        missing += [marker for marker in BUSYBOX_MARKERS if marker not in lines]
        if "A20OS BusyBox RAMFS" not in lines:
            missing.append("A20OS BusyBox RAMFS")
        shutdown_ok = "Requesting system " + shutdown in text
    errors = [word for word in ("SIGSEGV", "KERNEL PANIC", "UBSAN:", "can't fork", "FORK_FPU: FAIL", "ARM_FP_SIGNAL: FAIL") if word in text]
    if status or missing or not shutdown_ok or errors:
        raise ValueError(f"exit={status}, missing={missing}, shutdown={shutdown_ok}, errors={errors}")


from a20_qemu_image import qemu_command


def run(command, timeout, shutdown, fpu=False, stress_forks=0, timers=False, busybox=False, fp_signals=False):
    output = bytearray()
    pending = None
    prompt_start = 0
    terminal_scan = 0
    last_output = time.monotonic()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as proc:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and proc.poll() is None:
                for key, _ in selector.select(0.2):
                    chunk = os.read(key.fd, 65536)
                    if chunk:
                        output.extend(chunk)
                        last_output = time.monotonic()
                    else:
                        selector.unregister(key.fileobj)
                # BusyBox line editing asks the terminal for its cursor
                # position. Pipes are not a terminal emulator; supply the
                # response before feeding the next command, including when
                # the query is split across output chunks.
                while True:
                    query = output.find(b"\x1b[6n", terminal_scan)
                    if query < 0:
                        terminal_scan = max(terminal_scan, len(output) - 3)
                        break
                    proc.stdin.write(b"\x1b[1;3R")
                    proc.stdin.flush()
                    terminal_scan = query + 4
                if has_prompt(output[prompt_start:]) and time.monotonic() - last_output >= 0.05:
                    if pending is None:
                        selected_busybox = busybox or b"A20OS BusyBox RAMFS" in output
                        pending = commands(shutdown, fpu, stress_forks, timers, selected_busybox, fp_signals)
                    # Feed one command per prompt. A bulk write can overrun a
                    # board UART's receive queue before the shell drains it.
                    prompt_start = len(output)
                    if not pending:
                        continue
                    proc.stdin.write((pending.pop(0) + "\n").encode())
                    proc.stdin.flush()
            if proc.poll() is None:
                proc.kill()
            tail, _ = proc.communicate()
            output.extend(tail)
            return output, proc.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arch", choices=("arm32", "riscv64", "aarch64", "loongarch64", "x86_64"), required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--memory-mb", type=int, default=1024)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--shutdown", choices=("poweroff", "reboot"), default="poweroff")
    parser.add_argument("--fpu", action="store_true", help="require the optional RAMFS_FPU_TESTS probe")
    parser.add_argument("--fp-signals", action="store_true", help="require 1000 asynchronous ARM32 VFP signal round trips")
    parser.add_argument("--stress-forks", type=int, default=0, help="sequential external-command fork/wait pressure")
    parser.add_argument("--timers", action="store_true", help="require CPU-hog preemption and idle timeout probes")
    parser.add_argument("--busybox", action="store_true", help="require BusyBox init, applet links and ash scripting")
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    if not args.kernel.is_file() or args.memory_mb < 64 or args.timeout <= 0 or args.stress_forks < 0:
        parser.error("a kernel, >=64 MiB RAM and positive timeout are required")
    if args.fp_signals and args.arch != "arm32":
        parser.error("--fp-signals requires --arch arm32")
    policy = Policy.from_env()
    gate(Requirement(args.memory_mb + policy.reserve_mem_mb, 1, policy.min_disk_mb),
         policy, ROOT, wait=False, label=args.arch + " RAMFS shell")
    log = args.log or ROOT / ".kernel-build/smoke" / (args.arch + "-serial-shell.log")
    try:
        with qemu_command(args.arch, args.kernel.resolve(), args.memory_mb) as command:
            output, status = run(command, args.timeout, args.shutdown, args.fpu, args.stress_forks, args.timers, args.busybox, args.fp_signals)
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_bytes(output)
        validate_output(output.decode(errors="replace"), status, args.shutdown, args.fpu, args.stress_forks, args.timers, args.busybox, args.fp_signals)
    except (ValueError, subprocess.SubprocessError) as error:
        print(f"FAIL: {error}; log: {log}")
        return 1
    optional = ", timers" if args.timers else ""
    print(f"PASS: {args.arch} {args.memory_mb} MiB RAMFS commands, files{optional}, {args.shutdown}; log: {log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
