"""Manchester firmware on the real CPU (RTL). The signal pin is sampled every clock cycle,
decoded, and compared cycle for cycle with the instruction-level simulator.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os
import random

import cocotb

import asm
import manchesterdec
import sim
import uartdec
from test_cpu import run, start_clock

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")
SYNC = bytes([0x55, 0x55, 0xD5])


def assemble_file(name):
    path = os.path.join(EXAMPLES, name)
    with open(path) as f:
        return asm.assemble(f.read(), path)[0]


def program_for(data, half):
    lines = ["        .equ MAN_BIT, 0", f"        .equ MAN_HALF, {half}", "        wait 100"]
    for byte in data:
        lines += [f"        ldi r0, {byte}", "        call manchester_tx"]
    lines += ["        wait 5", "        clrb POUT, MAN_BIT", "        halt",
              '        .include "../firmware/manchester_tx.asm"']
    return asm.assemble("\n".join(lines) + "\n", "<manchester>", base_dir=EXAMPLES)[0]


async def transmit_and_check(dut, words, half, expected, bit=0):
    await start_clock(dut)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(1_000_000) == "halted"
    sim_wave = uartdec.waveform(cpu.pin_log, "POUT", bit, cpu.cycle + 1)

    rtl_wave = []
    s = await run(dut, words, max_cycles=cpu.cycle + 5,
                  probe=lambda cycle, d: rtl_wave.append((int(d.uo_out.value) >> bit) & 1))

    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    assert rtl_wave == sim_wave, "signal pin differs from the simulator at cycle " + str(
        next(i for i, (a, b) in enumerate(zip(rtl_wave, sim_wave)) if a != b))
    data, problems = manchesterdec.decode(rtl_wave, half)
    assert problems == [], problems
    assert data[:len(expected)] == expected, f"decoded {data!r}, expected {expected!r}"
    return len(rtl_wave)


@cocotb.test()
async def test_manchester_hello_on_hardware(dut):
    cycles = await transmit_and_check(dut, assemble_file("manchester_hello.asm"), 30, SYNC + b"Hello\n")
    dut._log.info(f"decoded sync + 'Hello\\n' as Manchester from the real CPU after {cycles} cycles")


@cocotb.test()
async def test_manchester_speeds_on_hardware(dut):
    rng = random.Random(7)
    data = SYNC + bytes(rng.randrange(256) for _ in range(30))
    for half in (8, 9, 30, 256):
        await transmit_and_check(dut, program_for(data, half), half, data)


@cocotb.test()
async def test_manchester_10_mbit_probe_on_hardware(dut):
    cycles = await transmit_and_check(dut, assemble_file("manchester_fast_probe.asm"), 3, b"\x55", bit=7)
    dut._log.info(f"one Manchester byte at 6 cycles per bit decoded from uo[7] of the real CPU ({cycles} cycles)")
