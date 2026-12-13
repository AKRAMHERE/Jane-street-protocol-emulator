"""SPI master firmware on the real CPU (RTL), against the spidec.SpiSlave model.

The slave watches the RTL's output pins every cycle and drives MISO on ui_in[1]. The same
program runs on the instruction-level simulator with its own copy of the slave, and the
two must agree on every output pin in every cycle.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os

import cocotb

import asm
import sim
import spidec
from test_cpu import run, start_clock
from test_spi import CS, EXAMPLES, MISO, MOSI, RATES, SCK, counting, received, run_master, transaction
from test_uart_rx_rtl import values


async def compare_with_simulator(dut, source, replies):
    """Run source on the simulator and on the RTL. Returns (simulator cpu, rtl slave)."""
    await start_clock(dut)
    words = asm.assemble(source, "<spi>", base_dir=EXAMPLES)[0]
    cpu, sim_slave, _ = run_master(source, replies)
    n = cpu.cycle + 1
    sim_uo, sim_uio = values(cpu.pin_log, "POUT", n), values(cpu.pin_log, "UIO_OUT", n)

    slave = spidec.SpiSlave(replies, cs_bit=CS, sck_bit=SCK, mosi_bit=MOSI)
    pins, uio, state = [], [], {"fed": -1}

    def probe(cycle, d):
        pins.append(int(d.uo_out.value))
        uio.append(int(d.uio_out.value))

    def inputs(cycle):
        while state["fed"] < min(cycle, len(pins) - 1):
            state["fed"] += 1
            slave.feed(pins[state["fed"]])
        return (slave.miso << MISO, 0)

    s = await run(dut, words, max_cycles=cpu.cycle + 5, inputs=inputs, probe=probe)
    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    for name, a, b in (("uo_out", pins, sim_uo), ("uio_out", uio, sim_uio)):
        assert a[:n] == b, f"{name} differs from the simulator at cycle " + str(
            next(i for i, (x, y) in enumerate(zip(a, b)) if x != y))
    assert slave.transactions == sim_slave.transactions, (slave.transactions, sim_slave.transactions)
    assert slave.violations == [], slave.violations
    return cpu, slave


@cocotb.test()
async def test_spi_flash_id_on_hardware(dut):
    path = os.path.join(EXAMPLES, "spi_read_id.asm")
    with open(path) as f:
        source = f.read()
    # the example includes ../firmware/spi.asm relative to examples/, so assemble it by path
    await start_clock(dut)
    words = asm.assemble(source, path)[0]
    slave = spidec.SpiSlave([[0xFF, 0xEF, 0x40, 0x18]], cs_bit=CS, sck_bit=SCK, mosi_bit=MOSI)
    pins, state = [], {"fed": -1}

    def inputs(cycle):
        while state["fed"] < min(cycle, len(pins) - 1):
            state["fed"] += 1
            slave.feed(pins[state["fed"]])
        return (slave.miso << MISO, 0)

    s = await run(dut, words, max_cycles=100_000, inputs=inputs, probe=lambda c, d: pins.append(int(d.uo_out.value)))
    assert s.r[5:8] == [0xEF, 0x40, 0x18], s.r
    assert slave.transactions == [[0x9F, 0, 0, 0]], slave.transactions
    assert slave.violations == []
    dut._log.info(f"read the flash ID EF 40 18 in {s.cycles} cycles")


@cocotb.test()
async def test_spi_byte_patterns_on_hardware(dut):
    data = [0x00, 0xFF, 0xA5, 0x5A, 0x01, 0x80, 0x69, 0x96, 0x7E, 0xE7]
    replies = [0x3C, 0xC3, 0x00, 0xFF, 0x55, 0xAA, 0x80, 0x01, 0xF0, 0x0F]
    for name, (w1, w2) in RATES.items():
        cpu, slave = await compare_with_simulator(dut, transaction(data, w1, w2), [replies])
        assert slave.transactions == [data], (name, slave.transactions)
        assert received(cpu) == replies, (name, received(cpu))


@cocotb.test()
async def test_spi_all_256_values_on_hardware(dut):
    replies = [(i * 7 + 3) & 0xFF for i in range(256)]
    for name, (w1, w2) in RATES.items():
        cpu, slave = await compare_with_simulator(dut, counting(w1, w2), [replies])
        assert slave.transactions == [list(range(256))], name
        assert received(cpu) == replies, name
        dut._log.info(f"{name}: all 256 values each way, {cpu.cycle} cycles")
