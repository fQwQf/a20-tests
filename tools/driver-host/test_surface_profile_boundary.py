"""Surface Laptop 7 machine-profile isolation and firmware fallback boundary."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[3]


def make_profile(machine_profile: str) -> dict[str, str]:
    result = subprocess.run(
        [
            "make", "--no-print-directory",
            "ARCH=aarch64", "BOARD=aarch64-efi",
            f"MACHINE_PROFILE={machine_profile}",
            "-pn", "help",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return dict(line.split(" := ", 1) for line in result.stdout.splitlines() if " := " in line)


class SurfaceProfileBoundaryTest(unittest.TestCase):
    def test_generic_aarch64_build_does_not_link_surface_profile(self):
        profile = make_profile("generic")
        self.assertTrue(profile["AARCH64_UEFI_BOARD_HEADER"].endswith("arch/aarch64/boards/aarch64-efi/board_boot.h"))
        self.assertEqual(profile["AARCH64_UEFI_LOAD_ADDRESS"], "0x40200000")
        sources = profile["KERNEL_SRC"]
        self.assertNotIn("drivers/platform/surface-laptop-7/", sources)
        self.assertIn("arch/aarch64/boards/aarch64-efi/", sources)

    def test_explicit_profile_links_surface_machine_and_providers(self):
        profile = make_profile("surface-laptop-7")
        self.assertTrue(profile["AARCH64_UEFI_BOARD_HEADER"].endswith("drivers/platform/surface-laptop-7/surface_machine_boot.h"))
        self.assertEqual(profile["AARCH64_UEFI_LOAD_ADDRESS"], "0xa0200000")
        sources = profile["KERNEL_SRC"]
        self.assertIn("drivers/platform/surface-laptop-7/machine.c", sources)
        self.assertIn("drivers/platform/surface-laptop-7/surface_smmu.c", sources)

    def test_profile_selection_is_explicit(self):
        makefile = (ROOT / "Makefile").read_text()
        self.assertIn("MACHINE_PROFILE ?= generic", makefile)
        self.assertIn(
            "ifeq ($(BOARD),surface-laptop-7)\n"
            "override BOARD := aarch64-efi\n"
            "MACHINE_PROFILE := surface-laptop-7\n"
            "endif",
            makefile,
        )

    def test_static_tables_are_only_firmware_fallbacks(self):
        machine = (
            ROOT / "kernel/drivers/platform/surface-laptop-7/machine.c"
        ).read_text()
        for firmware_id in (
            "qcom,x1e80100-gcc",
            "qcom,x1e80100-tlmm",
            "qcom,x1e80100-smmu-500",
            "gpio-keys",
        ):
            self.assertIn(f'surface_firmware_has("{firmware_id}")', machine)
        self.assertIn("surface_firmware_mmio_has(0x00a80000)", machine)

        builtin = "machine_profile_builtin"
        self.assertIn(builtin, machine)
        for board in (ROOT / "kernel/arch/aarch64/boards").rglob("*.c"):
            self.assertNotIn(builtin, board.read_text(), str(board))


if __name__ == "__main__":
    unittest.main()
