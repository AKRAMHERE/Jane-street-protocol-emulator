"""Draw the README waveforms from a recording of the RTL.

    cd test && make -B COCOTB_TEST_MODULES=record_waves && cd ..
    pip install matplotlib
    python3 tools/plot_waveforms.py

test/record_waves.py runs the programs in examples/ on the Verilog top module in Icarus and samples
every pin once per clock cycle. This script draws that recording:

    docs/img/waveforms.png      the pins for every protocol
    docs/img/rtl_closeup.png    clock, program counter, instruction and pin, cycle by cycle

The labels are read back from the recorded pins, and the script stops with an error if a decoder
reports a problem or the data is not what the program is meant to send. This is RTL simulation, not
a measurement of real hardware.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import candec
import disasm
import manchesterdec
import uartdec
import usbdec
import ws2812dec

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

WAVES = os.path.join(HERE, "..", "test", "sim_build", "waves.json")
IMG = os.path.join(HERE, "..", "docs", "img")
US = 60.0                                   # clock cycles per microsecond at 60 MHz

CHIP, DEVICE, FRAME = "#BBD7F2", "#F8CFA0", "#DEDEDE"      # who sends it
INK, TRACE = "#1F1F1F", "#1B4F8A"


def check(ok, what):
    if not ok:
        raise SystemExit(f"waveform check failed: {what}")


# ---------------------------------------------------------------- reading the recording
RECORDED = {}


def signal(example, name):
    """One value per clock cycle of a recorded signal."""
    rec = RECORDED[example]
    changes, n = rec[name], rec["cycles"]
    out = []
    for (c, v), (nxt, _) in zip(changes, changes[1:] + [[n, 0]]):
        out += [v] * (nxt - c)
    return out


def pin(example, name, bit):
    return [(v >> bit) & 1 for v in signal(example, name)]


# ---------------------------------------------------------------- one function per protocol
# Each returns (title, [(trace name, wave)], [(first cycle, last cycle, label, colour)], start, end)
def uart():
    w = pin("uart_hello", "uo_out", 0)
    data, problems = uartdec.decode(w)
    check(data == b"Hello\n" and not problems, f"UART {data} {problems}")
    bit, spans, t = uartdec.CYCLES_PER_BIT, [], 0
    armed = w.index(1)
    t = next(i for i in range(armed, len(w)) if w[i] == 0)
    first = t
    for byte in data:
        text = chr(byte) if byte >= 32 else "\\n"
        spans += [(t, t + bit, "", FRAME), (t + bit, t + 9 * bit, f"'{text}'  {byte:02X}", CHIP),
                  (t + 9 * bit, t + 10 * bit, "", FRAME)]
        end = t + 10 * bit
        t = next((i for i in range(int(t + 9.5 * bit), len(w)) if w[i] == 0), None)
    return "UART", "115200 baud, sends \"Hello\"", [("TX", w)], spans, first, end


def spi():
    sck, mosi, cs = (pin("spi_read_id", "uo_out", b) for b in (1, 2, 3))
    miso = pin("spi_read_id", "ui_in", 1)
    r = [t for t in range(1, len(sck)) if sck[t] and not sck[t - 1]]
    sent, back = ([sum(w[r[8 * k + i]] << (7 - i) for i in range(8)) for k in range(4)] for w in (mosi, miso))
    check(len(r) == 32 and sent == [0x9F, 0, 0, 0] and back[1:] == [0xEF, 0x40, 0x18], f"SPI {sent} {back}")
    spans = []
    half = (r[1] - r[0]) / 2
    for k, value in enumerate([sent[0]] + back[1:]):
        name = "command 9F" if k == 0 else f"ID {value:02X}"
        spans.append((r[8 * k] - half, r[8 * k + 7] + half, name, CHIP if k == 0 else DEVICE))
    start = next(i for i in range(1, len(cs)) if cs[i - 1] and not cs[i])
    end = next(i for i in range(start, len(cs)) if cs[i])
    return "SPI", "1 MHz, reads the ID of a flash chip", \
        [("CS", cs), ("SCK", sck), ("MOSI", mosi), ("MISO", miso)], spans, start, end


def i2c():
    sda, scl = (pin("i2c_eeprom", "uio_in", b) for b in (0, 1))
    # walk the wire: conditions and bytes of the second transaction (the read-back)
    items, bits = [], []
    for t in range(1, len(scl)):
        if scl[t] and scl[t - 1] and sda[t] != sda[t - 1]:
            items.append((t, "STOP" if sda[t] else "START"))
            bits = []
        elif scl[t] and not scl[t - 1]:
            bits.append((t, sda[t]))
            if len(bits) == 9:
                items.append((bits[0][0], sum(b << (7 - i) for i, (_, b) in enumerate(bits[:8])), bits))
                bits = []
    first = next(i for i, x in enumerate(items) if x[1] == "STOP") + 1
    spans, got, reading, after_start, bit = [], [], False, False, 150
    for item in items[first:]:
        if item[1] in ("START", "STOP"):
            after_start = item[1] == "START"
            continue
        _, value, b = item
        t0, t8, t9 = b[0][0] - bit / 2 + 20, b[8][0] - bit / 2 + 20, b[8][0] + bit / 2 + 20
        if after_start:
            reading = value & 1
            label = f"{value >> 1:02X} {'read' if reading else 'write'}"
            sender = CHIP
        else:
            sender = DEVICE if reading else CHIP
            label = f"{value:02X}" if reading else f"addr {value:02X}"
            if reading:
                got.append(value)
        spans.append((t0, t8, label, sender))
        ack_from = CHIP if sender == DEVICE else DEVICE
        spans.append((t8, t9, "N" if b[8][1] else "A", ack_from))
        after_start = False
    check(got == [0xDE, 0xAD, 0xBE], f"I2C bytes on the wire {got}")
    return "I2C", "400 kHz, reads 3 bytes back from an EEPROM (A = ACK, N = NACK)", \
        [("SCL", scl), ("SDA", sda)], spans, items[first][0], items[-1][0]


_usb = {}


def usb_run():
    if not _usb:
        dp, dm = (pin("usb_get_descriptor", "uio_in", b) for b in (2, 3))
        drives = signal("usb_get_descriptor", "uio_oe")
        line = [usbdec.symbol(a, b) for a, b in zip(dp, dm)]
        changes = [(c, line[c]) for c in range(1, len(line)) if line[c] != line[c - 1]]
        packets, part = [], []
        for c, s in changes:                         # cut the wire into packets at each EOP
            part.append((c, s))
            if s == "J" and len(part) > 1 and part[-2][1] == "0":
                packets.append(usbdec.decode(part))
                part = []
        check(all(p.ok for p in packets), f"USB {packets}")
        check([p.pid for p in packets] == ["SETUP", "DATA0", "ACK", "IN", "DATA1", "ACK"], f"USB {packets}")
        sent = {p.start for p in packets if drives[p.start]}
        _usb.update(dp=dp, dm=dm, packets=packets, sent=sent)
    return _usb


def usb_token():
    u = usb_run()
    p, bit = u["packets"][0], usbdec.BIT
    check(len(usbdec.wire_symbols(p.data)) == 32, "USB SETUP should have no stuffed bit")
    crc = p.data[2] >> 3
    cells = [(8, "SYNC", FRAME), (8, f"SETUP  {p.data[0]:02X}", CHIP), (7, f"address {p.fields['address']}", CHIP),
             (4, f"endp {p.fields['endpoint']}", CHIP), (5, f"CRC {crc:02X}", CHIP), (2, "end", FRAME)]
    spans, t = [], p.start
    for n, label, colour in cells:
        spans.append((t, t + n * bit, label, colour))
        t += n * bit
    return "USB low speed, one packet", "1.5 Mbit/s, the first packet of the exchange below", \
        [("D+", u["dp"]), ("D-", u["dm"])], spans, p.start, p.end


def usb_exchange():
    u = usb_run()
    spans = [(p.start, p.end, p.pid, CHIP if p.start in u["sent"] else DEVICE) for p in u["packets"]]
    return "USB low speed, whole exchange", "asks a device for its descriptor and gets the first 8 bytes", \
        [("D+", u["dp"]), ("D-", u["dm"])], spans, spans[0][0], spans[-1][1]


def can():
    w = pin("can_frame", "uo_out", 0)
    frames, problems = candec.decode_all(w, 120)
    f = frames[0]
    check(not problems and f.ident == 0x123 and f.data == bytes([0xDE, 0xAD, 0xBE, 0xEF]), f"CAN {problems}")
    armed = w.index(1)
    t0 = next(i for i in range(armed, len(w)) if w[i] == 0)
    sizes = [(1, "", FRAME), (11, f"ID {f.ident:03X}", CHIP), (3, "", FRAME), (4, f"len {f.dlc}", CHIP)]
    sizes += [(8, f"{b:02X}", CHIP) for b in f.data] + [(15, "CRC", CHIP)]
    spans, raw, run_length, last, value = [], 0, 0, None, []
    for n, label, colour in sizes:                       # count wire bits, stuffed ones included
        begin, left, got = raw, n, 0
        while left:
            b = w[t0 + raw * 120 + 60]
            stuffed = run_length == 5
            run_length = run_length + 1 if b == last else 1
            last = b
            raw += 1
            if not stuffed:
                got = (got << 1) | b
                left -= 1
        value.append(got)
        spans.append((t0 + begin * 120, t0 + raw * 120, label, colour))
    if run_length == 5:
        raw += 1
    check(value[1] == f.ident and bytes(value[4:8]) == f.data, "CAN fields")
    begin, label, colour = spans[-1][0], f"CRC {value[-1]:04X}", CHIP
    spans[-1] = (begin, spans[-1][1], label, colour)
    spans.append((t0 + raw * 120, t0 + (raw + 10) * 120, "ACK, end", FRAME))
    return "CAN 2.0", "500 kbit/s, ID 123 with 4 data bytes, bit stuffing and CRC done in firmware", \
        [("TXD", w)], spans, t0, t0 + (raw + 10) * 120


def manchester():
    w = pin("manchester_hello", "uo_out", 0)
    data, problems = manchesterdec.decode(w, 30)
    check(data == b"\x55\x55\xD5Hello\n" and not problems, f"Manchester {data} {problems}")
    t0, spans = manchesterdec.edges(w)[0][0], []
    for k, byte in enumerate(data[:6]):
        label = f"sync {byte:02X}" if k < 2 else f"start {byte:02X}" if k == 2 else f"'{chr(byte)}'  {byte:02X}"
        spans.append((t0 + k * 480, t0 + (k + 1) * 480, label, FRAME if k < 3 else CHIP))
    return "Manchester", "1 Mbit/s, sync bytes and the start of \"Hello\"", [("TX", w)], spans, t0, t0 + 6 * 480


def ws2812():
    w = pin("ws2812_strip", "uo_out", 0)
    data, problems = ws2812dec.decode(w)
    check(data == bytes([0, 255, 0, 255, 0, 0, 0, 0, 255]) and not problems, f"WS2812 {data} {problems}")
    found, spans = ws2812dec.pulses(w), []
    for k, name in enumerate(("green", "red", "blue")):
        spans.append((found[8 * k][0], found[8 * k + 8][0], f"{name} {data[k]:02X}", CHIP))
    return "WS2812 LED", "800 kbit/s, the first LED set to red", [("DIN", w)], spans, found[0][0], found[24][0]


# ---------------------------------------------------------------- drawing
def draw(ax, panel):
    title, note, traces, spans, start, end = panel
    margin = (end - start) * 0.012
    lo, hi = int(max(0, start - margin)), int(end + margin)
    n = len(traces)
    for row, (name, wave) in enumerate(traces):
        base = (n - 1 - row) * 1.45
        t, v = [lo], [wave[lo]]
        for c in range(lo + 1, min(hi, len(wave))):
            if wave[c] != wave[c - 1]:
                t.append(c)
                v.append(wave[c])
        t.append(hi)
        v.append(v[-1])
        ax.step([(c - start) / US for c in t], [base + x for x in v], where="post", color=TRACE, lw=1.1)
        ax.text(-0.012, base + 0.5, name, transform=ax.get_yaxis_transform(), ha="right", va="center",
                fontsize=9, color=INK)
    top = (n - 1) * 1.45 + 1.35
    for a, b, label, colour in spans:
        ax.broken_barh([((a - start) / US, (b - a) / US)], (top, 0.85), facecolor=colour, edgecolor="white", lw=1)
        ax.text(((a + b) / 2 - start) / US, top + 0.40, label, ha="center", va="center", fontsize=8.5, color=INK)
    ax.set_xlim((lo - start) / US, (hi - start) / US)
    ax.set_ylim(-0.25, top + 0.95)
    ax.set_yticks([])
    ax.tick_params(axis="x", labelsize=8.5, color="#888888", length=3, pad=2)
    for side in ("left", "right", "top"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#888888")
    ax.text(0, 1.06, title, transform=ax.transAxes, fontsize=11, fontweight="bold", color=INK, va="bottom")
    ax.text(1, 1.06, note, transform=ax.transAxes, fontsize=9, color="#555555", va="bottom", ha="right")


def closeup():
    """One instruction per clock: three bits of the 10 Mbit/s Manchester probe."""
    name = "manchester_fast_probe"
    w, pc, instr = pin(name, "uo_out", 7), signal(name, "pc"), signal(name, "instr")
    edge = next(i for i in range(1, len(w)) if w[i] != w[i - 1])
    check([w[edge + 6 * k + 1] * 2 + w[edge + 6 * k + 4] for k in range(8)] == [2, 1] * 4, "10 Mbit/s probe")
    start, n = edge - 1, 19                              # the OUT runs one cycle before its edge
    fig, ax = plt.subplots(figsize=(10, 2.7))
    fig.subplots_adjust(left=0.085, right=0.988, top=0.86, bottom=0.17)
    rows = {"clk": 4.5, "pc": 3.1, "instruction": 1.7, "uo[7]": 0.1}
    for label, y in rows.items():
        ax.text(-0.01, y + 0.45, label, transform=ax.get_yaxis_transform(), ha="right", va="center",
                fontsize=9, color=INK)
    ax.step([k / 2 for k in range(2 * n + 1)], [rows["clk"] + 0.9 * (1 - k % 2) for k in range(2 * n + 1)],
            where="post", color="#888888", lw=1)
    for k in range(n):
        c = start + k
        op = disasm.disassemble(instr[c]).split()[0]
        ax.broken_barh([(k, 1)], (rows["pc"], 0.9), facecolor=FRAME, edgecolor="white", lw=1)
        ax.broken_barh([(k, 1)], (rows["instruction"], 0.9), facecolor=CHIP if op == "out" else FRAME,
                       edgecolor="white", lw=1)
        ax.text(k + 0.5, rows["pc"] + 0.43, f"{pc[c]}", ha="center", va="center", fontsize=8.5, color=INK)
        ax.text(k + 0.5, rows["instruction"] + 0.43, op, ha="center", va="center", fontsize=8.5, color=INK)
    ax.step(range(n + 1), [rows["uo[7]"] + w[start + k] for k in range(n)] + [rows["uo[7]"] + w[start + n - 1]],
            where="post", color=TRACE, lw=1.5)
    ax.set_xlim(0, n)
    ax.set_ylim(-0.1, 5.6)
    ax.set_yticks([])
    ax.set_xticks(range(0, n + 1, 3))
    ax.tick_params(axis="x", labelsize=8.5, color="#888888", length=3, pad=2)
    for side in ("left", "right", "top"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#888888")
    ax.set_xlabel("clock cycle (16.7 ns each)", fontsize=9, color=INK)
    ax.text(0, 1.05, "One instruction per clock", transform=ax.transAxes, fontsize=11, fontweight="bold", color=INK)
    ax.text(1, 1.05, "three bits of Manchester code at 10 Mbit/s, 6 cycles per bit", transform=ax.transAxes,
            fontsize=9, color="#555555", ha="right")
    save(fig, "rtl_closeup.png")


def save(fig, name):
    path = os.path.join(IMG, name)
    fig.savefig(path, dpi=180, facecolor="white")
    print(f"wrote {os.path.relpath(path)}")


def main():
    if not os.path.exists(WAVES):
        raise SystemExit("no recording yet: cd test && make -B COCOTB_TEST_MODULES=record_waves")
    with open(WAVES) as f:
        RECORDED.update(json.load(f))
    os.makedirs(IMG, exist_ok=True)
    panels = [f() for f in (uart, spi, i2c, can, usb_token, usb_exchange, manchester, ws2812)]
    heights = [len(p[2]) * 1.45 + 1.1 for p in panels]
    fig, axes = plt.subplots(len(panels), 1, figsize=(10, 13.2), height_ratios=heights)
    fig.subplots_adjust(left=0.062, right=0.988, top=0.945, bottom=0.04, hspace=0.72)
    for ax, panel in zip(axes, panels):
        draw(ax, panel)
    axes[-1].set_xlabel("time (µs), each panel has its own scale", fontsize=9, color=INK)
    fig.legend(handles=[Patch(color=CHIP, label="sent by this chip"), Patch(color=DEVICE, label="sent by the other device"),
                        Patch(color=FRAME, label="framing")],
               loc="upper center", ncols=3, frameon=False, fontsize=9.5, bbox_to_anchor=(0.5, 0.998))
    save(fig, "waveforms.png")
    closeup()


if __name__ == "__main__":
    main()
