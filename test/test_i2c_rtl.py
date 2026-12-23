"""I2C master firmware on the real CPU (RTL), against the i2cdec bus and target models.

The bus watches the RTL's uio_oe and uio_out every cycle and drives the line levels back on
uio_in. The same program runs on the instruction-level simulator with its own copy of the
bus, and the two must agree on every output pin in every cycle, take the same number of
cycles and leave the target with the same events and memory.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os

import cocotb

import asm
import i2cdec
from test_cpu import run, start_clock
from test_i2c import EXAMPLES, PRESETS, fill_program, run_master, stored, write_read_program
from test_uart_rx_rtl import values


async def compare_with_simulator(dut, source, mode, sda_rise=0, scl_rise=0, **target_args):
    """Run source on the simulator and on the RTL. Returns (simulator cpu, rtl target, rtl bus, rtl state)."""
    await start_clock(dut)
    words = asm.assemble(source, "<i2c>", base_dir=EXAMPLES)[0]
    sim_target = i2cdec.I2cTarget(0x50, **target_args)
    cpu, sim_bus, _, _ = run_master(source, [sim_target], mode=mode, sda_rise=sda_rise, scl_rise=scl_rise)
    n = cpu.cycle + 1
    sim = {name: values(cpu.pin_log, name, n) for name in ("POUT", "UIO_OUT", "UIO_DIR")}

    target = i2cdec.I2cTarget(0x50, **target_args)
    bus = i2cdec.I2cBus([target], mode=mode, sda_rise=sda_rise, scl_rise=scl_rise)
    seen = {"uo_out": [], "uio_out": [], "uio_oe": []}
    state = {"fed": -1}

    def probe(cycle, d):
        for name in seen:
            seen[name].append(int(getattr(d, name).value))

    def inputs(cycle):
        while state["fed"] < min(cycle, len(seen["uio_oe"]) - 1):
            state["fed"] += 1
            bus.step(seen["uio_oe"][state["fed"]], seen["uio_out"][state["fed"]])
        return (0, bus.uio_in)

    s = await run(dut, words, max_cycles=cpu.cycle + 5, inputs=inputs, probe=probe)
    assert s.cycles == cpu.cycle, f"hardware took {s.cycles} cycles, simulator {cpu.cycle}"
    for name, a, b in (("uo_out", seen["uo_out"], sim["POUT"]), ("uio_out", seen["uio_out"], sim["UIO_OUT"]),
                       ("uio_oe", seen["uio_oe"], sim["UIO_DIR"])):
        assert a[:n] == b, f"{name} differs from the simulator at cycle " + str(
            next(i for i, (x, y) in enumerate(zip(a, b)) if x != y))
    assert target.events == sim_target.events, (target.events, sim_target.events)
    assert target.memory == sim_target.memory
    assert bus.violations == [] and sim_bus.violations == [], (bus.violations, sim_bus.violations)
    return cpu, target, bus, s


@cocotb.test()
async def test_i2c_example_on_hardware(dut):
    with open(os.path.join(EXAMPLES, "i2c_eeprom.asm")) as f:
        source = f.read()
    cpu, target, bus, s = await compare_with_simulator(dut, source, "400k", 10, 10)
    assert s.r[4] == 0 and s.r[5:8] == [0xDE, 0xAD, 0xBE], s.r
    assert target.memory[:3] == [0xDE, 0xAD, 0xBE]
    dut._log.info(f"EEPROM write and read back at 400 kHz: {s.cycles} cycles")


@cocotb.test()
async def test_i2c_every_mode_and_rise_time_on_hardware(dut):
    for mode, preset in PRESETS.items():
        rmax = preset[3]
        for sda_r, scl_r in ((0, 0), (rmax, rmax), (rmax, 0), (0, rmax)):
            cpu, target, bus, s = await compare_with_simulator(
                dut, write_read_program(mode, data=(0x00, 0xFF, 0xA5)), mode, sda_r, scl_r)
            assert s.r[4] == 0 and s.r[5:8] == [0x00, 0xFF, 0xA5], (mode, sda_r, scl_r, s.r)
            assert target.memory[:3] == [0x00, 0xFF, 0xA5]
        dut._log.info(f"{mode}: matches the simulator pin for pin on all four rise-time cases, {s.cycles} cycles")


@cocotb.test()
async def test_i2c_nack_and_clock_stretching_on_hardware(dut):
    cpu, target, bus, s = await compare_with_simulator(dut, write_read_program("400k", address=0x50), "400k",
                                                       stretch=700)
    assert s.r[5:8] == [0xDE, 0xAD, 0xBE]
    lows = [b - a for a, b in zip(bus.scl_falls, bus.scl_rises)]
    assert max(lows) >= 700, max(lows)
    cpu, target, bus, s = await compare_with_simulator(dut, write_read_program("1M"), "1M", refuse=1)
    assert s.r[4] != 0, "the first address byte was refused, so the OR of the answers is not 0"


@cocotb.test()
async def test_i2c_all_256_values_on_hardware(dut):
    for mode in ("400k", "1M"):
        cpu, target, bus, s = await compare_with_simulator(dut, fill_program(mode, 256), mode)
        assert target.memory == list(range(256)), mode
        got = [v for c, n, v in cpu.pin_log if n == "POUT"]
        assert got == list(range(256)), mode
        dut._log.info(f"{mode}: all 256 values each way, {s.cycles} cycles")
