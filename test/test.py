"""Tests of the Tiny Tapeout top module: the real pins, the way the chip is used.

Every test loads its program through the three boot pins (ui[5], ui[6], ui[7]) and
then looks only at uo_out, uio_out and uio_oe. Nothing reaches inside the design.

Run from the test folder:  make -B
"""

import os
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

import asm      # noqa: E402
import boot     # noqa: E402
import isa      # noqa: E402
import uartdec  # noqa: E402

EXAMPLES = os.path.join(HERE, "..", "examples")


def assemble_file(name):
    path = os.path.join(EXAMPLES, name)
    with open(path) as f:
        return asm.assemble(f.read(), path)[0]


async def start(dut):
    """Clock, reset, quiet pins."""
    dut._log.info("Start")
    if os.environ.get("GATES") == "yes":
        # Gate-level run: start every flip-flop at a random 0 or 1, as real silicon does.
        import glinit
        netlist = os.environ.get("GL_NETLIST", os.path.join(HERE, "gate_level_netlist.v"))
        n = glinit.randomise(dut, netlist, seed=int(os.environ.get("GL_SEED", "1")))
        if n:
            dut._log.info("gate level: random power-up value on %d flops", n)
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    for _ in range(3):
        await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def load(dut, words, other=0, period=8):
    """Shift a program in over the boot pins, one sample per clock cycle."""
    for c, d, e in boot.waveform(words, period=period, tail=6):
        dut.ui_in.value = boot.pin_byte(c, d, e, other)
        await FallingEdge(dut.clk)


@cocotb.test()
async def test_hello_over_the_pins(dut):
    """Load the UART example through the boot pins and decode 'Hello' from uo[0]."""
    await start(dut)
    await load(dut, assemble_file("uart_hello.asm"))
    wave = []
    for _ in range(6 * 10 * 521 + 400):
        wave.append(int(dut.uo_out.value) & 1)
        await FallingEdge(dut.clk)
    data, problems = uartdec.decode(wave)
    assert problems == [], problems
    assert data == b"Hello\n", f"decoded {data!r}"
    dut._log.info("decoded %r from uo[0]", data)


@cocotb.test()
async def test_output_pins_and_direction(dut):
    """POUT drives uo_out. UIO_DIR drives uio_oe and UIO_OUT drives uio_out."""
    await start(dut)
    program = [
        isa.ldi(0, 0x3C), isa.out(isa.POUT, 0),
        isa.ldi(1, 0x0F), isa.out(isa.UIO_DIR, 1),
        isa.ldi(2, 0xA5), isa.out(isa.UIO_OUT, 2),
        isa.halt(),
    ]
    await load(dut, program)
    for _ in range(40):
        await FallingEdge(dut.clk)
    assert int(dut.uo_out.value) == 0x3C
    assert int(dut.uio_oe.value) == 0x0F
    assert int(dut.uio_out.value) == 0xA5


@cocotb.test()
async def test_program_reads_input_pins(dut):
    """The program sees ui[4:0] and uio_in, and the boot pins do not disturb them."""
    await start(dut)
    program = [
        isa.in_(1, isa.PIN_IN), isa.in_(2, isa.UIO_IN),
        isa.out(isa.POUT, 1), isa.out(isa.UIO_OUT, 2),
        isa.ldi(3, 0xFF), isa.out(isa.UIO_DIR, 3),
        isa.halt(),
    ]
    dut.uio_in.value = 0x96
    await load(dut, program, other=0x15)
    for _ in range(40):
        await FallingEdge(dut.clk)
    uo = int(dut.uo_out.value)
    assert uo == 0x15, f"uo_out={uo:#04x}"
    assert int(dut.uio_out.value) == 0x96
    assert int(dut.uio_oe.value) == 0xFF


@cocotb.test()
async def test_reset_silences_every_pin(dut):
    """While rst_n is low every output is low and every uio pin is an input."""
    await start(dut)
    program = [
        isa.ldi(0, 0xFF), isa.out(isa.POUT, 0), isa.out(isa.UIO_OUT, 0), isa.out(isa.UIO_DIR, 0),
        isa.jmp(4),
    ]
    await load(dut, program)
    for _ in range(40):
        await FallingEdge(dut.clk)
    assert int(dut.uo_out.value) == 0xFF and int(dut.uio_oe.value) == 0xFF
    dut.rst_n.value = 0
    for _ in range(4):
        await FallingEdge(dut.clk)
    assert int(dut.uo_out.value) == 0, "uo_out not cleared by reset"
    assert int(dut.uio_oe.value) == 0, "uio pins still drive during reset"
    assert int(dut.uio_out.value) == 0, "uio_out not cleared by reset"
    dut.rst_n.value = 1
    for _ in range(40):
        await FallingEdge(dut.clk)
    assert int(dut.uo_out.value) == 0xFF, "the program did not restart after reset"
