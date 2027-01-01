"""SPI master tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_spi.py" -v

The slave is spidec.SpiSlave, a model that knows nothing about the CPU. It is fed the
master's output pins every cycle and drives MISO in return.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import sim
import spidec

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")

SCK, MOSI, CS, MISO = 1, 2, 3, 1             # pin bits used by the examples and tests
RATES = {"1 MHz": (24, 26), "2 MHz": (9, 11), "4 MHz": (1, 4), "5 MHz": (1, 1)}

HEADER = """
        .equ SCK_BIT,  1
        .equ MOSI_BIT, 2
        .equ CS_BIT,   3
        .equ MISO_BIT, 1
        .equ SPI_W1,   {w1}
        .equ SPI_W2,   {w2}
"""


def transaction(data, w1, w2):
    """Select the slave, send each byte, store each reply on UIO_OUT, deselect."""
    lines = [HEADER.format(w1=w1, w2=w2), "        setb POUT, CS_BIT", "        wait 100",
             "        clrb POUT, CS_BIT", "        wait 10"]
    for b in data:
        lines += [f"        ldi  r0, {b}", "        call spi_xfer", "        out  UIO_OUT, r0"]
    lines += ["        wait 10", "        setb POUT, CS_BIT", "        halt",
              '        .include "../firmware/spi.asm"']
    return "\n".join(lines) + "\n"


def counting(w1, w2):
    """Send 0 to 255 in one transaction, store each reply."""
    return HEADER.format(w1=w1, w2=w2) + """
        setb POUT, CS_BIT
        wait 100
        clrb POUT, CS_BIT
        wait 10
        ldi  r4, 0
        ldi  r6, 1
loop:   mov  r0, r4
        call spi_xfer
        out  UIO_OUT, r0
        add  r4, r6                 ; Z is set when r4 wraps from 255 to 0
        bnz  loop
        wait 10
        setb POUT, CS_BIT
        halt
        .include "../firmware/spi.asm"
