"""WS2812 firmware on the real CPU (RTL). The data pin is sampled every clock cycle, decoded
against the datasheet limits, and compared cycle for cycle with the instruction-level simulator.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os

import cocotb

import asm
import sim
import uartdec
import ws2812dec
from test_cpu import run, start_clock

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def assemble_file(name):
    path = os.path.join(EXAMPLES, name)
    with open(path) as f:
        return asm.assemble(f.read(), path)[0]


async def transmit_and_check(dut, words, expected):
    await start_clock(dut)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(1_000_000) == "halted"
    sim_wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)

    rtl_wave = []
    s = await run(dut, words, max_cycles=cpu.cycle + 5,
                  probe=lambda cycle, d: rtl_wave.append(int(d.uo_out.value) & 1))

    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    assert rtl_wave == sim_wave, "data pin differs from the simulator at cycle " + str(
        next(i for i, (a, b) in enumerate(zip(rtl_wave, sim_wave)) if a != b))
    for spec in (ws2812dec.CLASSIC, ws2812dec.NEWER):
        data, problems = ws2812dec.decode(rtl_wave, spec)
        assert problems == [], problems
        assert data == expected, f"decoded {data!r}, expected {expected!r}"
    return len(rtl_wave)


@cocotb.test()
async def test_ws2812_three_leds_on_hardware(dut):
    expected = bytes([0, 255, 0, 255, 0, 0, 0, 0, 255])
    cycles = await transmit_and_check(dut, assemble_file("ws2812_strip.asm"), expected)
    dut._log.info(f"three LED colours decoded from the real CPU's data pin under both limit sets ({cycles} cycles)")


@cocotb.test()
async def test_ws2812_all_byte_values_on_hardware(dut):
    for first in range(0, 256, 64):
        data = bytes(range(first, first + 64))
        lines = ["        .equ WS_BIT, 0", "        .equ WS_TBIT, 75", "        .equ WS_T0H, 20",
                 "        .equ WS_T1H, 48", "        wait 100"]
        for byte in data:
            lines += [f"        ldi r0, {byte}", "        call ws2812_byte"]
        lines += ["        call ws2812_latch", "        halt", '        .include "../firmware/ws2812.asm"']
        words, _ = asm.assemble("\n".join(lines) + "\n", "<ws2812>", base_dir=EXAMPLES)
        await transmit_and_check(dut, words, data)
