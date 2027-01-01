"""USB low-speed tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_usb.py" -v

The other end of the wire is usbdec.py, which knows nothing about the CPU.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import sim
import usbdec
import usbgen

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")

PINS = """
        .equ USB_MASK, 0x0C
        .equ USB_J,    0x08
"""
INCLUDE_RX = '        .include "../firmware/usb_rx.asm"\n'
INCLUDE_TX = '        .include "../firmware/usb_tx.asm"\n'


class Wire:
    """Feeds the bus the CPU's UIO_DIR and UIO_OUT cycle by cycle and returns the lines as uio_in."""

    def __init__(self, bus, noise=None):
        self.bus, self.cpu, self.noise = bus, None, noise
        self.fed, self.i, self.oe, self.out = -1, 0, 0, 0
        self.reads = []

    def __call__(self, cycle):
        self.reads.append(cycle)
        log = self.cpu.pin_log
        while self.fed < cycle:
            self.fed += 1
            while self.i < len(log) and log[self.i][0] <= self.fed:
                if log[self.i][1] == "UIO_DIR":
                    self.oe = log[self.i][2]
                elif log[self.i][1] == "UIO_OUT":
                    self.out = log[self.i][2]
                self.i += 1
            self.bus.step(self.oe, self.out)
        extra = self.noise(cycle) & ~0x0C & 0xFF if self.noise else 0      # other UIO pins, not D+ and D-
        return (0, self.bus.uio_in | extra)


def run(source, peer, max_cycles=400_000, noise=None, **bus_options):
    words = asm.assemble(source, "<usb>", base_dir=EXAMPLES)[0]
    bus = usbdec.UsbBus(peer, **bus_options)
    wire = Wire(bus, noise)
    cpu = sim.CPU(words, inputs=wire, strict=True)
    wire.cpu = cpu
    result = cpu.run(max_cycles)
    for c in range(wire.fed + 1, cpu.cycle + 400):     # let the bus see the last edges
        wire(c)
    return cpu, bus, wire, words, result


def program(*packets, gap=0):
    body = []
    for p in packets:
        body.append(usbgen.tx_asm(p))
        if gap:
            body.append(f"        wait {gap}")
    return PINS + "\n".join(body) + "\n        halt\n" + INCLUDE_TX


class TxTests(unittest.TestCase):
    def check(self, *packets, **kw):
        cpu, bus, wire, words, result = run(program(*packets, **kw), usbdec.UsbSource([]))
        self.assertEqual(result, "halted")
        self.assertEqual(bus.violations, [])
        self.assertEqual([p.data for p in bus.cpu_packets], list(packets))
        return cpu, bus, words

    def test_exact_bit_times_and_pins(self):
        """Every change of the line is a whole number of 40-cycle bits after the first one (the
        decoder alone would allow 1.6 cycles of error), the EOP is 80 cycles of SE0, and nothing but D+ and
        D- is ever driven, with the bus let go at the end."""
        for p in (usbdec.data_bytes("DATA1", b"\xff\x00\xff\xff\x7f\xff\x80\x01"), usbdec.token_bytes("OUT", 9, 2),
                  usbdec.handshake_bytes("NAK")):
            cpu, bus, words = self.check(p)
            t0 = bus.changes[0][0]
            self.assertEqual([(c - t0) % usbdec.BIT for c, s in bus.changes], [0] * len(bus.changes))
            se0 = [c for c, s in bus.changes if s == usbdec.SE0][0]
            self.assertEqual([c - se0 for c, s in bus.changes if c > se0], [80])
            outs = [v for c, n, v in cpu.pin_log if n == "UIO_OUT"]
            dirs = [v for c, n, v in cpu.pin_log if n == "UIO_DIR"]
            self.assertTrue(all(v & ~0x0C == 0 for v in outs), outs)
            self.assertEqual(dirs, [0x0C, 0])
            release = [c for c, n, v in cpu.pin_log if n == "UIO_DIR"][-1]
            self.assertEqual(release - bus.changes[-1][0], 40)      # J lasts one bit time

    def test_ack(self):
        self.check(usbdec.handshake_bytes("ACK"))

    def test_token(self):
        self.check(usbdec.token_bytes("SETUP", 5, 3))

    def test_get_descriptor(self):
        self.check(usbdec.data_bytes("DATA0", bytes([0x80, 6, 0, 1, 0, 0, 0x40, 0])))

    def test_stuffing_everywhere(self):
        for payload in (b"\xff" * 8, b"\x7f\xfe\xff\x00\xff\x3f", b"\xfc\xff\x03", b"\x00" * 8, b"\xff", b""):
            self.check(usbdec.data_bytes("DATA1", payload))

    def test_all_tokens(self):
        for name in usbdec.TOKENS:
            for a, e in ((0, 0), (127, 15), (0x55, 0xA)):
                self.check(usbdec.token_bytes(name, a, e))

    def test_back_to_back(self):
        self.check(usbdec.token_bytes("IN", 1, 1), usbdec.handshake_bytes("ACK"), gap=100)


RX_ONE = PINS + """
        call usb_rx
        halt
""" + INCLUDE_RX


