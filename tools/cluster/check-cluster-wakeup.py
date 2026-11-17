#!/usr/bin/env python3
"""Execute production RX enqueue/wait code at each wake/park race boundary."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


def main():
    root = Path(__file__).resolve().parent.parent.parent.parent
    directory = root / "build/tmp"
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="clx-wakeup-", dir=directory) as tmp:
        compiler = shlex.split(os.environ.get("HOST_CC", "cc"))
        cases = (("transport.c", "clx_wakeup_fixture.c.in", ("a20_clx_rx_frame", "clx_rx_wait")),
                 ("transport.c", "clx_rx_backpressure_fixture.c.in", ("clx_rx_pop", "clx_rx_poll_ready", "clx_poll_thread")),
                 ("udp.c", "clx_udp_wakeup_fixture.c.in", ("a20_clx_udp_wait",)))
        for source_name, fixture_name, functions in cases:
            source = (root / "kernel/cluster" / source_name).read_text()
            fixture = (root / "tests/tools/tests" / fixture_name).read_text()
            for name in functions:
                match = re.search(r"(?:static )?(?:void|int) " + name + r"\([^)]*\)\s*\{.*?\n}\n", source, re.S)
                marker = "/* PRODUCTION_" + name + " */"
                if not match or fixture.count(marker) != 1:
                    raise RuntimeError("missing production function or fixture splice: " + name)
                fixture = fixture.replace(marker, match[0])
            test = Path(tmp) / (source_name + "-test.c")
            test.write_text(fixture)
            binary = Path(tmp) / (source_name + "-test")
            subprocess.run(compiler + ["-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                                       "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                                       str(test), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=30)
    print("check-cluster-wakeup: PASS (production RX functions, race boundaries, ASan/UBSan)")


if __name__ == "__main__":
    main()
