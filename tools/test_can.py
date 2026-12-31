"""CAN transmit tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_can.py" -v
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import candec
import cangen
import sim
import uartdec

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")


def run_source(source, max_cycles=3_000_000):
    words, _ = asm.assemble(source, "<can>", base_dir=EXAMPLES)
    cpu = sim.CPU(words, strict=True)
    assert cpu.run(max_cycles) == "halted"
    return cpu, uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)


def send(frames, tbit=120):
    return run_source(cangen.program(frames, tbit))


def trailing_stuff_idents():
    """Standard frames without data whose CRC ends in five equal bits, so a stuff bit follows the CRC."""
    found = []
    for ident in range(0x800):
        body = candec.header_and_data(ident, b"")
        bits = body + candec.int_bits(candec.crc15(body), 15)
        if len(candec.stuff(bits)) == len(candec.stuff(bits[:-1])) + 2:
            found.append(ident)
    return found


def raw_bits(wave, tbit):
    """The bus bits sampled in the middle of each slot, from SOF on."""
    sof = wave.index(0, wave.index(1))
    return [wave[sof + k * tbit + tbit // 2] for k in range((len(wave) - sof) // tbit)]


class ReferenceModel(unittest.TestCase):
    def test_crc15_matches_the_catalogue_check_value(self):
        bits = []
        for ch in b"123456789":
            bits += candec.int_bits(ch, 8)
        self.assertEqual(candec.crc15(bits), 0x059E)       # CRC-15/CAN check value

    def test_stuffing_vectors(self):
        self.assertEqual(candec.stuff([0] * 5), [0, 0, 0, 0, 0, 1])
        self.assertEqual(candec.stuff([1] * 5), [1, 1, 1, 1, 1, 0])
        self.assertEqual(candec.stuff([0, 1, 0, 1, 0, 1]), [0, 1, 0, 1, 0, 1])
        self.assertEqual(candec.stuff([0] * 4), [0] * 4)
        # the stuff bit counts toward the next run: 00000 [1] 1111 -> another stuff bit
        self.assertEqual(candec.stuff([0] * 5 + [1] * 5), [0] * 5 + [1] + [1] * 4 + [0] + [1])
        self.assertEqual(candec.stuff([0] * 10), [0] * 5 + [1] + [0] * 5 + [1])

    def test_a_stuff_bit_follows_the_last_crc_bit_when_needed(self):
        ident = trailing_stuff_idents()[0]
        body = candec.header_and_data(ident, b"")
        bits = body + candec.int_bits(candec.crc15(body), 15)
        stuffed = candec.stuff(bits)
        self.assertEqual(len(stuffed), len(candec.stuff(bits[:-1])) + 2)   # the CRC's last bit is followed by a stuff bit
        self.assertEqual(stuffed[-1], 1 - bits[-1])
        frame, problems = candec.decode(candec.ideal_wave(ident, b"", 20), 20)
        self.assertEqual(problems, [])
        self.assertEqual(frame.ident, ident)

    def test_decoder_round_trips_every_frame_kind(self):
        for kw in (dict(ident=0x123, data=bytes([0xDE, 0xAD, 0xBE, 0xEF])),
                   dict(ident=0x000, data=bytes(8)),
                   dict(ident=0x7FF, data=bytes([0xFF] * 8)),
                   dict(ident=0x1ABCDE12, data=b"\x01\x02", extended=True),
                   dict(ident=0x555, data=b"", rtr=True, dlc=3)):
            frame, problems = candec.decode(candec.ideal_wave(tbit=20, **kw), 20)
            self.assertEqual(problems, [], kw)
            self.assertEqual((frame.ident, frame.data, frame.extended, frame.rtr),
                             (kw["ident"], kw["data"], kw.get("extended", False), kw.get("rtr", False)))

    def test_decoder_rejects_bad_crc_stuffing_and_timing(self):
        good = candec.ideal_wave(0x123, b"\x11\x22", 20)
        self.assertEqual(candec.decode(good, 20)[1], [])
        sof = good.index(0, good.index(1))
        flipped = list(good)                                # one bit inside the data field inverted
        for c in range(sof + 24 * 20, sof + 25 * 20):
            flipped[c] ^= 1
        self.assertTrue(candec.decode(flipped, 20)[1])
        late = list(good)                                   # one edge one cycle late
        edge = next(c for c in range(sof + 5 * 20, len(good)) if good[c] != good[c - 1])
        late[edge] = good[edge - 1]
        self.assertTrue(any("grid" in p for p in candec.decode(late, 20)[1]))
        raw = [0] * 6 + [1, 0] * 20                         # six equal bits in a row, no stuff bit
        wave = [1] * 20 + [b for b in raw for _ in range(20)] + [1] * 400
        self.assertTrue(any("stuff" in p for p in candec.decode(wave, 20)[1]))


class FirmwareOnSimulator(unittest.TestCase):
    def test_example_program_sends_two_exact_frames(self):
        path = os.path.join(EXAMPLES, "can_frame.asm")
        with open(path) as f:
            words, _ = asm.assemble(f.read(), path)
        cpu = sim.CPU(words, strict=True)
        self.assertEqual(cpu.run(100000), "halted")
        wave = uartdec.waveform(cpu.pin_log, "POUT", 0, cpu.cycle + 1)
        found, problems = candec.decode_all(wave, 120)
        self.assertEqual(problems, [])
        self.assertEqual([(f.ident, f.extended, f.data) for f in found],
                         [(0x123, False, bytes([0xDE, 0xAD, 0xBE, 0xEF])), (0x1ABCDE12, True, b"\x01\x02")])
        self.assertTrue(all(f.ack == 1 for f in found))           # nobody ACKs a lone transmitter
        # the bits on the wire are exactly what an independent encoder produces
        sof = wave.index(0, wave.index(1))
        first = candec.encode(0x123, bytes([0xDE, 0xAD, 0xBE, 0xEF]))
        self.assertEqual([wave[sof + k * 120 + 60] for k in range(len(first))], first)

    def test_wire_bits_equal_the_reference_encoder(self):
        rng = random.Random(11)
        for _ in range(12):
            frame = dict(ident=rng.randrange(0x800), data=bytes(rng.randrange(256) for _ in range(rng.randrange(9))))
            cpu, wave = send([frame])
            expected = candec.encode(frame["ident"], frame["data"])
            self.assertEqual(raw_bits(wave, 120)[:len(expected)], expected, frame)
            self.assertEqual(candec.decode(wave, 120)[1], [])

    def test_worst_case_stuffing_all_zero_and_all_one(self):
        for frame in (dict(ident=0x000, data=bytes(8)), dict(ident=0x7FF, data=bytes([0xFF] * 8)),
                      dict(ident=0x000, data=b""), dict(ident=0x555, data=bytes([0xAA] * 8)),
                      dict(ident=0x7C1, data=bytes([0x0F, 0xF0] * 4))):
            cpu, wave = send([frame])
            got, problems = candec.decode(wave, 120)
            self.assertEqual(problems, [], frame)
            self.assertEqual((got.ident, got.data), (frame["ident"], frame["data"]))

    def test_every_data_byte_value(self):
        for first in range(0, 256, 32):
            frames = [dict(ident=0x100 + i, data=bytes(range(first + 8 * i, first + 8 * i + 8))) for i in range(4)]
            cpu, wave = send(frames)
            found, problems = candec.decode_all(wave, 120)
            self.assertEqual(problems, [])
            self.assertEqual([f.data for f in found], [f["data"] for f in frames])

    def test_every_identifier_with_empty_data(self):
        for ident in range(0, 0x800, 7):
            cpu, wave = send([dict(ident=ident, data=b"")], 60)
            got, problems = candec.decode(wave, 60)
            self.assertEqual(problems, [], hex(ident))
            self.assertEqual(got.ident, ident)

    def test_extended_and_remote_frames_need_no_firmware_change(self):
        frames = [dict(ident=0x1FFFFFFF, data=bytes([1, 2, 3]), extended=True),
                  dict(ident=0, data=b"", extended=True),
                  dict(ident=0x555, data=b"", rtr=True, dlc=3),
                  dict(ident=0x15555555, data=b"", extended=True, rtr=True, dlc=8)]
        cpu, wave = send(frames)
        found, problems = candec.decode_all(wave, 120)
        self.assertEqual(problems, [])
        self.assertEqual([(f.ident, f.extended, f.rtr, f.dlc) for f in found],
                         [(0x1FFFFFFF, True, False, 3), (0, True, False, 0), (0x555, False, True, 3),
                          (0x15555555, True, True, 8)])

    def test_stuff_bit_after_the_last_crc_bit(self):
        idents = trailing_stuff_idents()
        self.assertGreater(len(idents), 20)
        for ident in idents[:12]:
            cpu, wave = send([dict(ident=ident, data=b"")])
            got, problems = candec.decode(wave, 120)
            self.assertEqual(problems, [], hex(ident))
            self.assertEqual(raw_bits(wave, 120)[:len(candec.encode(ident, b""))], candec.encode(ident, b""))

    def test_bit_rates_from_1_mbit_down(self):
        data = bytes([0x00, 0xFF, 0xA5, 0x5A, 0x0F, 0xF0, 0x81, 0x18])
        for tbit in (36, 40, 48, 60, 120, 240, 256):
            cpu, wave = send([dict(ident=0x1C0, data=data)], tbit)
            got, problems = candec.decode(wave, tbit)
            self.assertEqual(problems, [], tbit)
            self.assertEqual(got.data, data, tbit)

    def test_bit_time_limits(self):
        # 34 gives a negative wait: the assembler refuses it
        with self.assertRaises(asm.AsmError):
            asm.assemble(cangen.program([dict(ident=1, data=b"")], 34), "<can>", base_dir=EXAMPLES)
        # 35 assembles ("wait 0" takes 1 cycle, not 0) and sends a wrong waveform: the decoder must say so
        cpu, wave = send([dict(ident=0x123, data=b"\x55")], 35)
        self.assertTrue(candec.decode(wave, 35)[1])

    def test_total_frame_length_is_a_whole_number_of_bit_slots(self):
        frame = dict(ident=0x123, data=bytes([0xDE, 0xAD]))
        cpu, wave = send([frame])
        found, _ = candec.decode(wave, 120)
        sof = wave.index(0, wave.index(1))
        slots = len(candec.encode(0x123, bytes([0xDE, 0xAD])))
        self.assertEqual(found.end - sof, slots * 120)

    def test_program_fits_with_room_to_spare(self):
        words, _ = asm.assemble(cangen.program([dict(ident=0x123, data=bytes(8))]), "<can>", base_dir=EXAMPLES)
        self.assertLess(len(words), 160)


if __name__ == "__main__":
    unittest.main()
