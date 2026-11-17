#!/usr/bin/env python3
"""Compile production CL codecs/operators/leaf and verify the gold vectors."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


def run(command, root):
    result = subprocess.run(command, cwd=root, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    if result.returncode:
        print(result.stdout)
        raise subprocess.CalledProcessError(result.returncode, command)
    lines = result.stdout.strip().splitlines()
    if lines:
        print(lines[-1])


def main():
    root = Path(__file__).resolve().parent.parent.parent.parent
    with tempfile.TemporaryDirectory(prefix="a20-cluster-unit-") as directory:
        compiler = shlex.split(os.environ.get("HOST_CC", "cc"))
        for name in ("test_clx_frame", "test_clx_fragment", "test_clx_uart", "test_clx_operator",
                     "test_mcu_leaf", "test_clx_uart_pair", "test_clx_oneway", "test_clx_transaction", "test_clx_session", "test_clx_reliable",
                     "test_clx_work", "test_clx_membership", "test_clx_instance", "test_clx_objects", "test_clx_apps", "test_clx_app_manifest", "test_clx_gossip", "test_clx_config", "test_clx_job", "test_clx_word_job", "test_clx_epoch", "test_clx_board_uart"):
            binary = Path(directory) / name
            run(compiler + ["-std=gnu99", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-Ikernel/arch/riscv64/include", "-Ikernel/include", "-Ikernel",
                            "-Ikernel/arch/armv7m/boards/stm32f103/include",
                            f"tests/tools/tests/{name}.c", "-o", str(binary)], root)
            run([str(binary)], root)
        server = Path(directory) / "fragment-server"
        run(compiler + ["-std=gnu99", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-DCONFIG_CLUSTER_PROFILE=3", "-Ikernel/arch/riscv64/include",
                        "-Ikernel/include", "-Ikernel", "tests/tools/tests/test_clx_fragment.c",
                        "-o", str(server)], root)
        run([str(server)], root)
        run(compiler + ["-std=gnu99", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-DCONFIG_CLUSTER_PROFILE=3", "-Ikernel/arch/riscv64/include",
                        "-Ikernel/include", "-Ikernel", "tests/tools/tests/test_clx_session.c",
                        "-o", str(server)], root)
        run([str(server)], root)
        run([sys.executable, "tests/tools/cluster-ref/selftest.py"], root)
        run([sys.executable, "tests/tools/cluster-ref/check_c_side.py", "--decoder",
             str(Path(directory) / "test_clx_frame")], root)
        run([sys.executable, "tests/tools/cluster/check-cluster-udp-peers.py"], root)
    print("check-cluster-unit: PASS")


if __name__ == "__main__":
    main()
