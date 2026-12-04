#!/usr/bin/env python3
"""Linux reference probe for the stage-0 dual-ABI open/dup/poll/epoll matrix.

The output is one JSON object per case.  Guest A20OS observations are paired
by case name in tests/tools/host-tests/stage0_diff.py; this file deliberately
does not assume A20OS behavior.
"""
from __future__ import annotations

import errno
import json
import os
import resource
import select
import tempfile

O_PATH = getattr(os, "O_PATH", 0o10000000)


def emit(case: str, result: str, expected: str, ok: bool) -> dict:
    row = {"case": case, "linux": result, "expected": expected,
           "ok": bool(ok)}
    print(json.dumps(row, sort_keys=True))
    return row


def errname(exc: OSError) -> str:
    return errno.errorcode.get(exc.errno, f"errno={exc.errno}")


def main() -> int:
    rows: list[dict] = []
    td = tempfile.TemporaryDirectory(prefix="a20-stage0-")
    root = td.name
    try:
        target = os.path.join(root, "target")
        with open(target, "wb") as f:
            f.write(b"abcdef")

        try:
            os.open(target, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o644)
            rows.append(emit("open_excl_existing", "success", "EEXIST", False))
        except OSError as exc:
            rows.append(emit("open_excl_existing", errname(exc), "EEXIST",
                             exc.errno == errno.EEXIST))

        fd = os.open(target, os.O_WRONLY | os.O_TRUNC)
        os.close(fd)
        size = os.stat(target).st_size
        rows.append(emit("open_trunc", f"size={size}", "size=0", size == 0))

        dirfd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            rel = os.open("relative", os.O_CREAT | os.O_RDWR, 0o644,
                          dir_fd=dirfd)
            os.close(rel)
            rows.append(emit("open_relative_dir", "success", "success", True))
        except OSError as exc:
            rows.append(emit("open_relative_dir", errname(exc), "success",
                             False))
        finally:
            os.close(dirfd)

        if O_PATH:
            fd = os.open(target, O_PATH)
            try:
                os.fstat(fd)
                fstat_ok = True
            except OSError:
                fstat_ok = False
            try:
                os.read(fd, 1)
                read_err = "success"
            except OSError as exc:
                read_err = errname(exc)
            os.close(fd)
            rows.append(emit("open_path",
                             f"fstat={'ok' if fstat_ok else 'fail'}"
                             f";read={read_err}",
                             "fstat=ok;read=EBADF",
                             fstat_ok and read_err == "EBADF"))
        else:
            rows.append(emit("open_path", "unsupported", "fstat=ok;read=EBADF",
                             False))

        fd = os.open(target, os.O_RDWR | os.O_TRUNC)
        os.write(fd, b"abcdef")
        os.lseek(fd, 0, os.SEEK_SET)
        dupfd = os.dup(fd)
        os.lseek(dupfd, 3, os.SEEK_SET)
        pos = os.lseek(fd, 0, os.SEEK_CUR)
        os.close(dupfd)
        os.close(fd)
        rows.append(emit("dup_shared_offset", f"offset={pos}", "offset=3",
                         pos == 3))

        rfd, wfd = os.pipe()
        p = select.poll()
        p.register(rfd, select.POLLIN)
        empty = p.poll(0)
        os.write(wfd, b"x")
        ready = p.poll(0)
        os.close(rfd)
        os.close(wfd)
        rows.append(emit("poll_timeout_zero",
                         f"empty={len(empty)};ready={len(ready)}",
                         "empty=0;ready=1", len(empty) == 0 and len(ready) == 1))

        rfd, wfd = os.pipe()
        ep = select.epoll()
        ep.register(rfd, select.EPOLLIN)
        os.write(wfd, b"x")
        one = ep.poll(0)
        two = ep.poll(0)
        ep.close()
        os.close(rfd)
        os.close(wfd)
        rows.append(emit("epoll_lt",
                         f"first={len(one)};second={len(two)}",
                         "first=1;second=1", len(one) == 1 and len(two) == 1))

        rfd, wfd = os.pipe()
        ep = select.epoll()
        ep.register(rfd, select.EPOLLIN | select.EPOLLET)
        os.write(wfd, b"x")
        first = ep.poll(0)
        os.read(rfd, 1)
        drained = ep.poll(0)
        os.write(wfd, b"y")
        second = ep.poll(0)
        ep.close()
        os.close(rfd)
        os.close(wfd)
        rows.append(emit("epoll_et",
                         f"first={len(first)};drained={len(drained)}"
                         f";second={len(second)}",
                         "first=1;drained=0;second=1",
                         len(first) == 1 and len(drained) == 0 and
                         len(second) == 1))

        rfd, wfd = os.pipe()
        ep = select.epoll()
        ep.register(rfd, select.EPOLLIN | select.EPOLLONESHOT)
        os.write(wfd, b"x")
        first = ep.poll(0)
        second = ep.poll(0)
        ep.modify(rfd, select.EPOLLIN | select.EPOLLONESHOT)
        third = ep.poll(0)
        ep.close()
        os.close(rfd)
        os.close(wfd)
        rows.append(emit("epoll_oneshot",
                         f"first={len(first)};second={len(second)}"
                         f";rearmed={len(third)}",
                         "first=1;second=0;rearmed=1",
                         len(first) == 1 and len(second) == 0 and
                         len(third) == 1))

        rfd, wfd = os.pipe()
        alias = os.dup(rfd)
        ep = select.epoll()
        ep.register(rfd, select.EPOLLIN)
        ep.register(alias, select.EPOLLIN)
        os.write(wfd, b"x")
        events = ep.poll(0)
        count = len(events)
        ep.close()
        os.close(alias)
        os.close(rfd)
        os.close(wfd)
        rows.append(emit("epoll_dup_alias", f"events={count}", "events=2",
                         count == 2))

        side = os.path.join(root, "emfile-side-effect")
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (3, hard))
            try:
                os.open(side, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o644)
                emfile = "success"
            except OSError as exc:
                emfile = errname(exc)
        finally:
            resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
        exists = os.path.exists(side)
        rows.append(emit("emfile_no_create",
                         f"open={emfile};exists={int(exists)}",
                         "open=EMFILE;exists=0",
                         emfile == "EMFILE" and not exists))
    finally:
        td.cleanup()
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
