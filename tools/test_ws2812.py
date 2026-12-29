"""WS2812 transmit tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_ws2812.py" -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import sim
import uartdec
import ws2812dec

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")


def program_for(data, tbit=75, t0h=20, t1h=48, latch=True):
    lines = ["        .equ WS_BIT, 0", f"        .equ WS_TBIT, {tbit}", f"        .equ WS_T0H, {t0h}",
             f"        .equ WS_T1H, {t1h}", "        wait 100"]
    for byte in data:
        lines += [f"        ldi r0, {byte}", "        call ws2812_byte"]
    if latch:
        lines.append("        call ws2812_latch")
    lines += ["        halt", '        .include "../firmware/ws2812.asm"']
    return "\n".join(lines) + "\n"


def run_source(source, max_cycles=2_000_000):
    words, _ = asm.assemble(source, "<ws2812>", base_dir=EXAMPLES)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(max_cycles) == "halted"
    return cpu, uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)


class DecoderItself(unittest.TestCase):
    def test_decodes_a_perfect_waveform(self):
        data = bytes([0x00, 0xFF, 0xA5, 0x5A, 0x01, 0x80])
        self.assertEqual(ws2812dec.decode(ws2812dec.ideal_wave(data)), (data, []))
        self.assertEqual(ws2812dec.decode(ws2812dec.ideal_wave(data), ws2812dec.NEWER), (data, []))

    def test_a_pulse_that_is_too_long_is_reported(self):
        data, problems = ws2812dec.decode(ws2812dec.ideal_wave(b"\x00", t0h=34))
        self.assertTrue(problems)

    def test_a_short_latch_is_reported(self):
        self.assertTrue(ws2812dec.decode(ws2812dec.ideal_wave(b"\x55", latch=500))[1])

    def test_newer_limits_reject_the_classic_nominal_zero(self):
        # 0.4 us (24 cycles) is inside the classic limits but above 380 ns
        wave = ws2812dec.ideal_wave(b"\x00", t0h=24)
        self.assertEqual(ws2812dec.decode(wave)[1], [])
        self.assertTrue(ws2812dec.decode(wave, ws2812dec.NEWER)[1])


class FirmwareOnSimulator(unittest.TestCase):
    def test_strip_example_decodes_under_both_limit_sets(self):
        path = os.path.join(EXAMPLES, "ws2812_strip.asm")
        with open(path) as f:
            words, _ = asm.assemble(f.read(), path)
        cpu = sim.CPU(words, strict=True)
        self.assertEqual(cpu.run(100000), "halted")
        wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)
        expected = bytes([0, 255, 0, 255, 0, 0, 0, 0, 255])
        for spec in (ws2812dec.CLASSIC, ws2812dec.NEWER):
            self.assertEqual(ws2812dec.decode(wave, spec), (expected, []))

    def test_every_byte_value(self):
        for first in range(0, 256, 64):
            data = bytes(range(first, first + 64))
            cpu, wave = run_source(program_for(data))
            self.assertEqual(ws2812dec.decode(wave), (data, []), first)

    def test_pulse_widths_and_periods_are_exact(self):
        data = bytes([0x00, 0xFF, 0x55, 0xAA, 0x0F, 0xF0, 0x81])
        cpu, wave = run_source(program_for(data))
        found = ws2812dec.pulses(wave)
        self.assertEqual(len(found), 8 * len(data))
        for index, (rise, high, low) in enumerate(found):
            bit = (data[index // 8] >> (7 - index % 8)) & 1
            self.assertEqual(high, 48 if bit else 20, f"bit {index}")
            if index + 1 < len(found):
                period = found[index + 1][0] - rise
                last_in_byte = index % 8 == 7
                self.assertEqual(period, 75 + (4 if last_in_byte else 0), f"bit {index}")

    def test_the_latch_is_about_300_us(self):
        cpu, wave = run_source(program_for(b"\x01"))
        rise, high, low = ws2812dec.pulses(wave)[-1]
        end_low = len(wave) - 1 - (rise + high)
        self.assertGreater(end_low, 17000)
        self.assertLess(end_low, 19000)

    def test_other_timings_hold_their_period(self):
        data = bytes([0x00, 0xFF, 0xA5])
        for tbit, t0h, t1h in ((75, 24, 48), (75, 15, 40), (150, 40, 100), (60, 12, 36)):
            cpu, wave = run_source(program_for(data, tbit, t0h, t1h))
            found = ws2812dec.pulses(wave)
            for index, (rise, high, low) in enumerate(found[:-1]):
                bit = (data[index // 8] >> (7 - index % 8)) & 1
                self.assertEqual(high, t1h if bit else t0h, (tbit, t0h, t1h, index))
                expected = tbit + (4 if index % 8 == 7 else 0)
                self.assertEqual(found[index + 1][0] - rise, expected, (tbit, t0h, t1h, index))


if __name__ == "__main__":
    unittest.main()
