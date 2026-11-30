"""Host regression for kernel and drvctl ELF driver-descriptor validation.

The C parser is extracted from user/cmds/core/drvctl.c.  Fixture fields come
from the kernel descriptor header, and the test first checks that drvctl's
mirrored constants remain synchronized with that header.
"""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[3]
DRVCTL = ROOT / "user/cmds/core/drvctl.c"
KERNEL_HEADER = ROOT / "kernel/include/drivers/driver_descriptor.h"
MANAGER = ROOT / "kernel/drivers/core/driver_manager.c"


def macro_value(source: str, name: str) -> int:
    match = re.search(rf"^\s*#define\s+{re.escape(name)}\s+(0x[0-9a-fA-F]+|[0-9]+)U?\b",
                      source, re.MULTILINE)
    if not match:
        raise AssertionError(f"missing numeric macro {name}")
    return int(match.group(1), 0)


def extract_braced_definition(source: str, signature: str) -> str:
    """Return a C typedef/function through its matching brace and terminator."""
    if source.count(signature) != 1:
        raise AssertionError(f"expected exactly one occurrence of {signature!r}")
    start = source.index(signature)
    brace = source.find("{", start)
    if brace < 0:
        raise AssertionError(f"missing body for {signature!r}")
    depth = 0
    i = brace
    state = "code"
    while i < len(source):
        c = source[i]
        n = source[i + 1] if i + 1 < len(source) else ""
        if state == "code":
            if c == "/" and n == "*":
                state = "block_comment"
                i += 1
            elif c == "/" and n == "/":
                state = "line_comment"
                i += 1
            elif c == '"':
                state = "string"
            elif c == "'":
                state = "char"
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    while end < len(source) and source[end].isspace():
                        end += 1
                    if end < len(source) and source[end] == ";":
                        end += 1
                    elif source.startswith("typedef", start):
                        # A typedef's alias follows the closing brace (for
                        # example `} a20_driver_desc_t;`), so include it too.
                        semicolon = source.find(";", end)
                        if semicolon < 0:
                            raise AssertionError(
                                f"missing typedef terminator for {signature!r}")
                        end = semicolon + 1
                    return source[start:end]
        elif state == "block_comment":
            if c == "*" and n == "/":
                state = "code"
                i += 1
        elif state == "line_comment":
            if c == "\n":
                state = "code"
        elif state == "string":
            if c == "\\":
                i += 1
            elif c == '"':
                state = "code"
        elif state == "char":
            if c == "\\":
                i += 1
            elif c == "'":
                state = "code"
        i += 1
    raise AssertionError(f"unterminated definition {signature!r}")


HARNESS_MAIN = r"""
int main(int argc, char **argv) {
    if (argc < 4) return 10;
    a20_driver_desc_t desc;
    a20_driver_descriptor_t kernel_desc;
    for (int i = 1; i < argc; i++) {
        int want_valid = i <= 2;
        int fd = open(argv[i], O_RDONLY);
        if (fd < 0) return 11;
        int kernel_valid = driver_descriptor_read(fd, &kernel_desc) == 0;
        close(fd);
        int drvctl_valid = read_descriptor(argv[i], &desc) == 0;
        if (drvctl_valid != want_valid || kernel_valid != want_valid) {
            fprintf(stderr, "%s: expected valid=%d, kernel=%d, drvctl=%d\n",
                    argv[i], want_valid, kernel_valid, drvctl_valid);
            return 1;
        }
    }
    puts("drvctl-descriptor-host: extracted production parser PASS");
    return 0;
}
"""


def enlarge_section_name_table(original: bytes) -> bytearray:
    image = bytearray(original)
    shoff = struct.unpack_from('<Q', image, 40)[0]
    shentsize, shnum, shstrndx = struct.unpack_from('<HHH', image, 58)
    shstr = shoff + shstrndx * shentsize
    offset, size = struct.unpack_from('<QQ', image, shstr + 24)
    names = image[offset:offset + size]
    padding = 5000
    struct.pack_into('<QQ', image, shstr + 24, len(image), padding + size)
    for i in range(1, shnum):
        header = shoff + i * shentsize
        name = struct.unpack_from('<I', image, header)[0]
        if name:
            struct.pack_into('<I', image, header, name + padding)
    return image + bytes(padding) + names