def received(cpu):
    """Bytes the receiver wrote to POUT, in order."""
    return bytes(v for c, n, v in cpu.pin_log if n == "POUT")


class RxTests(unittest.TestCase):
    def rx(self, packet, skew=0.0, start=300):
        src = usbdec.UsbSource([(start, packet)], skew=skew)
        cpu, bus, wire, words, result = run(RX_ONE, src)
        self.assertEqual(result, "halted")
        return cpu, bus, words

    def test_packets(self):
        for p in (usbdec.handshake_bytes("ACK"), usbdec.token_bytes("IN", 5, 3),
                  usbdec.data_bytes("DATA1", bytes(range(1, 9))), usbdec.data_bytes("DATA0", b"")):
            cpu, bus, words = self.rx(p)
            self.assertEqual(received(cpu), b"\x80" + p)

    def test_stuffing(self):
        for payload in (b"\xff" * 8, b"\x7f\xfe\xff\x00\xff\x3f", b"\xfc\xff\x03", b"\x00" * 8, b"\xff"):
            p = usbdec.data_bytes("DATA1", payload)
            cpu, bus, words = self.rx(p)
            self.assertEqual(received(cpu), b"\x80" + p)

    def test_other_pins_are_ignored(self):
        p = usbdec.data_bytes("DATA1", b"\xff\x7f\x00\x81")
        src = usbdec.UsbSource([(300, p)])
        cpu, bus, wire, words, result = run(RX_ONE, src, noise=lambda c: (c * 37 + (c >> 3)) & 0xFF)
        self.assertEqual(received(cpu), b"\x80" + p)

    def test_poll_timing_contract(self):
        """The receiver's reads of the pins follow a fixed pattern: 5 cycles apart inside a window; 15 from the
        read that saw an edge to the read of the settled symbol and 12 more to the next window; 15 from the end of a window without an edge."""
        p = usbdec.data_bytes("DATA1", b"\xff\x7f\xfe\x00\xff\xff\x81\xc3")
        src = usbdec.UsbSource([(300, p)])
        cpu, bus, wire, words, result = run(RX_ONE, src)
        r = [c for c in wire.reads if c < cpu.cycle - 130]
        gaps = [b - a for a, b in zip(r, r[1:])]
        first_edge = next(i for i, g in enumerate(gaps) if g != 4)
        self.assertEqual(sorted(set(gaps[first_edge:])), [5, 12, 15])
        self.assertTrue(all(g == 4 for g in gaps[:first_edge]))

    def test_lines_that_do_not_switch_together(self):
        """Both lines low (or both high) for up to 210 ns in the middle of every edge, at every position of
        the edge against the 5-cycle poll loop, with the sender's clock off by up to 1.5 %."""
        p = usbdec.data_bytes("DATA1", b"\xff\x7f\xfe\x00\xff\xff\x81\xc3")
        for level in (0, 1):
            for cross in (1, 2, 5, 9, 13):
                for skew in (-0.015, 0.0, 0.015):
                    for phase in range(5):
                        src = usbdec.UsbSource([(300 + phase, p)], skew=skew)
                        cpu, bus, wire, words, result = run(RX_ONE, src, cross=cross, cross_level=level)
                        self.assertEqual((result, received(cpu)), ("halted", b"\x80" + p), (level, cross, skew, phase))

    def test_clock_error(self):
        p = usbdec.data_bytes("DATA1", b"\xff\x7f\xfe\x00\xff\xff\x81\xc3")
        for skew in (-0.015, -0.01, -0.005, 0.005, 0.01, 0.015):
            cpu, bus, words = self.rx(p, skew)
            self.assertEqual(received(cpu), b"\x80" + p, f"skew {skew}")


def decoded(events):
    return usbdec.decode([(c, usbdec.symbol(*l)) for c, l in events if l])


