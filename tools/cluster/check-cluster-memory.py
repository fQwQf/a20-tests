#!/usr/bin/env python3
"""Production Rust state/concurrency and C ABI/config/SDK tests; no kernel boot."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import os
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]


def main():
    rust = shlex.split(os.environ.get("RUSTC", "rustc"))
    cc = shlex.split(os.environ.get("HOST_CC", "cc"))
    source = "user/svc/cluster_memory_state.rs"
    with tempfile.TemporaryDirectory(prefix="a20-memory-") as tmp:
        path = Path(tmp)
        def run(command, **kwargs):
            subprocess.run(command, cwd=ROOT, check=True, **kwargs)
        for pages in (1, 8, 64):
            env = dict(os.environ, A20_MEMORY_MAX_PAGES=str(pages))
            tests = path / f"state-{pages}"
            run(rust + ["--edition=2021", "--test", source, "-o", str(tests)], env=env)
            run([str(tests)])
        library = path / "memory.a"
        run(rust + ["--edition=2021", "--crate-type", "staticlib", "-C", "panic=abort",
                    "-C", "opt-level=2", source, "-o", str(library)],
            env=dict(os.environ, A20_MEMORY_MAX_PAGES="8"))
        binary = path / "c-abi"
        run(cc + ["-std=gnu99", "-O2", "-Wall", "-Wextra", "-Werror",
                  "-fsanitize=address,undefined", "-fno-omit-frame-pointer",
                  "-Wl,--gc-sections", "tests/tools/tests/test_clx_memory.c", str(library),
                  "-lpthread", "-ldl", "-lm", "-o", str(binary)])
        run([str(binary)])
    print("check-cluster-memory: PASS")


if __name__ == "__main__":
    main()
