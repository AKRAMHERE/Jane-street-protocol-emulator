"""Record the pins of the RTL top module while the example programs run.

    cd test
    make -B COCOTB_TEST_MODULES=record_waves
    cd .. && python3 tools/plot_waveforms.py

Each program is shifted in over the three boot pins, as on the real chip. From then on every pin is
sampled once per clock cycle. For SPI, I2C and USB a model of the other device (spidec, i2cdec,
usbdec) watches the output pins and drives the input pins. The result goes to
sim_build/waves.json, which tools/plot_waveforms.py turns into docs/img/waveforms.png.
"""

import json
import os

import cocotb
from cocotb.triggers import FallingEdge

from test import HERE, assemble_file, load, start

import i2cdec
import spidec
import usbdec

OUT = os.path.join(HERE, "sim_build", "waves.json")
SIGNALS = ("uo_out", "uio_out", "uio_oe", "ui_in", "uio_in", "pc", "instr")


def no_device(uo, out, oe):
    return 0, 0


def spi_flash():
    flash = spidec.SpiSlave(replies=[[0xFF, 0xEF, 0x40, 0x18]])

    def step(uo, out, oe):
        flash.feed(uo)
        return flash.miso << 1, 0
    return step, lambda: flash.violations


def bus_model(bus):
    def step(uo, out, oe):
        bus.step(oe, out)
        return 0, bus.uio_in
    return step, lambda: bus.violations


DEVICES = {
    "uart_hello": lambda: (no_device, list),
    "spi_read_id": spi_flash,
    "i2c_eeprom": lambda: bus_model(i2cdec.I2cBus([i2cdec.I2cTarget(0x50)], mode="400k")),
    "can_frame": lambda: (no_device, list),
    "usb_get_descriptor": lambda: bus_model(usbdec.UsbBus(usbdec.UsbDevice())),
    "manchester_hello": lambda: (no_device, list),
    "ws2812_strip": lambda: (no_device, list),
    "manchester_fast_probe": lambda: (no_device, list),
}


async def record(dut, name, tail=400, limit=100_000):
    """Load and run one example. Returns {signal: [[cycle, value], ...]} with one entry per change."""
    step, violations = DEVICES[name]()
    await start(dut)
    await load(dut, assemble_file(name + ".asm"), period=4)
    top = dut.user_project
    changes, last = {s: [] for s in SIGNALS}, {}
    cycle = stop = 0
    while cycle < (stop or limit):
        uo, out, oe = (int(getattr(dut, s).value) for s in ("uo_out", "uio_out", "uio_oe"))
        ui, uio = step(uo, out, oe)
        dut.ui_in.value = ui
        dut.uio_in.value = uio
        now = dict(uo_out=uo, uio_out=out, uio_oe=oe, ui_in=ui, uio_in=uio,
                   pc=int(top.pc_unused.value), instr=int(top.core_i.cpu_i.instr.value))
        for s, v in now.items():
            if last.get(s) != v:
                changes[s].append([cycle, v])
        last = now
        if not stop and int(top.halted_unused.value):
            stop = cycle + tail
        cycle += 1
        await FallingEdge(dut.clk)
    assert stop, f"{name} did not halt"
    assert not violations(), violations()
    changes["cycles"] = cycle
    dut._log.info("%s: recorded %d cycles", name, cycle)
    return changes


@cocotb.test()
async def record_examples(dut):
    waves = {}
    for name in DEVICES:
        waves[name] = await record(dut, name)
    with open(OUT, "w") as f:
        json.dump(waves, f)
