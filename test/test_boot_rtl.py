"""The program loader on the real RTL: programs are loaded through the three boot pins
and then run. Nothing here writes the instruction memory directly.

Run from the test folder:  make -B -f Makefile.emu
"""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

import asm
import boot
import isa
import sim
import uartdec

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def assemble(source):
    return asm.assemble(source, "<test>", base_dir=EXAMPLES)[0]


def assemble_file(name):
    path = os.path.join(EXAMPLES, name)
    with open(path) as f:
        return asm.assemble(f.read(), path)[0]


async def start(dut, ui=0, uio=0):
    """Clock, reset, quiet pins."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst_n.value = 0
    dut.ui_in.value = ui
    dut.uio_in.value = uio
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def drive(dut, wave, other=0, watch=None):
    """Put a boot waveform on the pins, one sample per clk cycle.

    watch, if given, is called as watch(cycle, dut) after every cycle.
    """
    for cycle, (c, d, e) in enumerate(wave):
        dut.ui_in.value = boot.pin_byte(c, d, e, other)
        await FallingEdge(dut.clk)
        if watch is not None:
            watch(cycle, dut)


async def load(dut, words, period=8, other=0, pad=True, watch=None, tail=6):
    await drive(dut, boot.waveform(words, period=period, tail=tail, pad=pad), other, watch)


async def run_until_halt(dut, limit=20000):
    for n in range(limit):
        if int(dut.halted.value):
            return n
        await FallingEdge(dut.clk)
    raise AssertionError(f"did not halt within {limit} cycles, pc={int(dut.pc.value)}")


def reg(dut, n):
    return (int(dut.regs.value) >> (8 * n)) & 0xFF


# ----------------------------------------------------------------------
@cocotb.test()
async def test_loaded_program_runs(dut):
    await start(dut)
    await load(dut, [isa.ldi(1, 0x5A), isa.ldi(2, 0xA5), isa.add(1, 2), isa.halt()])
    await run_until_halt(dut)
    assert reg(dut, 1) == 0xFF and reg(dut, 2) == 0xA5
    assert int(dut.pc.value) == 3


@cocotb.test()
async def test_cpu_is_held_in_reset_while_loading(dut):
    """A program that would drive pins at once must stay silent until the load ends."""
    await start(dut)
    seen = {"loading": 0, "pins": 0, "pc": 0, "prev": 0}

    def watch(cycle, d):
        # `loading` rises one clock edge before the reset takes effect, and boot_en reaches
        # the loader through the 2-flop synchronizer: only look at cycles where the previous
        # cycle was also loading.
        now = int(d.loading.value)
        was, seen["prev"] = seen["prev"], now
        if now and was:
            seen["loading"] += 1
            if int(d.uo_out.value) or int(d.uio_oe.value) or int(d.uio_out.value):
                seen["pins"] += 1
            if int(d.pc.value) != 0:
                seen["pc"] += 1

    words = [isa.ldi(0, 0xFF), isa.out(isa.POUT, 0), isa.out(isa.UIO_DIR, 0), isa.out(isa.UIO_OUT, 0), isa.halt()]
    await load(dut, words, watch=watch)
    assert seen["loading"] > 1000, "loading was not high during the load"
    assert seen["pins"] == 0, "output pins moved while loading"
    assert seen["pc"] == 0, "the CPU advanced while loading"
    await run_until_halt(dut)
    assert int(dut.uo_out.value) == 0xFF


@cocotb.test()
async def test_cpu_starts_after_the_load_and_uses_other_pins(dut):
    """The boot pins do not disturb pins ui[4:0]: the program reads them."""
    await start(dut)
    source = """
        in   r1, PIN_IN
        halt
    """
    await load(dut, assemble(source), other=0x15)       # 1 0101 on ui[4:0]
    await run_until_halt(dut)
    # BOOT_EN is low again after the load; BOOT_CLK and BOOT_DATA are low too.
    assert reg(dut, 1) == 0x15


@cocotb.test()
async def test_boot_pins_are_readable_but_idle_after_a_load(dut):
    await start(dut)
    await load(dut, assemble("in r2, PIN_IN\nhalt\n"), other=0x0A)
    await run_until_halt(dut)
    assert reg(dut, 2) == 0x0A


@cocotb.test()
async def test_loader_speeds(dut):
    """Fastest legal rate, an odd period and a slow one load the same program."""
    await start(dut)
    for period in (4, 5, 8, 33):
        prog = [isa.ldi(3, period), isa.ldi(4, 0xC3), isa.halt()]
        await load(dut, prog, period=period)
        await run_until_halt(dut)
        assert reg(dut, 3) == period and reg(dut, 4) == 0xC3, f"period {period}"


@cocotb.test()
async def test_every_word_of_memory_is_written(dut):
    """Fill memory with random words and read all 256 back from the RTL."""
    await start(dut)
    rng = random.Random(77)
    words = [rng.randrange(0x10000) for _ in range(256)]
    await load(dut, words, period=4)
    mem = int(dut.emu_i.cpu_i.imem.value)
    bad = [a for a in range(256) if (mem >> (16 * a)) & 0xFFFF != words[a]]
    assert bad == [], f"words differ at addresses {bad[:10]}"


@cocotb.test()
async def test_first_and_last_address(dut):
    """Word 0 jumps to word 254; words 254 and 255 are the last two."""
    await start(dut)
    words = [isa.jmp(254)] + [isa.nop()] * 253 + [isa.ldi(4, 77), isa.halt()]
    assert len(words) == 256
    await load(dut, words, period=4)
    await run_until_halt(dut)
    assert reg(dut, 4) == 77 and int(dut.pc.value) == 255


@cocotb.test()
async def test_extra_words_are_ignored(dut):
    """Two words past the 256th must not overwrite words 0 and 1."""
    await start(dut)
    words = [isa.ldi(1, 11), isa.ldi(2, 22)] + [isa.nop()] * 252 + [isa.jmp(255), isa.halt()]
    words[2] = isa.halt()
    stream = words + [isa.ldi(1, 99), isa.ldi(2, 99)]            # words 256 and 257: must be dropped
    await load(dut, stream, period=4, pad=False)
    await run_until_halt(dut)
    assert reg(dut, 1) == 11 and reg(dut, 2) == 22


@cocotb.test()
async def test_partial_word_is_dropped(dut):
    await start(dut)
    await load(dut, [isa.ldi(1, 1), isa.ldi(2, 2), isa.halt()])
    # second load: one full word and nine stray bits
    wave = boot.waveform([isa.ldi(1, 7)], period=4, pad=False)
    cut = len(wave) - 1 - 6
    wave = wave[:cut] + [(0, 1, 1)]
    for _ in range(9):
        wave += [(0, 1, 1)] * 2 + [(1, 1, 1)] * 2
    wave += [(0, 0, 1)] * 6 + [(0, 0, 0)]
    await drive(dut, wave)
    await run_until_halt(dut)
    assert reg(dut, 1) == 7, "full word was not loaded"
    assert reg(dut, 2) == 2, "partial word overwrote word 1"


@cocotb.test()
async def test_clock_pulses_without_enable_do_nothing(dut):
    await start(dut)
    await load(dut, [isa.ldi(1, 5), isa.halt()])
    noise = [(c, d, 0) for c, d in zip([0, 0, 1, 1] * 400, [1, 1, 1, 1, 0, 0, 0, 0] * 200)]
    await drive(dut, noise)
    await run_until_halt(dut)
    assert reg(dut, 1) == 5, "the program was changed by boot_clk with boot_en low"


# ----------------------------------------------------------------------
@cocotb.test()
async def test_reprogram_without_reset_uart_hello_then_other_message(dut):
    """The point of the loader: load one program, run it, load another, run that.

    The reset pin is never touched after the start. The TX pin is decoded as UART
    and compared cycle for cycle with the instruction-level simulator.
    """
    await start(dut)

    async def load_and_capture(words, expected):
        cpu = sim.CPU(words, strict=True)
        assert cpu.run(3_000_000) == "halted"
        sim_wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)
        await load(dut, words)
        wave = []
        while not int(dut.halted.value):
            wave.append(int(dut.uo_out.value) & 1)
            await FallingEdge(dut.clk)
            assert len(wave) < 2_000_000
        data, problems = uartdec.decode(wave)
        assert problems == [], problems
        assert data == expected, f"decoded {data!r}, expected {expected!r}"
        # Cycle for cycle against the simulator, aligned on the first falling edge.
        first_r = next(i for i in range(1, len(wave)) if wave[i - 1] and not wave[i])
        first_s = next(i for i in range(1, len(sim_wave)) if sim_wave[i - 1] and not sim_wave[i])
        n = min(len(wave) - first_r, len(sim_wave) - first_s)
        assert n > 5000
        assert wave[first_r:first_r + n] == sim_wave[first_s:first_s + n], "waveform differs from the simulator"
        return len(wave)

    await load_and_capture(assemble_file("uart_hello.asm"), b"Hello\n")
    second = """
        .equ TX_BIT, 0
        setb POUT, TX_BIT
        wait 100
        ldi  r0, 79
        call uart_tx
        ldi  r0, 75
        call uart_tx
        halt
        .include "../firmware/uart_tx.asm"
    """
    await load_and_capture(assemble(second), b"OK")


@cocotb.test()
async def test_reload_while_a_program_is_running(dut):
    """Loading again in the middle of a program restarts everything: pc, registers, pins."""
    await start(dut)
    busy = [isa.ldi(2, 0x99), isa.ldi(3, 0x42), isa.ldi(0, 0xF0), isa.out(isa.POUT, 0),
            isa.out(isa.UIO_DIR, 0), isa.jmp(5)]
    await load(dut, busy)
    for _ in range(50):
        await FallingEdge(dut.clk)
    assert reg(dut, 2) == 0x99 and int(dut.uo_out.value) == 0xF0 and not int(dut.halted.value)

    quiet = [isa.ldi(1, 5), isa.halt()]
    await load(dut, quiet)
    await run_until_halt(dut)
    assert reg(dut, 1) == 5
    assert reg(dut, 2) == 0 and reg(dut, 3) == 0, "registers were not cleared by the reload"
    assert int(dut.uo_out.value) == 0, "output pins were not cleared by the reload"
    assert int(dut.uio_oe.value) == 0, "uio direction was not cleared by the reload"


@cocotb.test()
async def test_reload_after_halt(dut):
    await start(dut)
    await load(dut, [isa.ldi(1, 1), isa.halt()])
    await run_until_halt(dut)
    assert int(dut.halted.value)
    await load(dut, [isa.ldi(1, 2), isa.ldi(2, 3), isa.halt()])
    await run_until_halt(dut)
    assert reg(dut, 1) == 2 and reg(dut, 2) == 3


@cocotb.test()
async def test_minimum_tail(dut):
    """boot_en falls 3 clk cycles after the last rising edge of boot_clk: the last word counts."""
    await start(dut)
    words = [isa.jmp(1)] + [isa.nop()] * 253 + [isa.ldi(5, 0x6B), isa.halt()]
    words[1] = isa.jmp(254)
    await load(dut, words, period=4, tail=boot.MIN_TAIL, pad=False)
    await run_until_halt(dut)
    assert reg(dut, 5) == 0x6B and int(dut.pc.value) == 255


@cocotb.test()
async def test_loader_comes_up_idle_after_reset_in_the_middle_of_a_load(dut):
    await start(dut)
    wave = boot.waveform([isa.ldi(1, 3), isa.halt()], period=4)
    await drive(dut, wave[:1500])                      # stop in the middle of the stream
    dut.rst_n.value = 0
    dut.ui_in.value = 0
    for _ in range(4):
        await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    for _ in range(10):
        await FallingEdge(dut.clk)
    assert int(dut.loading.value) == 0
    await load(dut, [isa.ldi(1, 9), isa.halt()])
    await run_until_halt(dut)
    assert reg(dut, 1) == 9


@cocotb.test()
async def test_cpu_sees_a_one_word_program_when_boot_en_drops_early(dut):
    """boot_en falls 1 clk cycle after the last rising edge of boot_clk (the documented minimum is 3).

    The only word loaded is word 0, written on the very cycle the CPU would start. The CPU must
    still run the new word 0, not the old one: loading stays high until the write has landed.
    """
    await start(dut)
    await load(dut, [isa.ldi(1, 1), isa.halt()])           # old program: sets r1 = 1
    await run_until_halt(dut)
    assert reg(dut, 1) == 1

    wave = boot.waveform([isa.halt()], period=4, pad=False)
    last_rise = max(i for i in range(1, len(wave)) if wave[i][0] and not wave[i - 1][0])
    early = wave[:last_rise + 1] + [(1, wave[last_rise][1], 0)] + [(0, 0, 0)] * 10
    await drive(dut, early)
    await run_until_halt(dut)
    assert int(dut.pc.value) == 0, "the CPU did not start at the new word 0"
    assert reg(dut, 1) == 0, "the old word 0 ran: the CPU started before the last write landed"


@cocotb.test()
async def test_crc_program_loaded_through_the_pins(dut):
    """The CRC example (about 60 words, USB CRC-5 and CRC-16) loaded over the boot pins and run."""
    words = assemble_file("crc_demo.asm")
    await start(dut)
    await load(dut, words)
    await run_until_halt(dut, limit=2000)
    assert (reg(dut, 1), reg(dut, 2)) == (0xDD, 0x94), "USB data CRC-16 of 80 06 00 01 00 00 40 00"
    assert reg(dut, 6) == 0x09, "CRC-5 of a SETUP token to address 5, endpoint 3"
    assert int(dut.uo_out.value) == 0xDD and int(dut.uio_out.value) == 0x94
