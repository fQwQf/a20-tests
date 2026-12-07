"""Keep package/repository/image prerequisites connected in the Make graph."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]

from pathlib import Path
import re
import subprocess
import unittest


REPO = Path(__file__).resolve().parents[3]


class PackageMakeDependencyTests(unittest.TestCase):
    def test_pkg_repo_builds_packages_and_image_builds_repo(self):
        result = subprocess.run(
            ["make", "-pRrq", "ARCH=riscv64", "pkg-repo"],
            cwd=REPO,
            check=False,
            capture_output=True,
            text=True,
        )
        # `-q` returns 1 when the requested target is out of date. The make
        # database is still emitted and contains the resolved dependency graph.
        self.assertIn(result.returncode, (0, 1), result.stderr)
        self.assertRegex(result.stdout, r"(?m)^pkg-repo: pkgs$")
        self.assertRegex(result.stdout, r"(?m)^image-world: .*kernel\.elf")
        self.assertRegex(result.stdout, r"(?m)^image-world: .*WORLD_REPO_FLAG := --publish-repo")
        self.assertRegex(result.stdout, r"(?m)^world-for-boot: .*kernel\.elf")
        self.assertRegex(result.stdout, r"(?m)^pkgs: .*kernel\.elf.*pkg-key(?:\s|$)")


if __name__ == "__main__":
    unittest.main()
