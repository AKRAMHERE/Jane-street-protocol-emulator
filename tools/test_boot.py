"""Unit tests for the host side of the program loader (tools/boot.py)."""

import os
import random
import tempfile
import unittest

import asm
import boot
import isa

HERE = os.path.dirname(__file__)
EXAMPLES = os.path.join(HERE, "..", "examples")


class TestImage(unittest.TestCase):
    def test_pads_with_jump_to_self(self):
        img = boot.image([isa.halt()])
        self.assertEqual(len(img), 128)
        self.assertEqual(img[0], isa.halt())
        for a in range(1, 128):
            self.assertEqual(img[a], isa.jmp(a), f"word {a}")

    def test_full_program_is_unchanged(self):
        words = [isa.ldi(1, i & 0xFF) for i in range(128)]
        self.assertEqual(boot.image(words), words)

    def test_too_long_is_an_error(self):
        with self.assertRaises(ValueError):
            boot.image([0] * 129)

    def test_word_out_of_range_is_an_error(self):
        for bad in (-1, 0x10000):
            with self.assertRaises(ValueError):
                boot.image([bad])

    def test_empty_program_is_all_filler(self):
        self.assertEqual(boot.image([]), [isa.jmp(a) for a in range(128)])


class TestBits(unittest.TestCase):
    def test_most_significant_bit_first(self):
        self.assertEqual(boot.bits([0x8001]), [1] + [0] * 14 + [1])
        self.assertEqual(boot.bits([0x0001]), [0] * 15 + [1])
        self.assertEqual(boot.bits([0xA5C3]), [1, 0, 1, 0, 0, 1, 0, 1, 1, 1, 0, 0, 0, 0, 1, 1])

    def test_sixteen_bits_per_word(self):
        self.assertEqual(len(boot.bits(boot.image([isa.halt()]))), 128 * 16)


class TestWaveform(unittest.TestCase):
    def test_round_trip_for_random_programs(self):
        rng = random.Random(5)
        for period in (4, 5, 8, 13):
            words = [rng.randrange(0x10000) for _ in range(rng.randrange(1, 129))]
            wave = boot.waveform(words, period=period)
            self.assertEqual(boot.decode(wave), boot.image(words), f"period {period}")

    def test_length(self):
        wave = boot.waveform([isa.halt()], period=8, lead=4, tail=6)
        self.assertEqual(len(wave), 4 + 128 * 16 * 8 + 6 + 1)

    def test_enable_framing(self):
        wave = boot.waveform([isa.halt()], period=4, lead=3, tail=5)
        self.assertEqual([e for _, _, e in wave[:3]], [1, 1, 1])
        self.assertEqual(wave[-1][2], 0)
        self.assertTrue(all(e == 1 for _, _, e in wave[:-1]))
        last_rise = max(i for i in range(1, len(wave)) if wave[i][0] and not wave[i - 1][0])
        self.assertGreaterEqual(len(wave) - 1 - last_rise - 2, boot.MIN_TAIL)   # after the high phase

    def test_clock_phases_are_long_enough(self):
        for period in (4, 5, 6, 9):
            wave = boot.waveform([isa.halt()], period=period)
            runs, cur, n = [], wave[0][0], 0
            for clk, _, _ in wave:
                if clk == cur:
                    n += 1
                else:
                    runs.append((cur, n))
                    cur, n = clk, 1
            for level, length in runs[1:-1]:      # ignore the lead-in and the tail
                if level == 1:
                    self.assertEqual(length, period // 2)
                self.assertGreaterEqual(length, 2, f"period {period}")

    def test_data_changes_only_while_the_clock_is_low(self):
        wave = boot.waveform([0xA5C3, 0x0F0F], period=6)
        for i in range(1, len(wave)):
            if wave[i][1] != wave[i - 1][1]:
                # it changes in the cycle where boot_clk goes low, never while it is high
                self.assertEqual(wave[i][0], 0, f"data changed while boot_clk was high (cycle {i})")

    def test_data_is_stable_at_every_rising_edge(self):
        wave = boot.waveform([0xA5C3], period=4)
        for i in range(2, len(wave)):
            if wave[i][0] and not wave[i - 1][0]:
                self.assertEqual(wave[i - 2][1], wave[i][1])
                self.assertEqual(wave[i - 1][1], wave[i][1])

    def test_period_below_minimum_is_an_error(self):
        for period in (0, 1, 2, 3):
            with self.assertRaises(ValueError):
                boot.waveform([isa.halt()], period=period)

    def test_tail_below_minimum_is_an_error(self):
        with self.assertRaises(ValueError):
            boot.waveform([isa.halt()], tail=boot.MIN_TAIL - 1)

    def test_decoder_drops_a_partial_word(self):
        wave = boot.waveform([0x1111, 0x2222], period=4, pad=False)
        # cut the last 5 bits off the stream: the second word never completes
        keep = len(wave) - 1 - 6 - 5 * 4
        cut = wave[:keep] + [(0, 0, 1)] * 3 + [(0, 0, 0)]
        self.assertEqual(boot.decode(cut), [0x1111])

    def test_decoder_ignores_clock_when_disabled(self):
        wave = [(c, 1, 0) for c in (0, 1, 0, 1, 0, 1) * 20]
        self.assertEqual(boot.decode(wave), [])

    def test_decoder_stops_at_128_words(self):
        wave = boot.waveform([0x1234] * 128 + [0xDEAD, 0xBEEF], period=4, pad=False)
        self.assertEqual(boot.decode(wave), [0x1234] * 128)


class TestPins(unittest.TestCase):
    def test_pin_positions(self):
        self.assertEqual(boot.pin_byte(1, 0, 0), 0x20)     # BOOT_CLK  = ui[5]
        self.assertEqual(boot.pin_byte(0, 1, 0), 0x40)     # BOOT_DATA = ui[6]
        self.assertEqual(boot.pin_byte(0, 0, 1), 0x80)     # BOOT_EN   = ui[7]
        self.assertEqual(boot.pin_byte(1, 1, 1, other=0xFF), 0xFF)
        self.assertEqual(boot.pin_byte(0, 0, 0, other=0xFF), 0x1F)


class TestCommandLine(unittest.TestCase):
    def test_writes_bits_and_wave(self):
        with tempfile.TemporaryDirectory() as d:
            b, w = os.path.join(d, "b.txt"), os.path.join(d, "w.txt")
            rc = boot.main([os.path.join(EXAMPLES, "uart_hello.asm"), "-o", b, "--wave", w, "--period", "6"])
            self.assertEqual(rc, 0)
            with open(b) as f:
                stream = [int(x) for x in f.read().split()]
            with open(os.path.join(EXAMPLES, "uart_hello.asm")) as f:
                words, _ = asm.assemble(f.read(), "uart_hello.asm", base_dir=EXAMPLES)
            self.assertEqual(stream, boot.bits(boot.image(words)))
            with open(w) as f:
                wave = [tuple(int(x) for x in line.split()) for line in f]
            self.assertEqual(boot.decode(wave), boot.image(words))

    def test_assembler_error_gives_nonzero_exit(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "bad.asm")
            with open(src, "w") as f:
                f.write("        frobnicate r1\n")
            self.assertEqual(boot.main([src]), 1)


if __name__ == "__main__":
    unittest.main()
