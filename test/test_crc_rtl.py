"""CRC firmware on the real CPU (RTL), against the CRC reference model and the simulator.

Every program runs on the hardware and on tools/sim.py, and the two must end in exactly the
same state (all eight registers, flags, pins) after exactly the same number of cycles. The CRC
values themselves are checked against tools/crcref.py.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os
import random

import cocotb

import asm
import crcref
import sim
from test_cpu import run, start_clock

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")
P = crcref.PARAMS


def assemble(source):
    return asm.assemble(source, "<crc>", base_dir=EXAMPLES)[0]


async def both(dut, source, max_cycles=20_000):
    """Run on the RTL and on the simulator, require identical results. Returns the RTL state."""
    await start_clock(dut)
    words = assemble(source)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(max_cycles) == "halted"
    s = await run(dut, words, max_cycles=max_cycles)
    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    assert s.r == cpu.regs, f"registers differ: hardware {s.r}, simulator {cpu.regs}"
    assert (s.z, s.c) == (cpu.z, cpu.c), "flags differ"
    assert (s.uo, s.uio_out) == (cpu.pout, cpu.uout), "output pins differ"
    return s


def crc16_source(data, poly_hi=0xA0, poly_lo=0x01, init=0xFFFF):
    lines = [f".equ CRC16R_POLY_HI, {poly_hi}", f".equ CRC16R_POLY_LO, {poly_lo}",
             f"ldi r1, {init & 0xFF}", f"ldi r2, {init >> 8}", "ldi r6, 0x6C", "ldi r7, 0x37"]
    for byte in data:
        lines += [f"ldi r0, {byte}", "call crc16r_byte"]
    return "\n".join(lines + ["halt", '.include "../firmware/crc16r.asm"'])


@cocotb.test()
async def test_crc_demo_on_hardware(dut):
    """The example: a USB token CRC-5 and the CRC-16 of a GET_DESCRIPTOR request."""
    path = os.path.join(EXAMPLES, "crc_demo.asm")
    with open(path) as f:
        source = f.read()
    await start_clock(dut)
    words = asm.assemble(source, path)[0]
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(100_000) == "halted"
    s = await run(dut, words, max_cycles=100_000)
    assert s.r == cpu.regs and s.cycles == cpu.cycle
    assert (s.r[1], s.r[2]) == (0xDD, 0x94), "USB data CRC of 80 06 00 01 00 00 40 00"
    assert s.r[6] == crcref.crc_bits(P["CRC-5/USB"], [((5 | (3 << 7)) >> i) & 1 for i in range(11)])
    assert (s.uo, s.uio_out) == (0xDD, 0x94)
    dut._log.info(f"demo: token CRC-5 {s.r[6]:#04x}, data CRC-16 bytes DD 94, {s.cycles} cycles")


@cocotb.test()
async def test_crc16_check_values_on_hardware(dut):
    """The published check value of each 16-bit variant, on the real CPU."""
    for name, init_reflected in (("CRC-16/USB", 0xFFFF), ("CRC-16/ARC", 0), ("CRC-16/MODBUS", 0xFFFF),
                                 ("CRC-16/KERMIT", 0)):
        poly = crcref.reflect(P[name][1], 16)
        s = await both(dut, crc16_source(b"123456789", poly >> 8, poly & 0xFF, init_reflected))
        got = (s.r[1] | (s.r[2] << 8)) ^ P[name][5]
        assert got == crcref.CHECK[name], f"{name}: {got:#06x}, expected {crcref.CHECK[name]:#06x}"


@cocotb.test()
async def test_crc16_random_messages_on_hardware(dut):
    rng = random.Random(11)
    for _ in range(12):
        data = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 14)))
        s = await both(dut, crc16_source(data))
        assert s.r[1] | (s.r[2] << 8) == crcref.crc(P["CRC-16/USB"], data) ^ 0xFFFF, data.hex()
        assert (s.r[6], s.r[7]) == (0x6C, 0x37), "r6 and r7 untouched"


@cocotb.test()
async def test_crc16_random_polynomials_on_hardware(dut):
    rng = random.Random(12)
    for _ in range(10):
        poly, init = rng.randrange(1, 0x10000) | 1, rng.randrange(0x10000)
        data = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 6)))
        r = crcref.reflect(poly, 16)
        s = await both(dut, crc16_source(data, r >> 8, r & 0xFF, crcref.reflect(init, 16)))
        assert s.r[1] | (s.r[2] << 8) == crcref.crc((16, poly, init, True, True, 0), data), (hex(poly), hex(init))


@cocotb.test()
async def test_usb_token_crc5_on_hardware(dut):
    rng = random.Random(13)
    fields = [0, 0x7FF, 0x400, 0x080, 0x07F, 5 | (3 << 7)] + [rng.randrange(2048) for _ in range(40)]
    for field in fields:
        source = f"""
            .equ CRC8R_POLY, 0x14
            ldi r1, 0x1F
            ldi r0, {field & 0xFF}
            ldi r2, 8
            call crc8r_bits
            ldi r0, {field >> 8}
            ldi r2, 3
            call crc8r_bits
            halt
            .include "../firmware/crc8r.asm"
        """
        s = await both(dut, source)
        expected = crcref.crc_bits(P["CRC-5/USB"], [(field >> i) & 1 for i in range(11)])
        assert s.r[1] ^ 0x1F == expected, f"field {field:#05x}: {s.r[1] ^ 0x1F:#04x}, expected {expected:#04x}"


@cocotb.test()
async def test_every_bit_count_on_hardware(dut):
    """crc8r_bits with 1 to 8 bits, so the count loop is checked on the hardware at each length."""
    for n in range(1, 9):
        data = (0xA5 >> (8 - n)) & ((1 << n) - 1)
        source = f"""
            .equ CRC8R_POLY, 0x8C
            ldi r1, 0x3B
            ldi r0, {data}
            ldi r2, {n}
            call crc8r_bits
            halt
            .include "../firmware/crc8r.asm"
        """
        s = await both(dut, source)
        assert s.r[1] == crcref.crc_bits((8, 0x31, crcref.reflect(0x3B, 8), True, True, 0),
                                         [(data >> i) & 1 for i in range(n)]), n


@cocotb.test()
async def test_crc8_smbus_pec_on_hardware(dut):
    rng = random.Random(14)
    for data in (b"123456789", bytes([0xB4, 0x05, 0xB5, 0x12, 0x34])) + tuple(
            bytes(rng.randrange(256) for _ in range(rng.randrange(1, 8))) for _ in range(8)):
        lines = [".equ CRC8M_POLY, 7", "ldi r1, 0", "ldi r6, 0x66", "ldi r7, 0x77"]
        for byte in data:
            lines += [f"ldi r0, {byte}", "call crc8m_byte"]
        lines += ["halt", '.include "../firmware/crc8m.asm"']
        s = await both(dut, "\n".join(lines))
        assert s.r[1] == crcref.crc(P["CRC-8/SMBUS"], data), data.hex()
        assert (s.r[6], s.r[7]) == (0x66, 0x77)
