/* Exercise the controller and wire-format code with scripted MMIO and SPI. */
#include <assert.h>
#define CONFIG_DRIVER_MODULE 1
#include "drivers/usb/host/dwc3-retained.c"
#include "drivers/hid/hid-spi.c"
#include "drivers/input/mt-slot.h"
#include "drivers/input/surface-aggregator/ssh.h"
#include "drivers/hid/ipts/ipts_heatmap.c"

static uint64_t now;
uint64_t timer_get_ticks(void) { return now; }
uint64_t clock_ticks_per_sec(void) { return 1000; }

static unsigned writes, fail_write;
static int read32(const volatile void *addr, uint32_t *out)
{
    *out = *(const volatile uint32_t *)addr;
    return 0;
}

static int write32(volatile void *addr, uint32_t value)
{
    *(volatile uint32_t *)addr = value;
    return ++writes == fail_write ? -EIO : 0;
}

static void dwc3_handoff(void)
{
    uint32_t regs[DWC3_PHYCFG(3) / 4] = {0};
    struct dwc3_usb2_phy phys[3] = {0};
    struct dwc3_retained core = {(volatile uint8_t *)regs, read32, write32, 3, phys};
    uint32_t id;
    assert(dwc3_retained_inspect(&core, &id) == -EOPNOTSUPP);
    regs[DWC3_GSNPSID / 4] = 0x33310000;
    regs[DWC3_GCTL / 4] = DWC3_HOST_ROLE;
    uint32_t *cfg = regs + DWC3_PHYCFG(0) / 4;
    cfg[0] = DWC3_USB2_SUSPHY | 5;
    cfg[1] = DWC3_USB2_RESET;
    assert(dwc3_retained_inspect(&core, &id) == -EOPNOTSUPP);
    cfg[1] = DWC3_USB2_ENBLSLPM | 7;
    cfg[2] = 3;
    assert(dwc3_retained_inspect(&core, &id) == 0);
    fail_write = 2;
    assert(dwc3_retained_resume(&core) == -EIO && cfg[0] == 5 && cfg[1] == 7);
    fail_write = 4;
    assert(dwc3_retained_restore(&core) == -EIO && !phys[0].adjusted && phys[1].adjusted);
    assert(dwc3_retained_restore(&core) == 0 && !phys[1].adjusted);
    assert(cfg[0] == (DWC3_USB2_SUSPHY | 5) && cfg[1] == (DWC3_USB2_ENBLSLPM | 7));
    assert(writes == 5 && cfg[2] == 3);
}

struct spi_chunk {
    uint8_t body[12];
    unsigned size;
    bool last;
};

static int spi_read(void *ctx, bool read, uint8_t opcode, uint32_t address,
                    unsigned dummy, void *data, size_t bytes)
{
    struct spi_chunk *chunk = ctx;
    assert(read && opcode == HID_SPI_READ && dummy == HID_SPI_DUMMY_CYCLES);
    if (address == HID_SPI_INPUT_HEADER) {
        uint8_t header[] = {3, chunk->size / 4, chunk->last ? 0x40 : 0, 0x5a};
        assert(bytes == sizeof(header));
        memcpy(data, header, bytes);
    } else {
        assert(address == HID_SPI_INPUT_BODY && bytes == chunk->size);
        memcpy(data, chunk->body, bytes);
    }
    return 0;
}