"""


class Bus:
    """Connects a slave to a running simulator: feeds it the master's pins, cycle by cycle,
    and returns MISO as the input pin. reads collects the cycle of every input read."""

    def __init__(self, slave):
        self.slave, self.cpu = slave, None
        self.fed, self.pout, self.i = -1, 0, 0
        self.reads = []
        self.recording = True

    def __call__(self, cycle):
        if self.recording:
            self.reads.append(cycle)
        log = self.cpu.pin_log
        while self.fed < cycle:
            self.fed += 1
            while self.i < len(log) and log[self.i][0] <= self.fed:
                if log[self.i][1] == "POUT":
                    self.pout = log[self.i][2]
                self.i += 1
            self.slave.feed(self.pout)
        return (self.slave.miso << MISO, 0)


def run_master(source, replies, max_cycles=3_000_000):
    words = asm.assemble(source, "<spi>", base_dir=EXAMPLES)[0]
    slave = spidec.SpiSlave(replies, cs_bit=CS, sck_bit=SCK, mosi_bit=MOSI)
    bus = Bus(slave)
    cpu = sim.CPU(words, inputs=bus, strict=True)
    bus.cpu = cpu
    assert cpu.run(max_cycles) == "halted"
    bus.recording = False
    # let the slave see the rest of the waveform (the last clock fall, chip select rising)
    for c in range(bus.fed + 1, cpu.cycle + 5):
        bus(c)
    return cpu, slave, bus


def waveform(cpu, length):
    out, current, i = [], 0, 0
    changes = [(c, v) for c, n, v in cpu.pin_log if n == "POUT"]
    for cycle in range(length):
        while i < len(changes) and changes[i][0] <= cycle:
            current = changes[i][1]
            i += 1
        out.append(current)
    return out


def received(cpu):
    return [v for c, n, v in cpu.pin_log if n == "UIO_OUT"]


class SlaveModel(unittest.TestCase):
    """The slave must be right before it can judge the master."""

    def drive(self, slave, steps):
        for pins in steps:
            slave.feed(pins)

    def bitbang(self, slave, byte, replies_seen):
        """Send one byte by hand: set up MOSI, rise, fall. Returns the byte read on MISO."""
        got = 0
        for k in range(7, -1, -1):
            bit = (byte >> k) & 1
            self.drive(slave, [bit << MOSI] * 3)                  # MOSI settles, clock low
            self.drive(slave, [(bit << MOSI) | (1 << SCK)] * 3)   # clock high
            got = (got << 1) | slave.miso
            self.drive(slave, [bit << MOSI] * 3)                  # clock low again
        return got

    def test_roundtrip(self):
        slave = spidec.SpiSlave([[0xA5, 0x3C]])
        self.drive(slave, [1 << CS] * 3)                                   # deselected
        self.drive(slave, [0] * 3)                                         # select
        self.assertEqual(slave.miso, 1, "first reply bit is ready as soon as chip select falls")
        first = self.bitbang(slave, 0x96, None)
        second = self.bitbang(slave, 0x0F, None)
        self.drive(slave, [1 << CS] * 3)
        self.assertEqual((first, second), (0xA5, 0x3C))
        self.assertEqual(slave.transactions, [[0x96, 0x0F]])
        self.assertEqual(slave.violations, [])

    def test_ignores_the_reset_state(self):
        slave = spidec.SpiSlave([[0xFF]])
        self.drive(slave, [0] * 20)                                        # POUT = 0 after reset
        self.assertEqual(slave.transactions, [])
        self.assertEqual(slave.miso, 0)

    def test_flags_chip_select_released_mid_byte(self):
        slave = spidec.SpiSlave([[0x00]])
        self.drive(slave, [1 << CS] * 2 + [0] * 2 + [(1 << SCK)] * 2)       # one clock edge
        self.drive(slave, [1 << CS] * 2)
        self.assertTrue(any("middle of a byte" in v for v in slave.violations))

    def test_second_transaction_uses_second_reply_list(self):
        slave = spidec.SpiSlave([[0x11], [0x22]])
        for expected in (0x11, 0x22):
            self.drive(slave, [1 << CS] * 3 + [0] * 3)
            self.assertEqual(self.bitbang(slave, 0, None), expected)
        self.assertEqual(len(slave.transactions), 2)


class Basics(unittest.TestCase):
    def test_flash_id_example(self):
        path = os.path.join(EXAMPLES, "spi_read_id.asm")
        with open(path) as f:
            words = asm.assemble(f.read(), path)[0]
        slave = spidec.SpiSlave([[0xFF, 0xEF, 0x40, 0x18]], cs_bit=CS, sck_bit=SCK, mosi_bit=MOSI)
        bus = Bus(slave)
        cpu = sim.CPU(words, inputs=bus, strict=True)
        bus.cpu = cpu
        self.assertEqual(cpu.run(100_000), "halted")
        self.assertEqual(cpu.regs[5:8], [0xEF, 0x40, 0x18])
        self.assertEqual(slave.transactions, [[0x9F, 0, 0, 0]])
        self.assertEqual(slave.violations, [])

    def test_all_values_each_way_at_every_speed(self):
        replies = [(i * 7 + 3) & 0xFF for i in range(256)]
        for name, (w1, w2) in RATES.items():
            with self.subTest(rate=name):
                cpu, slave, _ = run_master(counting(w1, w2), [replies])
                self.assertEqual(slave.transactions, [list(range(256))])
                self.assertEqual(received(cpu), replies)
                self.assertEqual(slave.violations, [])

    def test_two_transactions(self):
        replies = [[0x10, 0x11], [0x20, 0x21]]
        src = HEADER.format(w1=24, w2=26) + """
        setb POUT, CS_BIT
        wait 100
        clrb POUT, CS_BIT
        wait 10
        ldi r0, 0xA1
        call spi_xfer
        out UIO_OUT, r0
        ldi r0, 0xA2
        call spi_xfer
        out UIO_OUT, r0
        wait 10
        setb POUT, CS_BIT
        wait 20
        clrb POUT, CS_BIT
        wait 10
        ldi r0, 0xB1
        call spi_xfer
        out UIO_OUT, r0
        ldi r0, 0xB2
        call spi_xfer
        out UIO_OUT, r0
        wait 10
        setb POUT, CS_BIT
        halt
        .include "../firmware/spi.asm"
