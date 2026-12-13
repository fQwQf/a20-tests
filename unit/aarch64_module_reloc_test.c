#include <assert.h>
#include <elf.h>
#include <stdio.h>
#include <string.h>

#include "drvmod/export.h"
#include "drvmod/reloc.h"

static const char runtime_exports[] = "\0surface_workers_ready";
static uintptr_t runtime_address;

const void *drv_export_resolve(const char *name)
{
    if (name && strcmp(name, runtime_exports + 1) == 0)
        return (const void *)runtime_address;
    return NULL;
}

static uint32_t relocate(uint32_t *insn, uintptr_t place, uintptr_t target,
                         int64_t addend, uint32_t type, uint64_t offset)
{
    runtime_address = target;
    elf_sym_t symbols[] = {{0}, {.st_name = 1, .st_shndx = SHN_UNDEF}};
    elf_rela_t reloc = {
        .r_offset = offset,
        .r_info = (UINT64_C(1) << 32) | type,
        .r_addend = addend,
    };
    return arch_module_apply_reloc(EM_AARCH64, (uint8_t *)insn, place,
        NULL, 0, runtime_exports, sizeof(runtime_exports), symbols, 2,
        &reloc, 1, 0, sizeof(*insn),
        NULL, 0, NULL, NULL);
}

static void check_lo12(void)
{
    static const struct {
        uint32_t type, insn;
        unsigned shift;
    } cases[] = {
        {R_AARCH64_ADD_ABS_LO12_NC, 0x91000043, 0},
        {R_AARCH64_LDST8_ABS_LO12_NC, 0x39400043, 0},
        {R_AARCH64_LDST16_ABS_LO12_NC, 0x79400043, 1},
        {R_AARCH64_LDST32_ABS_LO12_NC, 0xb9400043, 2},
        {R_AARCH64_LDST64_ABS_LO12_NC, 0xf9400043, 3},
        {R_AARCH64_LDST128_ABS_LO12_NC, 0x3dc00043, 4},
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        uint32_t insn = cases[i].insn | (0xfffU << 10);
        /* S + A crosses a page boundary and leaves a scaled offset. */
        assert(relocate(&insn, 0x100000, 0x24ff0, 0x30,
                        cases[i].type, 0) == 0);
        assert(insn == (cases[i].insn | ((0x20U >> cases[i].shift) << 10)));
        if (cases[i].shift) {
            insn = cases[i].insn;
            assert(relocate(&insn, 0x100000, 0x25001, 0,
                            cases[i].type, 0) == UINT32_MAX);
            assert(insn == cases[i].insn);
        }
    }
}

static uint32_t pc_imm(uint32_t insn)
{
    return ((insn >> 29) & 3U) | (((insn >> 5) & 0x7ffffU) << 2);
}

static void check_pc_relative(void)
{
    const uintptr_t place = UINT64_C(0x200000134);
    const uintptr_t page = place & ~(uintptr_t)0xfff;
    const uint32_t adrp = 0x90000003;
    uint32_t insn = adrp;

    assert(relocate(&insn, place, page + 0xff8, 16,
                    R_AARCH64_ADR_PREL_PG_HI21, 0) == 0);
    assert(pc_imm(insn) == 1 && (insn & 0x9f00001fU) == adrp);
    assert(relocate(&insn, place, page + UINT64_C(0xffffffff), 0,
                    R_AARCH64_ADR_PREL_PG_HI21, 0) == 0);
    assert(pc_imm(insn) == 0xfffff);
    assert(relocate(&insn, place, page - UINT64_C(0x100000000), 0,
                    R_AARCH64_ADR_PREL_PG_HI21, 0) == 0);
    assert(pc_imm(insn) == 0x100000);

    insn = adrp;
    assert(relocate(&insn, place, page + UINT64_C(0x100000000), 0,
                    R_AARCH64_ADR_PREL_PG_HI21, 0) == UINT32_MAX);
    assert(insn == adrp);
    assert(relocate(&insn, place, page - UINT64_C(0x100001000), 0,
                    R_AARCH64_ADR_PREL_PG_HI21, 0) == UINT32_MAX);
    assert(insn == adrp);
    assert(relocate(&insn, place, page + UINT64_C(0x100000000), 0,
                    R_AARCH64_ADR_PREL_PG_HI21_NC, 0) == 0);
    assert(pc_imm(insn) == 0x100000);

    const uint32_t adr = 0x10000003;
    insn = adr;
    assert(relocate(&insn, place, place + 0x5a5, 0,
                    R_AARCH64_ADR_PREL_LO21, 0) == 0);
    assert(pc_imm(insn) == 0x5a5 && (insn & 0x9f00001fU) == adr);
    assert(relocate(&insn, place, place - 0x17, 0,
                    R_AARCH64_ADR_PREL_LO21, 0) == 0);
    assert(pc_imm(insn) == 0x1fffe9 && (insn & 0x9f00001fU) == adr);
}

int main(void)
{
    uint32_t insn = 0xf9400043;
    assert(relocate(&insn, 0x100000, 0x25020, 0, R_AARCH64_LDST64_ABS_LO12_NC,
                    UINT64_C(0x100000000)) == UINT32_MAX);
    assert(insn == 0xf9400043);
    check_lo12();
    check_pc_relative();
    static const char missing_name[] = "\0missing";
    const elf_sym_t missing = {.st_name = 1, .st_shndx = SHN_UNDEF};
    uintptr_t address = 0;
    assert(drvmod_sym_addr(&missing, missing_name, sizeof(missing_name),
                           NULL, 0, 0, &address) < 0);
    puts("AARCH64_MODULE_RELOC_TEST: PASS");
    return 0;
}
