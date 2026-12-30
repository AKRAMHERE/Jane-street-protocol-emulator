"""Independent PS/2 device stimulus against the actual CPU RTL."""
import os
import cocotb
import asm
from test_cpu import run, start_clock

ROOT = os.path.dirname(os.path.dirname(__file__))
FIRMWARE = os.path.join(ROOT, "firmware", "ps2_rx.asm")
CLK, DATA = 0, 1
HALF = 1800  # 16.67 kHz PS/2 clock

def frame(byte, parity_flip=False, bad_start=False, bad_stop=False):
    bits = [0 if not bad_start else 1]
    bits += [(byte >> i) & 1 for i in range(8)]
    parity = 1 ^ (sum(bits[1:9]) & 1)
    bits += [parity ^ int(parity_flip), 0 if bad_stop else 1]
    # Idle high; data changes while clock is high and is sampled on falling edge.
    levels = [(1 << CLK) | (1 << DATA)] * 100
    for bit in bits:
        levels += [(1 << CLK) | (bit << DATA)] * HALF
        levels += [(bit << DATA)] * HALF
    levels += [(1 << CLK) | (1 << DATA)] * 100
    return levels

async def execute(dut, levels):
    with open(FIRMWARE) as f:
        words = asm.assemble(f.read(), FIRMWARE)[0]
    def pins(cycle):
        return ((levels[cycle] if cycle < len(levels) else 3), 0)
    return await run(dut, words, max_cycles=50000, inputs=pins)

@cocotb.test()
async def test_ps2_scan_code_patterns(dut):
    await start_clock(dut)
    for value in (0x00, 0xFF, 0x1C, 0xF0, 0xE0, 0xA5, 0x5A, 0x81):
        s = await execute(dut, frame(value))
        assert s.r[0] == value, f"received 0x{s.r[0]:02X}, expected 0x{value:02X}"
        assert s.uio_out & 1 == 0, f"valid frame 0x{value:02X} rejected"

@cocotb.test()
async def test_ps2_bad_parity_rejected(dut):
    await start_clock(dut)
    s = await execute(dut, frame(0x5A, parity_flip=True))
    assert s.uio_out & 1 == 1, "bad parity was accepted"

@cocotb.test()
async def test_ps2_bad_start_rejected(dut):
    await start_clock(dut)
    s = await execute(dut, frame(0x31, bad_start=True))
    assert s.uio_out & 1 == 1, "bad start bit was accepted"

@cocotb.test()
async def test_ps2_bad_stop_rejected(dut):
    await start_clock(dut)
    s = await execute(dut, frame(0x31, bad_stop=True))
    assert s.uio_out & 1 == 1, "bad stop bit was accepted"
