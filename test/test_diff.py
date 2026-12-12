"""Hardware vs simulator: random programs run on the real CPU (RTL) and on
tools/sim.py. After each run the registers, flags, pc, output pins and the exact
cycle count must be identical.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import random
from collections import Counter

import cocotb

import asm
import disasm
import progfuzz
import sim
from test_cpu import run, start_clock

SEED = 20270118
PROGRAMS = 400
MAX_CYCLES = 3000
ALL_MNEMONICS = set(asm.INSTRUCTIONS)


def describe(image):
    lines = []
    for addr, word in enumerate(image):
        if word != (0xA000 | addr):            # skip the jump-to-self filler
            lines.append(f"  {addr:03d}  {word:04x}  {disasm.disassemble(word)}")
    return "\n".join(lines)


def compare(index, image, cpu, s, label):
    expected = {
        "regs": cpu.regs, "z": cpu.z, "c": cpu.c, "pc": cpu.pc,
        "uo": cpu.pout, "uio_out": cpu.uout, "uio_oe": cpu.udir, "cycles": cpu.cycle,
    }
    actual = {
        "regs": s.r, "z": s.z, "c": s.c, "pc": s.pc,
        "uo": s.uo, "uio_out": s.uio_out, "uio_oe": s.uio_oe, "cycles": s.cycles,
    }
    assert actual == expected, (
        f"{label} program {index} differs\n  simulator: {expected}\n  hardware:  {actual}\n"
        f"program:\n{describe(image)}")


async def fuzz(dut, label, make_inputs):
    await start_clock(dut)
    rng = random.Random(SEED)
    compared, dropped, executed = 0, 0, Counter()

    for index in range(PROGRAMS):
        image = progfuzz.random_image(rng)
        inputs = make_inputs(rng)
        cpu = sim.CPU(image, inputs=inputs, strict=True)
        cpu.trace = []
        try:
            reason = cpu.run(MAX_CYCLES)
        except sim.SimError:
            reason = "error"
        if reason != "halted":
            dropped += 1                       # loops forever, runs off the end, etc.
            continue
        for line in cpu.trace:
            executed[line.split()[3]] += 1
        s = await run(dut, image, inputs=inputs, max_cycles=cpu.cycle + 5)
        compare(index, image, cpu, s, label)
        compared += 1

    dut._log.info(f"{label}: {compared} programs matched the simulator, {dropped} dropped")
    dut._log.info("instructions executed: " + ", ".join(f"{m}={executed[m]}" for m in sorted(executed)))
    assert compared >= PROGRAMS * 0.6, f"only {compared} of {PROGRAMS} programs usable: the generator is too wild"
    missing = [m for m in ALL_MNEMONICS if executed[m] < 20]
    assert not missing, f"the fuzzer barely exercised: {missing}"


@cocotb.test()
async def test_random_programs_constant_inputs(dut):
    def make_inputs(rng):
        value = (rng.randrange(256), rng.randrange(256))
        return lambda cycle: value
    await fuzz(dut, "constant inputs", make_inputs)


@cocotb.test()
async def test_random_programs_inputs_change_over_time(dut):
    """Input pins toggle while the program runs, so the exact cycle each IN or
    SKIPB samples its pin on has to match between hardware and simulator."""
    def make_inputs(rng):
        ui, uio = rng.randrange(256), rng.randrange(256)
        flip_ui, flip_uio = rng.randrange(256), rng.randrange(256)
        period = rng.randint(2, 11)
        return lambda cycle: ((ui ^ flip_ui, uio ^ flip_uio) if (cycle // period) & 1 else (ui, uio))
    await fuzz(dut, "time-varying inputs", make_inputs)
