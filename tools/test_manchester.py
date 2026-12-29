"""Manchester transmit tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_manchester.py" -v
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import manchesterdec
import sim
import uartdec

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")
SYNC = bytes([0x55, 0x55, 0xD5])                 # starts with a 0 bit, like an Ethernet preamble


def program_for(data, half):
    lines = ["        .equ MAN_BIT, 0", f"        .equ MAN_HALF, {half}", "        wait 100"]
    for byte in data:
        lines += [f"        ldi r0, {byte}", "        call manchester_tx"]
    lines += ["        wait 5", "        clrb POUT, MAN_BIT", "        halt",
              '        .include "../firmware/manchester_tx.asm"']
    return "\n".join(lines) + "\n"


def run_source(source, bit=0, max_cycles=2_000_000):
    words, _ = asm.assemble(source, "<manchester>", base_dir=EXAMPLES)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(max_cycles) == "halted"
    return cpu, uartdec.waveform(cpu.pin_log, "POUT", bit, cpu.cycle + 1)


def transmit(data, half):
    return run_source(program_for(data, half))


class DecoderItself(unittest.TestCase):
    def test_decodes_a_perfect_waveform(self):
        data = SYNC + bytes([0x00, 0xFF, 0xA5, 0x5A, 0x01, 0x80])
        for half in (3, 8, 30):
            self.assertEqual(manchesterdec.decode(manchesterdec.ideal_wave(data, half), half), (data, []))

    def test_rejects_an_edge_off_the_grid(self):
        wave = manchesterdec.ideal_wave(SYNC + b"\x42", 10)
        i = wave.index(1, 30) + 47                    # push one level change one cycle late
        while wave[i] == wave[i + 1]:
            i += 1
        wave[i] = wave[i + 1]
        self.assertTrue(manchesterdec.decode(wave, 10)[1])

    def test_a_missing_middle_edge_is_reported(self):
        wave = manchesterdec.ideal_wave(SYNC + b"\x42", 10)
        start = wave.index(1)
        for i in range(start + 3 * 20, start + 4 * 20):
            wave[i] = 1                               # one bit held high
        self.assertTrue(manchesterdec.decode(wave, 10)[1])

    def test_first_edge_must_be_a_zero_bit(self):
        wave = [0] * 10 + [0] * 10 + [1] * 10 + [0] * 30       # a 1 bit first: idle low looks like its first half
        self.assertTrue(manchesterdec.decode(wave, 10)[1])


class FirmwareOnSimulator(unittest.TestCase):
    def test_hello_example_is_exact_at_1_mbit(self):
        path = os.path.join(EXAMPLES, "manchester_hello.asm")
        with open(path) as f:
            words, _ = asm.assemble(f.read(), path)
        cpu = sim.CPU(words, strict=True)
        self.assertEqual(cpu.run(100000), "halted")
        wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)
        self.assertEqual(manchesterdec.decode(wave, 30), (SYNC + b"Hello\n", []))

    def test_every_byte_value_decodes_back_to_back(self):
        for first in range(0, 256, 64):
            data = SYNC + bytes(range(first, first + 64))
            cpu, wave = transmit(data, 30)
            self.assertEqual(manchesterdec.decode(wave, 30), (data, []), first)

    def test_all_speeds_from_the_minimum_half_bit_up(self):
        rng = random.Random(1)
        data = SYNC + bytes(rng.randrange(256) for _ in range(40))
        for half in (8, 9, 10, 17, 30, 100, 255, 256):
            cpu, wave = transmit(data, half)
            self.assertEqual(manchesterdec.decode(wave, half), (data, []), f"half bit {half}")

    def test_total_length_is_exactly_16_half_bits_per_byte(self):
        data = SYNC + b"Hello"
        half = 30
        cpu, wave = transmit(data, half)
        changes = manchesterdec.edges(wave)
        first, last = changes[0][0], changes[-1][0]
        self.assertEqual((last - first) % half, 0)
        self.assertLessEqual(last - first, len(data) * 16 * half)
        self.assertGreater(last - first, (len(data) * 16 - 3) * half)

    def test_a_half_bit_below_the_minimum_gives_a_wrong_waveform(self):
        data = SYNC + bytes([0xA5, 0x3C])
        cpu, wave = transmit(data, 7)
        self.assertNotEqual(manchesterdec.decode(wave, 7), (data, []))


class FastProbe(unittest.TestCase):
    """The 10 Mbit/s feasibility probe: 6 cycles per bit, half bit 3 cycles."""

    def test_one_byte_at_10_mbit(self):
        path = os.path.join(EXAMPLES, "manchester_fast_probe.asm")
        with open(path) as f:
            words, _ = asm.assemble(f.read(), path)
        cpu = sim.CPU(words, strict=True)
        self.assertEqual(cpu.run(1000), "halted")
        wave = uartdec.waveform(cpu.pin_log, "POUT", 7, cpu.cycle + 1)
        data, problems = manchesterdec.decode(wave, 3)
        self.assertEqual(problems, [])
        self.assertEqual(data[:1], b"\x55")
        changes = manchesterdec.edges(wave)
        self.assertEqual({b - a for (a, _), (b, _) in zip(changes, changes[1:])} - {3, 6}, set())


if __name__ == "__main__":
    unittest.main()
