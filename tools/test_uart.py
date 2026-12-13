"""UART transmit tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_uart.py" -v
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
BIT = 521                                  # cycles per bit that the firmware produces


def ideal_wave(data, t=uartdec.CYCLES_PER_BIT, idle=50, stop_extra=0.0):
    """A perfect 8N1 waveform for the given bytes (for testing the decoder itself)."""
    levels = [0] * 5 + [1] * idle
    for byte in data:
        bits = [0] + [(byte >> k) & 1 for k in range(8)] + [1]
        for index, b in enumerate(bits):
            n = round((index + 1) * t) - round(index * t)
            levels += [b] * n
        levels += [1] * round(stop_extra * t)
    return levels + [1] * 20


def program_for(data):
    lines = ["        .equ TX_BIT, 0", "        setb POUT, TX_BIT", "        wait 100"]
    for byte in data:
        lines += [f"        ldi r0, {byte}", "        call uart_tx"]
    lines += ["        halt", '        .include "../firmware/uart_tx.asm"']
    return "\n".join(lines) + "\n"


COUNTING_PROGRAM = """
        .equ TX_BIT, 0
        setb POUT, TX_BIT
        wait 100
        ldi  r3, 0                  ; value to send
        ldi  r4, 1
send:   mov  r0, r3
        call uart_tx
        add  r3, r4                 ; Z is set when r3 wraps from 255 to 0
        bnz  send
        halt
        .include "../firmware/uart_tx.asm"
"""


def run_source(source, max_cycles=3_000_000):
    words, _ = asm.assemble(source, "<uart>", base_dir=EXAMPLES)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(max_cycles) == "halted"
    return cpu, uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)


def transmit(data):
    return run_source(program_for(data))


class DecoderItself(unittest.TestCase):
    def test_decodes_a_perfect_waveform(self):
        data = bytes([0x48, 0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80])
        self.assertEqual(uartdec.decode(ideal_wave(data)), (data, []))

    def test_tolerates_small_baud_error_and_rejects_large(self):
        data = bytes([0x55, 0xA5, 0x3C, 0xC3])
        for factor in (0.985, 1.0, 1.015):
            got, problems = uartdec.decode(ideal_wave(data, uartdec.CYCLES_PER_BIT * factor))
            self.assertEqual((got, problems), (data, []), factor)
        got, _ = uartdec.decode(ideal_wave(data, uartdec.CYCLES_PER_BIT * 1.12))
        self.assertNotEqual(got, data, "a 12% baud error must not decode correctly")

    def test_reports_framing_error(self):
        wave = ideal_wave(b"\x41")
        start = wave.index(0, 6)                         # first falling edge after the reset-low prefix
        t = uartdec.CYCLES_PER_BIT
        for i in range(start + round(9 * t), start + round(10 * t)):
            wave[i] = 0                                  # stop bit held low
        data, problems = uartdec.decode(wave)
        self.assertEqual(data, b"\x41")
        self.assertTrue(any("stop bit is low" in p for p in problems), problems)

    def test_ignores_a_short_glitch(self):
        wave = [0] * 3 + [1] * 100 + [0] * 20 + [1] * 2000
        self.assertEqual(uartdec.decode(wave)[0], b"")
        self.assertTrue(uartdec.decode(wave)[1])

    def test_reset_low_level_is_not_a_start_bit(self):
        self.assertEqual(uartdec.decode([0] * 5 + [1] * 5000), (b"", []))

    def test_waveform_applies_changes_from_the_stamped_cycle(self):
        log = [(3, "POUT", 0b10), (6, "POUT", 0b00), (4, "UIO_OUT", 0xFF)]
        self.assertEqual(uartdec.waveform(log, "POUT", 1, 8), [0, 0, 0, 1, 1, 1, 0, 0])


class FirmwareOnSimulator(unittest.TestCase):
    def test_hello(self):
        path = os.path.join(EXAMPLES, "uart_hello.asm")
        with open(path) as f:
            words, _ = asm.assemble(f.read(), path)
        cpu = sim.CPU(words, strict=True)
        self.assertEqual(cpu.run(100000), "halted")
        wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)
        self.assertEqual(uartdec.decode(wave), (b"Hello\n", []))

    def test_edge_case_bytes(self):
        data = bytes([0x00, 0xFF, 0x55, 0xAA, 0x01, 0x80, 0x7F, 0xFE, 0x0F, 0xF0, 0x81, 0x18])
        cpu, wave = transmit(data)
        self.assertEqual(uartdec.decode(wave), (data, []))

    def test_all_256_values(self):
        cpu, wave = run_source(COUNTING_PROGRAM)     # 256 frames, about 1.3 million cycles
        self.assertEqual(uartdec.decode(wave), (bytes(range(256)), []))

    def test_edges_are_exactly_521_cycles_apart_in_every_frame(self):
        data = bytes([0x00, 0xFF, 0x55, 0xAA, 0x0F, 0xF0, 0x81])
        cpu, wave = transmit(data)
        starts = self._frame_starts(wave, len(data))
        self.assertEqual(len(starts), len(data))
        for start in starts:
            for c in uartdec.frame_edges(wave, start, BIT):
                self.assertEqual((c - start) % BIT, 0, f"edge at {c} is off the 521-cycle grid of the frame at {start}")

    @staticmethod
    def _frame_starts(wave, count):
        """Start edges found by following the 521-cycle frame structure, not by the decoder."""
        starts, i = [], 1
        while len(starts) < count and i < len(wave):
            if wave[i - 1] == 1 and wave[i] == 0:
                starts.append(i)
                i += 10 * BIT                 # jump to the end of the frame
            else:
                i += 1
        return starts

    def test_stop_bit_is_at_least_one_bit_long_between_frames(self):
        # 0x00 frames put the line low until the stop bit, so each frame has exactly
        # one rising edge (stop bit) and one falling edge (next start bit).
        cpu, wave = transmit(bytes([0x00, 0x00, 0x00, 0x00]))
        ev = uartdec.edges(wave)
        rising = [c for c, lvl in ev if lvl == 1][1:]       # [0] is the idle line going high at the start
        falling = [c for c, lvl in ev if lvl == 0]
        self.assertEqual((len(rising), len(falling)), (4, 4))
        for stop_edge, next_start in zip(rising, falling[1:]):
            self.assertGreaterEqual(next_start - stop_edge, BIT, "line must stay high a full bit before the next start")

    def test_baud_rate_error_is_under_a_tenth_of_a_percent(self):
        self.assertLess(abs(BIT - uartdec.CYCLES_PER_BIT) / uartdec.CYCLES_PER_BIT, 0.001)

    def test_program_fits_with_room_to_spare(self):
        words, _ = asm.assemble(program_for(b"Hello\n"), "<uart>", base_dir=EXAMPLES)
        self.assertLessEqual(len(words), 40)


if __name__ == "__main__":
    unittest.main()
