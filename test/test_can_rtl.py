"""CAN transmit firmware on the real CPU (RTL). The TXD pin is sampled every clock cycle, decoded
by the receiver model in tools/candec.py, and compared cycle for cycle with the instruction-level
simulator.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os
import random

import cocotb

import asm
import candec
import cangen
import sim
import uartdec
from test_cpu import run, start_clock

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def assemble_file(name):
    path = os.path.join(EXAMPLES, name)
    with open(path) as f:
        return asm.assemble(f.read(), path)[0]


def program_for(frames, tbit):
    return asm.assemble(cangen.program(frames, tbit), "<can>", base_dir=EXAMPLES)[0]


async def transmit_and_check(dut, words, tbit, expected_frames, bit=0):
    await start_clock(dut)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(2_000_000) == "halted"
    sim_wave = uartdec.waveform(cpu.pin_log, "POUT", bit, cpu.cycle + 1)

    rtl_wave = []
    s = await run(dut, words, max_cycles=cpu.cycle + 5,
                  probe=lambda cycle, d: rtl_wave.append((int(d.uo_out.value) >> bit) & 1))

    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    assert rtl_wave == sim_wave, "TXD differs from the simulator at cycle " + str(
        next(i for i, (a, b) in enumerate(zip(rtl_wave, sim_wave)) if a != b))
    found, problems = candec.decode_all(rtl_wave, tbit)
    assert problems == [], problems
    assert len(found) == len(expected_frames), f"decoded {len(found)} frames, expected {len(expected_frames)}"
    for got, want in zip(found, expected_frames):
        assert (got.ident, got.extended, got.rtr) == (want["ident"], want.get("extended", False), want.get("rtr", False)), (got, want)
        if not want.get("rtr", False):
            assert got.data == want["data"], (got, want)
    return len(rtl_wave)


@cocotb.test()
async def test_can_example_on_hardware(dut):
    frames = [dict(ident=0x123, data=bytes([0xDE, 0xAD, 0xBE, 0xEF])),
              dict(ident=0x1ABCDE12, data=b"\x01\x02", extended=True)]
    cycles = await transmit_and_check(dut, assemble_file("can_frame.asm"), 120, frames)
    dut._log.info(f"decoded a standard and an extended CAN frame from the real CPU after {cycles} cycles")


@cocotb.test()
async def test_can_worst_case_stuffing_on_hardware(dut):
    frames = [dict(ident=0x000, data=bytes(8)), dict(ident=0x7FF, data=bytes([0xFF] * 8)),
              dict(ident=0x555, data=bytes([0xAA] * 8))]
    for tbit in (60, 120):
        await transmit_and_check(dut, program_for(frames, tbit), tbit, frames)


@cocotb.test()
async def test_can_random_frames_and_remote_frame_on_hardware(dut):
    # a program holds about four frames (each 8 bits cost 3 words), so send them in groups
    rng = random.Random(5)
    frames = [dict(ident=rng.randrange(0x800), data=bytes(rng.randrange(256) for _ in range(rng.randrange(9))))
              for _ in range(6)]
    frames.append(dict(ident=0x1FFFFFFF, data=b"\x5A", extended=True))
    frames.append(dict(ident=0x555, data=b"", rtr=True, dlc=3))
    for i in range(0, len(frames), 3):
        await transmit_and_check(dut, program_for(frames[i:i + 3], 120), 120, frames[i:i + 3])


@cocotb.test()
async def test_can_stuff_bit_after_the_last_crc_bit_on_hardware(dut):
    idents = []
    for ident in range(0x800):
        body = candec.header_and_data(ident, b"")
        bits = body + candec.int_bits(candec.crc15(body), 15)
        if len(candec.stuff(bits)) == len(candec.stuff(bits[:-1])) + 2:
            idents.append(ident)
    frames = [dict(ident=i, data=b"") for i in idents[:4]]
    await transmit_and_check(dut, program_for(frames, 120), 120, frames)
