"""cocotb tests for the protocol emulator CPU: one test per instruction.

Run from the test folder:
    make -B -f Makefile.cpu

Each test loads a tiny program, runs it until HALT, then checks registers,
flags, pins, program counter and the exact number of cycles.
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

import isa
from isa import (
    PIN_IN, UIO_IN, POUT, UIO_OUT, UIO_DIR,
    nop, ret, halt, ldi, add, sub, and_, or_, xor, cmp_, mov, shl, shr,
    in_, out, setb, clrb, skipb, wait, djnz, jmp, bz, bnz, bc, call,
)


class State:
    """What the CPU looked like when it stopped."""

    def __init__(self, dut, cycles):
        raw = int(dut.regs.value)
        self.r = [(raw >> (8 * i)) & 0xFF for i in range(8)]
        self.z = int(dut.flag_z.value)
        self.c = int(dut.flag_c.value)
        self.pc = int(dut.pc.value)
        self.halted = int(dut.halted.value)
        self.uo = int(dut.uo_out.value)
        self.uio_out = int(dut.uio_out.value)
        self.uio_oe = int(dut.uio_oe.value)
        self.cycles = cycles


async def start_clock(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())


async def run(dut, program, ui_in=0, uio_in=0, max_cycles=3000, at=None, inputs=None, probe=None):
    """Reset the CPU, load the program, run until HALT and return a State.

    program is a list of words loaded from address 0. at is an optional dict
    {address: [words]} for code placed elsewhere (subroutines, jump targets).
    Unused memory holds jump-to-self, so running off the end of a program hangs.
    inputs, if given, is a function cycle -> (ui_in, uio_in) that sets the input pins
    for every cycle (cycle 0 is the first instruction), replacing ui_in and uio_in.
    probe, if given, is called as probe(cycle, dut) at the start and after every cycle,
    to record pins as they change. A write by the instruction in cycle k is seen at k + 1.
    """
    dut.rst_n.value = 0
    dut.imem_we.value = 0
    if inputs is not None:
        ui_in, uio_in = inputs(0)
    dut.ui_in.value = ui_in
    dut.uio_in.value = uio_in
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)

    # Fill all 256 words: the program and any extra chunks, and a jump-to-self
    # everywhere else. A program that runs into unused memory then hangs and
    # fails the test, instead of running leftovers from the previous test.
    image = {addr: isa.jmp(addr) for addr in range(256)}
    chunks = {0: program}
    if at:
        chunks.update(at)
    for start, words in chunks.items():
        for offset, word in enumerate(words):
            image[start + offset] = word
    for addr in range(256):
        dut.imem_we.value = 1
        dut.imem_waddr.value = addr
        dut.imem_wdata.value = image[addr]
        await FallingEdge(dut.clk)
    dut.imem_we.value = 0

    dut.rst_n.value = 1          # the next rising edge runs instruction 0
    cycles = 0
    if probe is not None:
        probe(0, dut)
    while not int(dut.halted.value):
        await FallingEdge(dut.clk)
        cycles += 1
        if probe is not None:
            probe(cycles, dut)
        if inputs is not None:
            dut.ui_in.value, dut.uio_in.value = inputs(cycles)
        assert cycles <= max_cycles, f"program did not halt within {max_cycles} cycles (pc={int(dut.pc.value)})"
    if hasattr(dut, "pc_copy_err"):
        assert int(dut.pc_copy_err.value) == 0, "a fetch PC copy differed from the PC during this program"
    return State(dut, cycles)


# Small program that leaves C = 1, Z = 0:  0 - 1 borrows.
SET_C = [ldi(6, 0), ldi(7, 1), cmp_(6, 7)]
# Leaves C = 0, Z = 1:  1 - 1.
SET_Z = [ldi(6, 1), ldi(7, 1), cmp_(6, 7)]
# Leaves C = 0, Z = 0:  2 - 1.
CLEAR_FLAGS = [ldi(6, 2), ldi(7, 1), cmp_(6, 7)]


# ------------------------------------------------------------------
# System
# ------------------------------------------------------------------

@cocotb.test()
async def test_nop(dut):
    await start_clock(dut)
    s = await run(dut, [nop(), nop(), ldi(0, 5), halt()])
    assert s.r[0] == 5
    assert s.cycles == 4, "NOP takes one cycle"
    assert (s.z, s.c) == (0, 0), "NOP leaves the flags alone"


@cocotb.test()
async def test_halt(dut):
    await start_clock(dut)
    s = await run(dut, [ldi(0, 1), halt(), ldi(0, 2)])
    assert s.halted == 1
    assert s.pc == 1, "pc stays on the HALT"
    for _ in range(10):
        await FallingEdge(dut.clk)
    assert int(dut.pc.value) == 1 and int(dut.halted.value) == 1, "stays halted"
    assert (int(dut.regs.value) & 0xFF) == 1, "nothing runs after HALT"


@cocotb.test()
async def test_reserved_opcodes_are_nop(dut):
    await start_clock(dut)
    program = [(op << 12) | 0x0FFF for op in (0xD, 0xE, 0xF)] + [0x000F, ldi(0, 9), halt()]
    s = await run(dut, program)
    assert s.r[0] == 9
    assert s.cycles == 6, "reserved opcodes and unknown system codes take one cycle each"


# ------------------------------------------------------------------
# Data
# ------------------------------------------------------------------

@cocotb.test()
async def test_ldi(dut):
    await start_clock(dut)
    s = await run(dut, [ldi(i, v) for i, v in enumerate([0, 1, 127, 128, 255, 0xA5, 0x5A, 42])] + [halt()])
    assert s.r == [0, 1, 127, 128, 255, 0xA5, 0x5A, 42]
    assert (s.z, s.c) == (0, 0), "LDI leaves the flags alone, even when loading 0"
    assert s.cycles == 9


@cocotb.test()
async def test_mov(dut):
    await start_clock(dut)
    s = await run(dut, SET_C + [ldi(0, 0x77), mov(1, 0), mov(2, 2), halt()])
    assert s.r[1] == 0x77 and s.r[0] == 0x77
    assert s.r[2] == 0, "MOV of a register onto itself changes nothing"
    assert (s.z, s.c) == (0, 1), "MOV leaves the flags alone"


# ------------------------------------------------------------------
# ALU
# ------------------------------------------------------------------

@cocotb.test()
async def test_add(dut):
    await start_clock(dut)
    cases = [  # a, b, result, Z, C
        (1, 2, 3, 0, 0),
        (200, 100, 44, 0, 1),      # carry out
        (255, 1, 0, 1, 1),         # wraps to zero: Z and C
        (0, 0, 0, 1, 0),
    ]
    for a, b, res, z, c in cases:
        s = await run(dut, [ldi(0, a), ldi(1, b), add(0, 1), halt()])
        assert (s.r[0], s.z, s.c) == (res, z, c), f"{a}+{b}: got {s.r[0]}, Z={s.z}, C={s.c}"


@cocotb.test()
async def test_sub(dut):
    await start_clock(dut)
    cases = [
        (5, 3, 2, 0, 0),
        (3, 5, 254, 0, 1),         # borrow
        (7, 7, 0, 1, 0),
        (0, 1, 255, 0, 1),
    ]
    for a, b, res, z, c in cases:
        s = await run(dut, [ldi(0, a), ldi(1, b), sub(0, 1), halt()])
        assert (s.r[0], s.z, s.c) == (res, z, c), f"{a}-{b}: got {s.r[0]}, Z={s.z}, C={s.c}"


@cocotb.test()
async def test_cmp(dut):
    await start_clock(dut)
    cases = [(5, 5, 1, 0), (5, 3, 0, 0), (3, 5, 0, 1)]
    for a, b, z, c in cases:
        s = await run(dut, [ldi(0, a), ldi(1, b), cmp_(0, 1), halt()])
        assert (s.z, s.c) == (z, c), f"cmp {a},{b}: Z={s.z}, C={s.c}"
        assert s.r[0] == a and s.r[1] == b, "CMP does not write a register"


@cocotb.test()
async def test_and(dut):
    await start_clock(dut)
    s = await run(dut, SET_C + [ldi(0, 0xF0), ldi(1, 0x3C), and_(0, 1), halt()])
    assert s.r[0] == 0x30 and s.z == 0
    assert s.c == 1, "AND leaves C alone"
    s = await run(dut, [ldi(0, 0xF0), ldi(1, 0x0F), and_(0, 1), halt()])
    assert s.r[0] == 0 and s.z == 1


@cocotb.test()
async def test_or(dut):
    await start_clock(dut)
    s = await run(dut, SET_C + [ldi(0, 0xF0), ldi(1, 0x3C), or_(0, 1), halt()])
    assert s.r[0] == 0xFC and s.z == 0
    assert s.c == 1, "OR leaves C alone"
    s = await run(dut, [ldi(0, 0), ldi(1, 0), or_(0, 1), halt()])
    assert s.r[0] == 0 and s.z == 1


@cocotb.test()
async def test_xor(dut):
    await start_clock(dut)
    s = await run(dut, SET_C + [ldi(0, 0xF0), ldi(1, 0x3C), xor(0, 1), halt()])
    assert s.r[0] == 0xCC and s.z == 0
    assert s.c == 1, "XOR leaves C alone"
    s = await run(dut, [ldi(0, 0x55), xor(0, 0), halt()])
    assert s.r[0] == 0 and s.z == 1, "x XOR x is zero"


@cocotb.test()
async def test_shl(dut):
    await start_clock(dut)
    s = await run(dut, [ldi(0, 0x81), shl(0), halt()])
    assert s.r[0] == 0x02 and s.c == 1, "top bit goes to C"
    s = await run(dut, [ldi(0, 0x40), shl(0), halt()])
    assert s.r[0] == 0x80 and s.c == 0
    s = await run(dut, SET_Z + [ldi(0, 0x01), shl(0), halt()])
    assert s.r[0] == 0x02 and s.z == 1, "SHL does not touch Z"


@cocotb.test()
async def test_shr(dut):
    await start_clock(dut)
    s = await run(dut, [ldi(0, 0x01), shr(0), halt()])
    assert s.r[0] == 0 and s.c == 1, "bottom bit goes to C"
    s = await run(dut, [ldi(0, 0x02), shr(0), halt()])
    assert s.r[0] == 0x01 and s.c == 0
    s = await run(dut, SET_Z + [ldi(0, 0x80), shr(0), halt()])
    assert s.r[0] == 0x40 and s.z == 1, "SHR does not touch Z"


# ------------------------------------------------------------------
# Pin I/O
# ------------------------------------------------------------------

@cocotb.test()
async def test_in(dut):
    await start_clock(dut)
    program = [
        ldi(7, 0xFF),
        in_(0, PIN_IN), in_(1, UIO_IN),
        ldi(2, 0x3C), out(POUT, 2), in_(2, POUT),          # read back an output register
        ldi(3, 0xF0), out(UIO_DIR, 3), in_(3, UIO_DIR),    # and the direction register
        in_(7, 9),                                          # unused port reads 0
        halt(),
    ]
    s = await run(dut, program, ui_in=0xA6, uio_in=0x0F)
    assert s.r[0] == 0xA6 and s.r[1] == 0x0F
    assert s.r[2] == 0x3C and s.r[3] == 0xF0
    assert s.r[7] == 0, "an unused port reads 0"


@cocotb.test()
async def test_out(dut):
    await start_clock(dut)
    program = [
        ldi(0, 0xA5), ldi(1, 0x0F), ldi(2, 0xF0), ldi(3, 0x99),
        out(POUT, 0), out(UIO_OUT, 1), out(UIO_DIR, 2),
        out(PIN_IN, 3),     # read-only port: ignored
        out(9, 3),          # unused port: ignored
        halt(),
    ]
    s = await run(dut, program, ui_in=0x12)
    assert s.uo == 0xA5 and s.uio_out == 0x0F and s.uio_oe == 0xF0
    assert s.r[0] == 0xA5, "OUT does not change the source register"


@cocotb.test()
async def test_setb(dut):
    await start_clock(dut)
    s = await run(dut, [setb(POUT, b) for b in (0, 3, 7)] + [halt()])
    assert s.uo == 0b1000_1001, "only the named bits are set"
    s = await run(dut, [ldi(0, 0xF0), out(POUT, 0), setb(POUT, 0), setb(POUT, 4), halt()])
    assert s.uo == 0xF1, "other bits are unchanged"
    s = await run(dut, [setb(UIO_DIR, 2), halt()])
    assert s.uio_oe == 0b0000_0100, "works on the direction register too"
    s = await run(dut, [setb(POUT, 5), halt()])
    assert s.cycles == 2, "SETB takes one cycle"


@cocotb.test()
async def test_clrb(dut):
    await start_clock(dut)
    s = await run(dut, [ldi(0, 0xFF), out(POUT, 0), clrb(POUT, 0), clrb(POUT, 7), halt()])
    assert s.uo == 0x7E, "only the named bits are cleared"
    s = await run(dut, [ldi(0, 0x00), out(POUT, 0), clrb(POUT, 3), halt()])
    assert s.uo == 0x00, "clearing a clear bit changes nothing"
    s = await run(dut, [ldi(0, 0xFF), out(UIO_OUT, 0), clrb(UIO_OUT, 1), halt()])
    assert s.uio_out == 0xFD


@cocotb.test()
async def test_skipb(dut):
    await start_clock(dut)
    # ui_in = 0b1010_0110: bit 1 is 1, bit 0 is 0
    taken_1 = [skipb(PIN_IN, 1, 1), ldi(5, 0xEE), halt()]
    s = await run(dut, taken_1, ui_in=0xA6)
    assert s.r[5] == 0, "bit is 1 and level is 1: next instruction is skipped"
    assert s.cycles == 2, "a taken SKIPB costs one cycle and skips the next instruction"

    taken_0 = [skipb(PIN_IN, 0, 0), ldi(5, 0xEE), halt()]
    s = await run(dut, taken_0, ui_in=0xA6)
    assert s.r[5] == 0, "bit is 0 and level is 0: skipped"

    not_taken = [skipb(PIN_IN, 0, 1), ldi(5, 0xEE), halt()]
    s = await run(dut, not_taken, ui_in=0xA6)
    assert s.r[5] == 0xEE, "bit is 0 but level is 1: not skipped"
    assert s.cycles == 3

    s = await run(dut, [skipb(UIO_IN, 7, 1), ldi(5, 0xEE), halt()], uio_in=0x80)
    assert s.r[5] == 0, "works on other ports too"


# ------------------------------------------------------------------
# Timing and control flow
# ------------------------------------------------------------------

@cocotb.test()
async def test_wait(dut):
    await start_clock(dut)
    for n, expected in [(0, 1), (1, 1), (2, 2), (5, 5), (255, 255)]:
        s = await run(dut, [wait(n), halt()])
        assert s.cycles == expected + 1, f"WAIT {n} should take {expected} cycle(s), run took {s.cycles - 1}"


@cocotb.test()
async def test_djnz(dut):
    await start_clock(dut)
    loop = [ldi(0, 4), ldi(1, 0), ldi(2, 1), add(1, 2), djnz(0, 3), halt()]
    s = await run(dut, loop)
    assert s.r[0] == 0 and s.r[1] == 4, "loop body ran 4 times"
    assert s.cycles == 12, "3 setup + 4 x (ADD + DJNZ) + HALT"

    s = await run(dut, [ldi(0, 0), djnz(0, 1), halt()])
    assert s.cycles == 258, "a counter of 0 wraps and runs 256 times"

    s = await run(dut, SET_C + [ldi(0, 1), djnz(0, 5), halt()])
    assert (s.z, s.c) == (0, 1), "DJNZ does not change the flags, even when the counter reaches 0"


@cocotb.test()
async def test_jmp(dut):
    await start_clock(dut)
    program = [jmp(3), ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 7), halt()]
    s = await run(dut, program)
    assert s.r[0] == 0 and s.r[1] == 7
    s = await run(dut, [jmp(10), halt()], at={10: [ldi(2, 3), jmp(1)]})
    assert s.r[2] == 3 and s.pc == 1, "jumps forward and backward"


# In the branch tests the flags are set by the first 3 instructions (addresses 0 to 2),
# the branch is at 3 and its target is the LDI R1 at address 6.

@cocotb.test()
async def test_bz(dut):
    await start_clock(dut)
    s = await run(dut, SET_Z + [bz(6), ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 1), halt()])
    assert s.r[0] == 0 and s.r[1] == 1, "taken when Z is set"
    s = await run(dut, CLEAR_FLAGS + [bz(6), ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 1), halt()])
    assert s.r[0] == 0xEE and s.r[1] == 1, "not taken when Z is clear"


@cocotb.test()
async def test_bnz(dut):
    await start_clock(dut)
    s = await run(dut, CLEAR_FLAGS + [bnz(6), ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 1), halt()])
    assert s.r[0] == 0 and s.r[1] == 1, "taken when Z is clear"
    s = await run(dut, SET_Z + [bnz(6), ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 1), halt()])
    assert s.r[0] == 0xEE and s.r[1] == 1, "not taken when Z is set"


@cocotb.test()
async def test_bc(dut):
    await start_clock(dut)
    s = await run(dut, SET_C + [bc(6), ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 1), halt()])
    assert s.r[0] == 0 and s.r[1] == 1, "taken when C is set"
    s = await run(dut, CLEAR_FLAGS + [bc(6), ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 1), halt()])
    assert s.r[0] == 0xEE and s.r[1] == 1, "not taken when C is clear"
    # condition code 3 is reserved: never taken
    reserved = (isa.OP_BR << 12) | (3 << 10) | 6
    s = await run(dut, SET_C + [reserved, ldi(0, 0xEE), ldi(0, 0xEE), ldi(1, 1), halt()])
    assert s.r[0] == 0xEE, "the reserved condition never jumps"


@cocotb.test()
async def test_call(dut):
    await start_clock(dut)
    # main calls a subroutine at 8, which adds 1 to R0 and returns
    main = [ldi(1, 1), ldi(0, 0), call(8), call(8), halt()]
    sub_inc = {8: [add(0, 1), ret()]}
    s = await run(dut, main, at=sub_inc)
    assert s.r[0] == 2 and s.pc == 4, "two calls, back at the HALT"

    # four levels of nesting (the full depth of the return stack)
    main = [ldi(1, 1), ldi(0, 0), call(20), halt()]
    levels = {
        20: [call(24), ret()],
        24: [call(28), ret()],
        28: [call(32), ret()],
        32: [add(0, 1), ret()],
    }
    s = await run(dut, main, at=levels)
    assert s.r[0] == 1 and s.pc == 3, "four nested calls return all the way back"


@cocotb.test()
async def test_ret(dut):
    await start_clock(dut)
    # the same subroutine called from different places returns to the right one each time
    main = [ldi(1, 1), ldi(0, 0), call(10), ldi(2, 5), call(10), ldi(3, 6), halt()]
    s = await run(dut, main, at={10: [add(0, 1), ret()]})
    assert s.r[0] == 2 and s.r[2] == 5 and s.r[3] == 6
    assert s.cycles == 11, "every instruction, CALL and RET included, takes one cycle"

    # a subroutine that calls another one
    main = [ldi(1, 1), ldi(0, 0), call(10), halt()]
    s = await run(dut, main, at={10: [call(14), call(14), ret()], 14: [add(0, 1), ret()]})
    assert s.r[0] == 2 and s.pc == 3


# ------------------------------------------------------------------
# Input synchronizer
# ------------------------------------------------------------------

@cocotb.test()
async def test_input_pins_pass_through_two_flip_flops(dut):
    """A pin that changes at any moment of a cycle must not reach the CPU before two clock edges.
    Without this, SKIPB on a changing pin could load different values into the copies of the PC."""
    await start_clock(dut)
    dut.rst_n.value = 0
    io = dut.ports_i
    for pin, s1, s2 in ((dut.ui_in, io.ui_s1, io.ui_s2), (dut.uio_in, io.uio_s1, io.uio_s2)):
        pin.value = 0x00
        for _ in range(3):
            await FallingEdge(dut.clk)
        pin.value = 0xFF                                  # changes in the middle of a cycle
        await Timer(1, unit="ns")
        assert (int(s1.value), int(s2.value)) == (0x00, 0x00), "a pin reached the CPU without a clock edge"
        await FallingEdge(dut.clk)
        assert (int(s1.value), int(s2.value)) == (0xFF, 0x00)
        await FallingEdge(dut.clk)
        assert (int(s1.value), int(s2.value)) == (0xFF, 0xFF)
    got = await run(dut, [wait(20), in_(0, PIN_IN), in_(1, UIO_IN), halt()],
                    inputs=lambda c: (c, 100 + c))
    assert got.r[:2] == [18, 119], "a read must return the pins of two cycles earlier"
