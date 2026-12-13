"""UART receive tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_uart_rx.py" -v

The host side is uartdec.line(), a UART sender that knows nothing about the CPU.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import sim
import uartdec

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")
BIT = 521                                   # cycles per bit used by the firmware
T = uartdec.CYCLES_PER_BIT                  # 520.83, what a real host sends


CAPTURE = """
        .equ RX_BIT, 0
        ldi  r5, {count}
loop:   call uart_rx
        bc   bad
        out  UIO_OUT, r0            ; good byte
        jmp  next
bad:    out  POUT, r0               ; byte with a framing error
next:   djnz r5, loop
        halt
        .include "../firmware/uart_rx.asm"
"""

ONE_CALL = """
        .equ RX_BIT, 0
        call uart_rx
        halt
        .include "../firmware/uart_rx.asm"
"""


def assemble_text(source):
    return asm.assemble(source, "<rx>", base_dir=EXAMPLES)[0]


def run_receiver(source, levels, max_cycles=3_000_000, reads=None):
    """Run a program with the RX line on ui[0]. reads, if a list, collects the cycle
    of every input read."""
    def inputs(cycle):
        if reads is not None:
            reads.append(cycle)
        return (levels[cycle] if cycle < len(levels) else 1, 0)

    cpu = sim.CPU(assemble_text(source), inputs=inputs, strict=True)
    result = cpu.run(max_cycles)
    return cpu, result


def events(cpu):
    """Bytes the capture program wrote: [('good'|'bad', value)] in order."""
    out = []
    for cycle, name, value in cpu.pin_log:
        if name == "UIO_OUT":
            out.append(("good", value))
        elif name == "POUT":
            out.append(("bad", value))
    return out


def good(data):
    return [("good", b) for b in data]


def frames_back_to_back(data, first=300, t=T, gap_bits=0.0):
    frames, start = [], first
    for b in data:
        frames.append((start, b))
        start += round((10 + gap_bits) * t)
    return frames, start


class SampleInstants(unittest.TestCase):
    """The receiver must look at the line at exactly the cycles the comments in
    firmware/uart_rx.asm promise, for either phase of the 2-cycle polling loop."""

    def check(self, edge, byte):
        levels = uartdec.line([(edge, byte)], edge + 6000)
        reads = []
        cpu, result = run_receiver(ONE_CALL, levels, reads=reads)
        self.assertEqual(result, "halted")
        self.assertEqual(cpu.regs[0], byte)
        self.assertEqual(cpu.c, 0)
        first_low = next(i for i, c in enumerate(reads) if c < len(levels) and levels[c] == 0)
        s = reads[first_low]
        self.assertIn(s - edge, (0, 1), "start edge found too late")
        expected = [s, s + 260] + [s + 780 + BIT * k for k in range(8)] + [s + 4948]
        self.assertEqual(reads[first_low:], expected)
        # and every sample is within 1.5 cycles of the middle of the sender's bit
        for k, c in enumerate(expected[1:], start=0):
            middle = edge + (k + 0.5) * T
            self.assertLessEqual(abs(c - middle), 1.6, f"sample {k} is off the bit middle")

    def test_even_edge(self):
        self.check(1000, 0xA5)

    def test_odd_edge(self):
        self.check(1001, 0x5A)


class Receive(unittest.TestCase):
    def test_hello(self):
        data = b"Hello\n"
        frames, end = frames_back_to_back(data, gap_bits=3)
        cpu, result = run_receiver(CAPTURE.format(count=len(data)), uartdec.line(frames, end + 100))
        self.assertEqual(result, "halted")
        self.assertEqual(events(cpu), good(data))

    def test_all_256_values_back_to_back(self):
        data = bytes(range(256))
        frames, end = frames_back_to_back(data)           # no gap between frames at all
        cpu, result = run_receiver(CAPTURE.format(count=0), uartdec.line(frames, end + 100))
        self.assertEqual(result, "halted")                 # count 0 = 256 iterations
        self.assertEqual(events(cpu), good(data))

    def test_each_value_after_a_long_idle(self):
        for byte in (0x00, 0xFF, 0x01, 0x80, 0x55, 0xAA):
            with self.subTest(byte=byte):
                levels = uartdec.line([(40_001, byte)], 48_000)
                cpu, _ = run_receiver(CAPTURE.format(count=1), levels)
                self.assertEqual(events(cpu), good([byte]))

    def test_baud_rate_tolerance(self):
        patterns = bytes([0x00, 0xFF, 0x55, 0xAA, 0x80, 0x01, 0x7F])
        for scale in (0.96, 1.04):
            with self.subTest(scale=scale):
                frames, end = frames_back_to_back(patterns, t=T * scale, gap_bits=1)
                cpu, _ = run_receiver(CAPTURE.format(count=len(patterns)), uartdec.line(frames, end + 100, t=T * scale))
                self.assertEqual(events(cpu), good(patterns))

    def test_far_off_baud_rate_fails(self):
        """Proves the tolerance test can fail: a sender 8% slow is not received correctly."""
        patterns = bytes([0x00, 0xFF, 0x55, 0xAA, 0x80, 0x01, 0x7F])
        for scale in (0.92, 1.08):
            with self.subTest(scale=scale):
                frames, end = frames_back_to_back(patterns, t=T * scale, gap_bits=1)
                cpu, _ = run_receiver(CAPTURE.format(count=len(patterns)), uartdec.line(frames, end + 100, t=T * scale),
                                      max_cycles=200_000)
                self.assertNotEqual(events(cpu), good(patterns))


class BadInput(unittest.TestCase):
    def test_glitch_is_ignored(self):
        # 100 cycles low (under half a bit), later a real byte
        levels = uartdec.line([(9000, 0x3C)], 15_000, low=[(2000, 2099), (5000, 5200)])
        cpu, result = run_receiver(CAPTURE.format(count=1), levels)
        self.assertEqual(result, "halted")
        self.assertEqual(events(cpu), good([0x3C]))

    def test_framing_error_is_flagged_and_receiver_recovers(self):
        frames = [(1000, 0x41, 0), (1000 + round(12 * T), 0x42)]
        cpu, result = run_receiver(CAPTURE.format(count=2), uartdec.line(frames, 20_000))
        self.assertEqual(result, "halted")
        self.assertEqual(events(cpu), [("bad", 0x41), ("good", 0x42)])

    def test_break_gives_one_error_then_waits_for_idle(self):
        # line held low for three frame times, then a normal byte
        low_end = 1000 + round(30 * T)
        frames = [(low_end + 2000, 0x7E)]
        cpu, result = run_receiver(CAPTURE.format(count=2), uartdec.line(frames, 30_000, low=[(1000, low_end)]))
        self.assertEqual(result, "halted")
        self.assertEqual(events(cpu), [("bad", 0x00), ("good", 0x7E)])


class Echo(unittest.TestCase):
    def test_echo(self):
        data = b"Hi!\n"
        frames, end = frames_back_to_back(data, first=2000, gap_bits=12)
        levels = uartdec.line(frames, end + 6000)
        with open(os.path.join(EXAMPLES, "uart_echo.asm")) as f:
            words = asm.assemble(f.read(), os.path.join(EXAMPLES, "uart_echo.asm"))[0]
        cpu = sim.CPU(words, inputs=lambda c: (levels[c] if c < len(levels) else 1, 0), strict=True)
        self.assertEqual(cpu.run(end + 6000), "max_cycles")
        wave = uartdec.waveform(cpu.pin_log, "POUT", 0, end + 6000)
        decoded, problems = uartdec.decode(wave)
        self.assertEqual(problems, [])
        self.assertEqual(decoded, data)
        # the echo of each byte starts in the middle of the received stop bit
        falling = [c for c, level in uartdec.edges(wave) if level == 0]
        for rx_start, _ in frames:
            tx_start = next(c for c in falling if c >= rx_start + 9 * T)
            self.assertAlmostEqual(tx_start - rx_start, 9.5 * T, delta=12)

    def test_frame_error_is_not_echoed(self):
        frames = [(2000, 0x41, 0)]
        levels = uartdec.line(frames, 20_000)
        path = os.path.join(EXAMPLES, "uart_echo.asm")
        with open(path) as f:
            words = asm.assemble(f.read(), path)[0]
        cpu = sim.CPU(words, inputs=lambda c: (levels[c] if c < len(levels) else 1, 0), strict=True)
        cpu.run(20_000)
        decoded, _ = uartdec.decode(uartdec.waveform(cpu.pin_log, "POUT", 0, 20_000))
        self.assertEqual(decoded, b"")


class Size(unittest.TestCase):
    def test_routine_is_small(self):
        words = assemble_text(ONE_CALL)
        self.assertLessEqual(len(words), 40, "uart_rx should stay small")

    def test_echo_fits_with_room_to_spare(self):
        path = os.path.join(EXAMPLES, "uart_echo.asm")
        with open(path) as f:
            words, _ = asm.assemble(f.read(), path)
        self.assertLessEqual(len(words), 64)


if __name__ == "__main__":
    unittest.main()