class DrvctlDescriptorHostTests(unittest.TestCase):
    def test_riscv_store_relocation_preserves_instruction_fields(self):
        with tempfile.TemporaryDirectory(prefix="a20-riscv-module-reloc-") as tmp:
            source = pathlib.Path(tmp) / "test.c"
            exe = pathlib.Path(tmp) / "test"
            headers = pathlib.Path(tmp) / "mm"
            headers.mkdir()
            elf_header = (ROOT / "kernel/include/mm/elf.h").read_text()
            machines = [line for line in elf_header.splitlines() if line.startswith("#define EM_")]
            (headers / "elf.h").write_text("\n".join(machines) + "\n")
            source.write_text(r"""
#include <assert.h>
#include <elf.h>
#include "drvmod/reloc.h"

int drvmod_sym_addr(const elf_sym_t *sym, const char *strings, uint32_t string_bytes,
                    const drvmod_secmap_t *map, uint32_t count, uintptr_t base,
                    uintptr_t *out)
{
    (void)strings; (void)string_bytes; (void)map; (void)count;
    *out = base + sym->st_value;
    return 0;
}

int main(void)
{
    const uintptr_t base = 0x100000;
    const uint32_t instruction = 0xaac5a623; /* sw a2, imm(a1) */
    const uint32_t immediate_fields = 0xfe000f80;
    const elf_sym_t anchor = {.st_value = 4};
    elf_sym_t symbols[] = {{0}, anchor};
    elf_rela_t store = {.r_offset = 8, .r_info = (1ULL << 32) | R_RISCV_PCREL_LO12_S};
    const int32_t offsets[] = {0x5a9, -0x36d};
    for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); i++) {
        uint32_t text[] = {0, 0, instruction};
        uintptr_t targets[] = {0, base + anchor.st_value + offsets[i]};
        assert(arch_module_apply_reloc(EM_RISCV, (uint8_t *)text, base,
                    NULL, 0, NULL, 0, symbols, 2, &store, 1, 0,
                    sizeof(text), targets, 2, NULL, NULL) == 0);
        unsigned immediate = ((text[2] >> 25) << 5) | ((text[2] >> 7) & 31);
        assert((text[2] & ~immediate_fields) == (instruction & ~immediate_fields));
        assert(immediate == ((uint32_t)offsets[i] & 0xfff));
    }
}
""")
            subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                            "-ffreestanding", "-I" + tmp, "-I" + str(ROOT / "kernel/include"),
                            str(source), str(ROOT / "kernel/arch/common/module_reloc.c"),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_kernel_descriptor_guard_rejects_stale_and_future_abi(self):
        cc=shutil.which("cc")
        if not cc:self.skipTest("cc is required")
        with tempfile.TemporaryDirectory(prefix="a20-kernel-driver-abi-") as tmp:
            source=pathlib.Path(tmp)/"test.c";exe=pathlib.Path(tmp)/"test"
            source.write_text(r"""
#include <assert.h>
#include "drivers/driver_descriptor.h"
int main(void) {
    a20_driver_descriptor_t descriptor = {
        .magic=A20_DRIVER_DESCRIPTOR_MAGIC, .version=A20_DRIVER_DESCRIPTOR_VERSION,
        .placement=A20_DRIVER_PLACEMENT_KERNEL_MODULE,
        .type=A20_DRIVER_TYPE_DISPLAY, .name="gpu-host", .abi=A20_DRIVER_ABI
    };
    assert(a20_driver_descriptor_sane(&descriptor));
    descriptor.abi=A20_DRIVER_ABI-1;
    assert(!a20_driver_descriptor_sane(&descriptor));
    descriptor.abi=A20_DRIVER_ABI+1;
    assert(!a20_driver_descriptor_sane(&descriptor));
    return 0;
}
""")
            subprocess.run([cc,"-std=c11","-Wall","-Wextra","-Werror","-I"+str(ROOT/"kernel/include"),str(source),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)

    def test_real_parser_accepts_only_kernel_abi_descriptor(self):
        cc = shutil.which("cc")
        if not cc:
            self.skipTest("cc is required for this x86 host test")
        drvctl_text = DRVCTL.read_text()
        kernel_text = KERNEL_HEADER.read_text()
        names = ("A20_DRIVER_DESCRIPTOR_MAGIC", "A20_DRIVER_DESCRIPTOR_VERSION",
                 "A20_DRIVER_ABI", "A20_DRIVER_MAX_MATCH")
        kernel_values = {name: macro_value(kernel_text, name) for name in names}
        drvctl_values = {name: macro_value(drvctl_text, name) for name in names}
        self.assertEqual(drvctl_values, kernel_values,
                         "drvctl descriptor constants differ from the kernel header")

        typedefs = "\n".join(
            extract_braced_definition(drvctl_text, signature)
            for signature in ("typedef struct a20_driver_match_desc {",
                              "typedef struct a20_driver_desc {")
        )
        parser = extract_braced_definition(drvctl_text,
                                           "static int read_descriptor(")
        manager_parser = extract_braced_definition(MANAGER.read_text(),
                                                   "int driver_descriptor_read(")
        self.assertEqual(kernel_values["A20_DRIVER_MAX_MATCH"], 4)
        host_prelude = f"""
#define _POSIX_C_SOURCE 200809L
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "drivers/driver_descriptor.h"
#define DRIVER_MGR_SHT_PROGBITS SHT_PROGBITS
#define DRIVER_MGR_SHT_STRTAB SHT_STRTAB
#define vfs_lseek lseek
#define vfs_read read
#define vfs_pread pread
{typedefs}
_Static_assert(sizeof(a20_driver_desc_t) == 112, "descriptor layout drift");
"""

        def fixture_source(abi: int, version: int) -> str:
            return f"""
#include <stdint.h>
#define A20_DRIVER_MAX_MATCH {kernel_values['A20_DRIVER_MAX_MATCH']}U
{typedefs}
#define FIXTURE_MAGIC {kernel_values['A20_DRIVER_DESCRIPTOR_MAGIC']}U
__attribute__((used, section(".a20drv")))
static const a20_driver_desc_t fixture = {{
    .magic = FIXTURE_MAGIC,
    .version = {version}U,
    .placement = 1U,
    .type = 1U,
    .name = "host-fixture",
    .abi = {abi}U,
    .match_count = 1U,
    .match = {{ {{ 1U, 0x1234U, 0x5678U }} }},
}};
"""

        with tempfile.TemporaryDirectory(prefix="a20-drvctl-desc-") as tmp:
            tmp_path = pathlib.Path(tmp)
            harness = tmp_path / "harness.c"
            exe = tmp_path / "test-drvctl-descriptor"
            harness.write_text('\n'.join((host_prelude, parser, manager_parser, HARNESS_MAIN)))
            subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-I" + str(ROOT / "kernel/include"),
                            str(harness), "-o", str(exe)], check=True, cwd=ROOT)

            fixture_paths = []
            fixture_specs = (
                ("current", kernel_values["A20_DRIVER_ABI"],
                 kernel_values["A20_DRIVER_DESCRIPTOR_VERSION"]),
                ("old-abi", kernel_values["A20_DRIVER_ABI"] - 1,
                 kernel_values["A20_DRIVER_DESCRIPTOR_VERSION"]),
                ("wrong-version", kernel_values["A20_DRIVER_ABI"],
                 kernel_values["A20_DRIVER_DESCRIPTOR_VERSION"] + 1),
            )
            for name, abi, version in fixture_specs:
                c_file = tmp_path / f"{name}.c"
                obj_file = tmp_path / f"{name}.o"
                c_file.write_text(fixture_source(abi, version))
                subprocess.run([cc, "-std=c11", "-Wall", "-Wextra", "-Werror",
                                "-c", str(c_file), "-o", str(obj_file)],
                               check=True, cwd=ROOT)
                fixture_paths.append(obj_file)
            large = enlarge_section_name_table(fixture_paths[0].read_bytes())
            large_file = tmp_path / 'large.o'
            large_file.write_bytes(large)
            fixture_paths.insert(1, large_file)
            truncated = tmp_path / 'truncated.o'
            truncated.write_bytes(large[:-1])
            fixture_paths.append(truncated)
            result = subprocess.run([str(exe), *(str(p) for p in fixture_paths)],
                                    check=False, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("extracted production parser PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
