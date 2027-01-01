"""USB low-speed firmware on the real CPU (RTL), against the usbdec bus and device models.

The bus watches the RTL's uio_oe and uio_out every cycle and drives the D+ and D- levels back
on uio_in. The same program runs on the instruction-level simulator with its own copy of the
bus, and the two must agree on every output pin in every cycle, take the same number of
cycles, and leave the device model with the same events.

Run with the other CPU tests:  make -B -f Makefile.cpu
"""

import os

import cocotb

import asm
import usbdec
from test_cpu import run, start_clock
from test_usb import EXAMPLES, PINS, RX_ONE, INCLUDE_TX, program, received, run as run_sim
from test_uart_rx_rtl import values


async def compare_with_simulator(dut, source, make_peer, **bus_options):
    """Run source on the simulator and on the RTL, each with its own peer from make_peer().
    Returns (simulator cpu, rtl peer, rtl bus, rtl state)."""
    await start_clock(dut)
    words = asm.assemble(source, "<usb>", base_dir=EXAMPLES)[0]
    sim_peer = make_peer()
    cpu, sim_bus, _, _, result = run_sim(source, sim_peer, **bus_options)
    assert result == "halted", result
    n = cpu.cycle + 1
    sim = {name: values(cpu.pin_log, name, n) for name in ("POUT", "UIO_OUT", "UIO_DIR")}

    peer = make_peer()
    bus = usbdec.UsbBus(peer, **bus_options)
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
    assert bus.violations == [] and sim_bus.violations == [], (bus.violations, sim_bus.violations)
    return cpu, peer, bus, s


@cocotb.test()
async def test_usb_get_descriptor_on_hardware(dut):
    with open(os.path.join(EXAMPLES, "usb_get_descriptor.asm")) as f:
        source = f.read()
    for skew in (0.0, -0.015, 0.015):
        cpu, dev, bus, s = await compare_with_simulator(dut, source, lambda: usbdec.UsbDevice(skew=skew))
        assert [e[0] for e in dev.events] == ["SETUP", "SETUP-DATA", "IN", "DATA", "HOST-ACK"], dev.events
        assert dev.events[-1] == ("HOST-ACK", 8)
        got = received(cpu)
        assert got[:2] == b"\x80\xd2" and got[2:4] == b"\x80\x4b" and got[4:12] == dev.descriptor[:8], got.hex()
        dut._log.info(f"GET_DESCRIPTOR with the device clock {skew:+.1%}: {s.cycles} cycles, pins match the simulator")


@cocotb.test()
async def test_usb_receives_from_lines_that_do_not_switch_together(dut):
    """The whole GET_DESCRIPTOR exchange with both lines low, or both high, for 210 ns in every edge."""
    with open(os.path.join(EXAMPLES, "usb_get_descriptor.asm")) as f:
        source = f.read()
    for cross, level in ((1, 0), (13, 0), (13, 1)):
        cpu, dev, bus, s = await compare_with_simulator(dut, source, usbdec.UsbDevice, cross=cross, cross_level=level)
        assert dev.events[-1] == ("HOST-ACK", 8), dev.events
        assert received(cpu)[4:12] == dev.descriptor[:8], received(cpu).hex()


@cocotb.test()
async def test_usb_transmit_stuffing_on_hardware(dut):
    packets = (usbdec.data_bytes("DATA1", b"\xff" * 8), usbdec.data_bytes("DATA0", b"\x7f\xfe\xff\x00\xff\x3f"),
               usbdec.token_bytes("SETUP", 127, 15), usbdec.handshake_bytes("ACK"))
    for p in packets:
        cpu, peer, bus, s = await compare_with_simulator(dut, program(p), lambda: usbdec.UsbSource([]))
        assert [q.data for q in bus.cpu_packets] == [p], bus.cpu_packets
    dut._log.info("TX: 4 packets with and without stuffing decode correctly and match the simulator pin for pin")


@cocotb.test()
async def test_usb_receive_clock_error_on_hardware(dut):
    p = usbdec.data_bytes("DATA1", b"\xff\x7f\xfe\x00\xff\xff\x81\xc3")
    for skew in (-0.015, 0.0, 0.015):
        cpu, peer, bus, s = await compare_with_simulator(dut, RX_ONE, lambda: usbdec.UsbSource([(300, p)], skew=skew))
        assert received(cpu) == b"\x80" + p, (skew, received(cpu).hex())
    dut._log.info("RX: a 13 byte packet with the sender's clock -1.5 %, 0 and +1.5 % is received intact on the RTL")
