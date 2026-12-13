"""UART receive firmware on the real CPU (RTL). A host sender drives ui_in[0] with UART
frames. Every output pin is recorded each cycle and compared cycle for cycle with the
instruction-level simulator running the same input waveform.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import cocotb

import asm
import sim
import uartdec
from test_cpu import run, start_clock
from test_uart_rx import CAPTURE, EXAMPLES, T, events, frames_back_to_back, good

ECHO3 = """
        .equ RX_BIT, 0
        .equ TX_BIT, 0
        setb POUT, TX_BIT
        ldi  r5, 3
main:   call uart_rx
        bc   main
        call uart_tx
        djnz r5, main
        halt
        .include "../firmware/uart_rx.asm"
        .include "../firmware/uart_tx.asm"
"""


def values(pin_log, name, length):
    """Per-cycle value of a whole output register from the simulator's pin_log."""
    out, current, i = [0] * length, 0, 0
    changes = [(c, v) for c, n, v in pin_log if n == name]
    for cycle in range(length):
        while i < len(changes) and changes[i][0] <= cycle:
            current = changes[i][1]
            i += 1
        out[cycle] = current
    return out


async def compare_with_simulator(dut, source, levels):
    """Run the program on the simulator and on the RTL with the same RX line. Returns the
    simulator CPU after checking that the RTL took the same cycles and drove the same pins."""
    await start_clock(dut)
    words = asm.assemble(source, "<rx>", base_dir=EXAMPLES)[0]

    def line_at(cycle):
        return (levels[cycle] if cycle < len(levels) else 1, 0)

    cpu = sim.CPU(words, inputs=line_at, strict=True)
    assert cpu.run(3_000_000) == "halted"
    n = cpu.cycle + 1
    sim_uo, sim_uio = values(cpu.pin_log, "POUT", n), values(cpu.pin_log, "UIO_OUT", n)

    rtl_uo, rtl_uio = [], []

    def probe(cycle, d):
        rtl_uo.append(int(d.uo_out.value))
        rtl_uio.append(int(d.uio_out.value))

    s = await run(dut, words, max_cycles=cpu.cycle + 5, inputs=line_at, probe=probe)
    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    for name, a, b in (("uo_out", rtl_uo, sim_uo), ("uio_out", rtl_uio, sim_uio)):
        assert a[:n] == b, f"{name} differs from the simulator at cycle " + str(
            next(i for i, (x, y) in enumerate(zip(a, b)) if x != y))
    return cpu


@cocotb.test()
async def test_receive_hello_on_hardware(dut):
    data = b"Hello\n"
    frames, end = frames_back_to_back(data, gap_bits=2)
    cpu = await compare_with_simulator(dut, CAPTURE.format(count=len(data)), uartdec.line(frames, end + 100))
    assert events(cpu) == good(data)


@cocotb.test()
async def test_receive_back_to_back_on_hardware(dut):
    data = bytes([0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE, 0x0F, 0xF0, 0x33, 0xCC])
    frames, end = frames_back_to_back(data)                      # no gap at all
    cpu = await compare_with_simulator(dut, CAPTURE.format(count=len(data)), uartdec.line(frames, end + 100))
    assert events(cpu) == good(data)


@cocotb.test()
async def test_receive_with_bad_input_on_hardware(dut):
    """A glitch, a framing error, a break and good bytes, in one run."""
    t = T
    frames = [(3000, 0x41, 0),                         # framing error
              (3000 + round(12 * t), 0x42),            # good
              (30_000, 0x43)]                          # good, after the break below
    low = [(1000, 1100),                               # glitch before the first frame
           (3000 + round(25 * t), 3000 + round(40 * t))]   # break (stop low), then the line goes high
    levels = uartdec.line(frames, 40_000, low=low)
    cpu = await compare_with_simulator(dut, CAPTURE.format(count=4), levels)
    got = events(cpu)
    assert got[0] == ("bad", 0x41) and got[1] == ("good", 0x42), got
    assert got[2][0] == "bad" and got[3] == ("good", 0x43), got


@cocotb.test()
async def test_receive_off_baud_rate_on_hardware(dut):
    data = bytes([0x00, 0xFF, 0x55, 0xAA])
    for scale in (0.96, 1.04):
        frames, end = frames_back_to_back(data, t=T * scale, gap_bits=1)
        cpu = await compare_with_simulator(dut, CAPTURE.format(count=len(data)),
                                           uartdec.line(frames, end + 100, t=T * scale))
        assert events(cpu) == good(data), f"scale {scale}: {events(cpu)}"


@cocotb.test()
async def test_echo_on_hardware(dut):
    data = b"Hi!"
    frames, end = frames_back_to_back(data, first=2000, gap_bits=12)
    levels = uartdec.line(frames, end + 8000)
    cpu = await compare_with_simulator(dut, ECHO3, levels)
    wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)
    echoed, problems = uartdec.decode(wave)
    assert problems == [], problems
    assert echoed == data, f"echoed {echoed!r}"