static void spi_reports(void)
{
    struct spi_chunk first = {{HID_SPI_DATA, 8, 0, 0x81, 1, 2, 3, 4}, 8, false};
    struct spi_chunk last = {{5, 6, 7, 8}, 4, true};
    struct hid_spi_reader reader = {.io = {&first, spi_read}, .max_fragment = 12};
    struct spi_hid_report report;
    assert(hid_spi_read_report(&reader, &report) == 0);
    reader.io.context = &last;
    assert(hid_spi_read_report(&reader, &report) == 1);
    assert(report.type == HID_SPI_DATA && report.id == 0x81 && report.size == 8);
    for (unsigned i = 0; i < report.size; i++)
        assert(report.data[i] == i + 1);
    reader.io.context = &first;
    assert(hid_spi_read_report(&reader, &report) == 0);
    now += HID_SPI_TIMEOUT_MS;
    reader.io.context = &last;
    assert(hid_spi_read_report(&reader, &report) == -EIO && !reader.received);
    reader.io.context = &first;
    assert(hid_spi_read_report(&reader, &report) == 0);
    last.size = 8;
    reader.io.context = &last;
    assert(hid_spi_read_report(&reader, &report) == -EIO && !reader.received);
    first.body[1] = 4;
    first.last = true;
    reader.io.context = &first;
    assert(hid_spi_read_report(&reader, &report) == 1 && report.size == 4);
}

struct event { unsigned code; int value; };
struct trace { struct event events[5]; unsigned count; };

static void record(void *ctx, uint16_t type, uint16_t code, int32_t value)
{
    struct trace *trace = ctx;
    assert(type == EV_ABS && trace->count < sizeof(trace->events) / sizeof(trace->events[0]));
    trace->events[trace->count++] = (struct event){code, value};
}

static void slot_events(void)
{
    struct trace trace = {0};
    input_mt_emit_slot(record, &trace, 1, -1, -1, 0, 0, false);
    assert(!trace.count);
    input_mt_emit_slot(record, &trace, 1, 5, 7, 42, 63, false);
    const struct event expected[] = {
        {ABS_MT_SLOT, 1}, {ABS_MT_TRACKING_ID, -1}, {ABS_MT_TRACKING_ID, 7},
        {ABS_MT_POSITION_X, 42}, {ABS_MT_POSITION_Y, 63},
    };
    assert(trace.count == sizeof(expected) / sizeof(expected[0]));
    for (unsigned i = 0; i < trace.count; i++) {
        assert(trace.events[i].code == expected[i].code);
        assert(trace.events[i].value == expected[i].value);
    }
    trace.count = 0;
    input_mt_emit_slot(record, &trace, 1, -1, -1, 0, 0, true);
    assert(trace.count == 2 && trace.events[1].code == ABS_MT_TRACKING_ID &&
           trace.events[1].value == -1);
}

static void keyboard_framing(void)
{
    uint8_t frame[SAM_MAX_FRAME];
    const uint8_t payload[] = {SAM_COMMAND, 0x15, 0, 1, 1, 0x15, 0, 0,
                               1, 2, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0};
    size_t n = sam_make_frame(frame, SAM_FRAME_SEQ, 7, payload, sizeof(payload));
    for (size_t i = 0; i < n; i++)
        assert(sam_frame_size(frame, i) == 0);
    assert(sam_frame_size(frame, n) == (int)n);
    frame[n - 1] ^= 1;
    assert(sam_frame_size(frame, n) < 0);
}

static void touchpad_heatmap(void)
{
    struct ipts_heatmap map = {.format = {3, 3, 0, 255}};
    struct ipts_heatmap_sample sample;
    uint8_t report[] = {
        0, 0,                   /* scan time */
        20, 0, 0, 0, 0, 0xff, 0, /* frame */
        0x25, 0, 9, 0,           /* pixels */
        255, 255, 255, 0, 0, 255, 255, 255, 255,
    };
    assert(ipts_heatmap_decode(&map, report, sizeof(report) - 1, &sample) == -EIO);
    assert(ipts_heatmap_decode(&map, report, sizeof(report), &sample) == 0);
    assert(sample.has_contacts && sample.count == 1);
    assert(sample.points[0].x == 16383 && sample.points[0].y == 32767);
    memset(report + sizeof(report) - 9, 255, 9);
    assert(ipts_heatmap_decode(&map, report, sizeof(report), &sample) == 0);
    assert(sample.has_contacts && sample.count == 0);
}

int main(void)
{
    dwc3_handoff();
    spi_reports();
    slot_events();
    keyboard_framing();
    touchpad_heatmap();
    return 0;
}