"""
        cpu, slave, _ = run_master(src, replies)
        self.assertEqual(slave.transactions, [[0xA1, 0xA2], [0xB1, 0xB2]])
        self.assertEqual(received(cpu), [0x10, 0x11, 0x20, 0x21])


class Timing(unittest.TestCase):
    """Edge positions are exact, as promised in the comments of firmware/spi.asm."""

    DATA = [0x00, 0xFF, 0xA5, 0x5A, 0x01, 0x80, 0x69, 0x96]

    def check(self, w1, w2):
        cpu, slave, bus = run_master(transaction(self.DATA, w1, w2), [self.DATA])
        n = cpu.cycle + 5
        w = waveform(cpu, n)
        sck = [(v >> SCK) & 1 for v in w]
        mosi = [(v >> MOSI) & 1 for v in w]
        cs = [(v >> CS) & 1 for v in w]
        rises = [c for c in range(1, n) if sck[c] and not sck[c - 1]]
        falls = [c for c in range(1, n) if not sck[c] and sck[c - 1]]
        self.assertEqual(len(rises), 8 * len(self.DATA))
        self.assertEqual(len(falls), len(rises))
        period, high, low = 10 + w1 + w2, 4 + w2, 6 + w1

        for r, f in zip(rises, falls):
            self.assertEqual(f - r, high, "clock high time")
        for byte in range(len(self.DATA)):
            r = rises[8 * byte:8 * byte + 8]
            f = falls[8 * byte:8 * byte + 8]
            for k in range(7):
                self.assertEqual(r[k + 1] - r[k], period, "bit period")
                self.assertEqual(r[k + 1] - f[k], low, "clock low time")
        # slave samples the right data
        self.assertEqual(slave.transactions, [self.DATA])
        # MOSI: at least 2 + w1 cycles of setup before each rising edge, 8 + w2 of hold after it
        changes = [c for c in range(1, n) if mosi[c] != mosi[c - 1]]
        setups, holds = [], []
        for r in rises:
            before = [c for c in changes if c <= r]
            after = [c for c in changes if c > r]
            if before:
                setups.append(r - before[-1])
            if after:
                holds.append(after[0] - r)
        self.assertGreaterEqual(min(setups), 2 + w1)
        self.assertEqual(min(setups), 2 + w1, "tightest setup should be exactly 2 + SPI_W1")
        self.assertEqual(min(holds), 8 + w2)
        # the clock idles low and chip select frames the whole transfer
        cs_fall = next(c for c in range(1, n) if not cs[c] and cs[c - 1])
        cs_rise = max(c for c in range(1, n) if cs[c] and not cs[c - 1])
        self.assertGreaterEqual(rises[0] - cs_fall, 10)
        self.assertGreaterEqual(cs_rise - falls[-1], 10)
        self.assertEqual(sum(sck[:cs_fall]) + sum(sck[cs_rise:]), 0, "clock must be low outside the transfer")
        self.assertEqual(slave.violations, [])
        # MISO is taken from the pin w2 - 1 cycles after the rising edge, 5 before the falling edge
        reads = [c for c in bus.reads if rises[0] - 5 <= c <= falls[-1] + 5]
        self.assertEqual(reads, [r + w2 - 1 for r in rises])
        self.assertEqual(reads, [f - 5 for f in falls])

    def test_1_mhz(self):
        self.check(*RATES["1 MHz"])

    def test_2_mhz(self):
        self.check(*RATES["2 MHz"])

    def test_4_mhz(self):
        self.check(*RATES["4 MHz"])

    def test_5_mhz_fastest(self):
        self.check(*RATES["5 MHz"])

    def test_frequencies(self):
        """The rate table in the comments is true."""
        for name, (w1, w2) in RATES.items():
            self.assertAlmostEqual(60e6 / (10 + w1 + w2) / 1e6, float(name.split()[0]), places=6)


class Size(unittest.TestCase):
    def test_routine_is_small(self):
        words = asm.assemble(transaction([1], 24, 26), "<spi>", base_dir=EXAMPLES)[0]
        self.assertLessEqual(len(words), 64)


if __name__ == "__main__":
    unittest.main()