class ModelTests(unittest.TestCase):
    """The bus model has to reject what the specification rejects, or the other tests prove nothing."""

    good = usbdec.data_bytes("DATA1", b"\x01\x02\xff\xff\xff\xff\xff\x00")

    def problems(self, packet, edit=None, raw_bits=None):
        events = usbdec.waveform(packet, 100)
        if raw_bits is not None:               # a packet whose bits are put on the wire as they are (no stuffing)
            syms = usbdec.nrzi(usbdec.bits_lsb_first(b"\x80" + packet))
            events, last = [], usbdec.J
            for i, sy in enumerate(syms):
                if sy != last:
                    events.append((100 + 40 * i, usbdec.LEVELS[sy]))
                    last = sy
            n = len(syms)
            events += [(100 + 40 * n, usbdec.LEVELS[usbdec.SE0]), (100 + 40 * (n + 2), usbdec.LEVELS[usbdec.J]), (100 + 40 * (n + 3), None)]
        if edit:
            events = edit(events)
        return decoded(events).problems

    def test_good_packets(self):
        for p in (self.good, usbdec.token_bytes("OUT", 3, 1), usbdec.handshake_bytes("STALL")):
            self.assertEqual(self.problems(p), [])

    def test_crc16(self):
        bad = bytearray(self.good)
        bad[-1] ^= 0x10
        self.assertTrue(any("CRC16" in x for x in self.problems(bytes(bad))))

    def test_crc5(self):
        bad = bytearray(usbdec.token_bytes("IN", 3, 1))
        bad[2] ^= 0x08
        self.assertTrue(any("CRC5" in x for x in self.problems(bytes(bad))))

    def test_pid_check_bits(self):
        self.assertTrue(any("PID" in x for x in self.problems(bytes([0x2C, 0, 0]))))

    def test_missing_stuffing(self):
        self.assertTrue(any("stuff" in x for x in self.problems(self.good, raw_bits=True)))

    def test_eop_width(self):
        def short(events):                      # SE0 for 1 bit instead of 2
            return [(c - 40, l) if i >= len(events) - 2 else (c, l) for i, (c, l) in enumerate(events)]
        self.assertTrue(any("EOP" in x for x in self.problems(self.good, short)))

    def test_edge_off_the_grid(self):
        def late(events):
            return [(c + 4, l) if i == 5 else (c, l) for i, (c, l) in enumerate(events)]
        self.assertTrue(any("boundary" in x for x in self.problems(self.good, late)))

    def test_missing_stuffed_bit_at_the_end(self):
        def build(bits):
            events, last = [], usbdec.J
            for i, sy in enumerate(usbdec.nrzi(bits)):
                if sy != last:
                    events.append((100 + 40 * i, usbdec.LEVELS[sy]))
                    last = sy
            n = len(bits)
            return events + [(100 + 40 * n, usbdec.LEVELS[usbdec.SE0]), (100 + 40 * (n + 2), usbdec.LEVELS[usbdec.J]),
                             (100 + 40 * (n + 3), None)]
        body = usbdec.bits_lsb_first(b"\x80" + bytes([usbdec.pid_byte("ACK"), 0xFC]))
        full = usbdec.stuff(body)                        # ends with a stuffed 0 after the six 1s
        self.assertEqual(full[-1], 0)
        self.assertFalse(any("stuff" in x for x in decoded(build(full)).problems))
        self.assertTrue(any("missing stuffed" in x for x in decoded(build(full[:-1])).problems))

    def test_pulse_shorter_than_a_bit(self):
        def glitch(events):
            e = list(events)
            e[4] = (e[5][0] - 15, e[4][1])
            return e
        self.assertTrue(any("shorter than one bit" in x for x in self.problems(self.good, glitch)))

    def test_too_long_for_low_speed(self):
        self.assertTrue(any("limit 8" in x for x in self.problems(usbdec.data_bytes("DATA0", bytes(9)))))

    def test_bad_sync(self):
        def drop(events):
            return events[:1] + events[2:]
        self.assertTrue(self.problems(self.good, drop))

    def test_bus_fight_and_se1(self):
        bus = usbdec.UsbBus(usbdec.UsbSource([(5, usbdec.handshake_bytes("ACK"))]))
        for _ in range(10):
            bus.step(0x0C, 0x08)               # the CPU drives J while the peer drives K
        self.assertTrue(any("fight" in v for v in bus.violations))
        bus = usbdec.UsbBus(usbdec.UsbSource([]))
        bus.step(0x0C, 0x0C)
        self.assertTrue(any("both lines high" in v for v in bus.violations))


class ExampleTests(unittest.TestCase):
    """examples/usb_get_descriptor.asm against the device model."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(EXAMPLES, "usb_get_descriptor.asm")) as f:
            cls.source = f.read()

    def go(self, **kw):
        dev = usbdec.UsbDevice(**kw)
        cpu, bus, wire, words, result = run(self.source, dev)
        self.assertEqual(result, "halted")
        self.assertEqual(bus.violations, [])
        return cpu, dev, bus

    def test_transfer(self):
        cpu, dev, bus = self.go()
        self.assertEqual([e[0] for e in dev.events], ["SETUP", "SETUP-DATA", "IN", "DATA", "HOST-ACK"])
        self.assertEqual(dev.events[1][1], "8006000100004000")
        self.assertEqual(dev.events[-1], ("HOST-ACK", 8))
        self.assertEqual(received(cpu), b"\x80\xd2\x80\x4b" + dev.descriptor[:8] + bytes(
            [usbdec.crc16_of(dev.descriptor[:8]) & 255, usbdec.crc16_of(dev.descriptor[:8]) >> 8]))

    def test_device_clock_and_data(self):
        for skew in (-0.015, 0.015):
            for desc in (b"\xff" * 18, b"\x00" * 18, bytes(range(0xF8, 0xFF)) + b"\x7f" * 11):
                cpu, dev, bus = self.go(skew=skew, descriptor=desc)
                self.assertEqual(received(cpu)[4:12], desc[:8], (skew, desc))

    def test_device_delay(self):
        for delay in (40, 200, 280):                 # one to seven bit times (limit is 7.5)
            cpu, dev, bus = self.go(delay=delay)
            self.assertEqual(dev.events[-1], ("HOST-ACK", 8), delay)


if __name__ == "__main__":
    unittest.main()
