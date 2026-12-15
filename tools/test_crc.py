"""CRC firmware tests on the simulator (step 5.2). Run from the repo root:
    python3 -B -m unittest discover -s tools -p "test_crc.py" -v

The expected values come from crcref.py, a bit-by-bit model that shares nothing with the
assembly and is itself checked here against published values and zlib.
"""

import os
import random
import sys
import unittest
import zlib

sys.path.insert(0, os.path.dirname(__file__))
import asm
import crcref
import sim

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")
P = crcref.PARAMS
USB_TOKEN = ".equ CRC8R_POLY, 0x14\n"


def assemble_text(source):
    return asm.assemble(source, "<crc>", base_dir=EXAMPLES)[0]


def run(source, inputs=(0, 0), strict=True):
    cpu = sim.CPU(assemble_text(source), inputs=inputs, strict=strict)
    result = cpu.run(2_000_000)
    assert result == "halted", result
    return cpu


def reflected_poly(poly, width):
    return crcref.reflect(poly, width)


# ---- programs ----------------------------------------------------------------------------

def crc16_program(poly_reflected, init_reflected, data, sentinels=True):
    """Feed the bytes of data (unrolled) through crc16r_byte. Returns assembly text."""
    lines = [
        f".equ CRC16R_POLY_HI, {poly_reflected >> 8}",
        f".equ CRC16R_POLY_LO, {poly_reflected & 0xFF}",
        f"ldi r1, {init_reflected & 0xFF}",
        f"ldi r2, {init_reflected >> 8}",
    ]
    if sentinels:
        lines += ["ldi r6, 0x6C", "ldi r7, 0x37"]
    for byte in data:
        lines += [f"ldi r0, {byte}", "call crc16r_byte"]
    lines += ["halt", '.include "../firmware/crc16r.asm"']
    return "\n".join(lines)


def crc16_streaming(poly_reflected, init_reflected, data, max_cycles=3_000_000):
    """Same, but the bytes arrive on PIN_IN one per read, so the message can be long."""
    source = f"""
        .equ CRC16R_POLY_HI, {poly_reflected >> 8}
        .equ CRC16R_POLY_LO, {poly_reflected & 0xFF}
        ldi  r1, {init_reflected & 0xFF}
        ldi  r2, {init_reflected >> 8}
        ldi  r6, {len(data) & 0xFF}
        ldi  r7, 0x37
next:   in   r0, PIN_IN
        call crc16r_byte
        djnz r6, next
        halt
        .include "../firmware/crc16r.asm"
    """
    feed = list(data)
    reads = []

    def inputs(cycle):
        reads.append(cycle)
        return (feed.pop(0) if feed else 0, 0)

    cpu = sim.CPU(assemble_text(source), inputs=inputs, strict=True)
    assert cpu.run(max_cycles) == "halted"
    assert len(reads) == len(data), "the program must read exactly one input per byte"
    return cpu


def token_crc5(field):
    """CRC-5 of an 11-bit USB token field, LSB first, through the firmware. Returns (r1, cpu)."""
    source = USB_TOKEN + f"""
        ldi r1, 0x1F
        ldi r0, {field & 0xFF}
        ldi r2, 8
        call crc8r_bits
        ldi r0, {field >> 8}
        ldi r2, 3
        call crc8r_bits
        halt
        .include "../firmware/crc8r.asm"
    """
    cpu = run(source)
    return cpu.regs[1], cpu


def bits_of(value, count):
    return [(value >> i) & 1 for i in range(count)]


# ---- the reference model itself ------------------------------------------------------------

class TestReferenceModel(unittest.TestCase):
    def test_published_check_values(self):
        for name, params in P.items():
            with self.subTest(name):
                self.assertEqual(crcref.crc(params, b"123456789"), crcref.CHECK[name])

    def test_crc32_matches_zlib(self):
        rng = random.Random(1)
        for n in (0, 1, 2, 5, 64, 300):
            data = bytes(rng.randrange(256) for _ in range(n))
            self.assertEqual(crcref.crc(P["CRC-32"], data), zlib.crc32(data))

    def test_real_usb_packets(self):
        # first data bytes of GET_DESCRIPTOR(device), seen in USB captures: 80 06 00 01 00 00 40 00 DD 94
        data = bytes([0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 0x00])
        self.assertEqual(crcref.crc(P["CRC-16/USB"], data), 0x94DD)      # sent low byte first: DD 94
        self.assertEqual(crcref.crc(P["CRC-16/USB"], b""), 0x0000)       # empty DATA0 packet: 00 00
        # SETUP token to address 0, endpoint 0 is the bytes 2D 00 10: CRC-5 = 0b00010
        self.assertEqual(crcref.crc_bits(P["CRC-5/USB"], [0] * 11), 0x02)

    def test_reflection_helper(self):
        self.assertEqual(crcref.reflect(0x8005, 16), 0xA001)
        self.assertEqual(crcref.reflect(0x05, 5), 0x14)
        self.assertEqual(crcref.reflect(0x31, 8), 0x8C)
        self.assertEqual(crcref.reflect(0x1021, 16), 0x8408)


# ---- crc16r_byte ---------------------------------------------------------------------------

class TestCrc16(unittest.TestCase):
    CASES = ("CRC-16/USB", "CRC-16/ARC", "CRC-16/MODBUS", "CRC-16/KERMIT")

    def final(self, name, cpu):
        params = P[name]
        register = cpu.regs[1] | (cpu.regs[2] << 8)
        return register ^ params[5]

    def test_published_check_value_for_every_variant(self):
        for name in self.CASES:
            with self.subTest(name):
                width, poly, init, _, _, _ = P[name]
                cpu = run(crc16_program(reflected_poly(poly, 16), reflected_poly(init, 16), b"123456789"))
                self.assertEqual(self.final(name, cpu), crcref.CHECK[name])

    def test_usb_data_packets(self):
        usb = P["CRC-16/USB"]
        for data, expected_wire in ((bytes([0x80, 6, 0, 1, 0, 0, 0x40, 0]), [0xDD, 0x94]), (b"", [0x00, 0x00])):
            cpu = run(crc16_program(0xA001, 0xFFFF, data))
            crc = self.final("CRC-16/USB", cpu)
            self.assertEqual([crc & 0xFF, crc >> 8], expected_wire)
            self.assertEqual(crc, crcref.crc(usb, data))

    def test_random_polynomials_start_values_and_messages(self):
        """Not only the standard CRCs: random reflected polynomials and start values."""
        rng = random.Random(2)
        for _ in range(60):
            poly = rng.randrange(1, 0x10000) | 1                 # normal-form poly, any 16-bit value
            init = rng.randrange(0x10000)
            data = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 12)))
            params = (16, poly, init, True, True, 0)
            cpu = run(crc16_program(reflected_poly(poly, 16), reflected_poly(init, 16), data))
            self.assertEqual(cpu.regs[1] | (cpu.regs[2] << 8), crcref.crc(params, data),
                             f"poly={poly:#06x} init={init:#06x} data={data.hex()}")

    def test_long_messages(self):
        rng = random.Random(3)
        for n in (1, 64, 200, 255):
            data = bytes(rng.randrange(256) for _ in range(n))
            cpu = crc16_streaming(0xA001, 0xFFFF, data)
            self.assertEqual(self.final("CRC-16/USB", cpu), crcref.crc(P["CRC-16/USB"], data))

    def test_every_data_byte(self):
        """All 256 byte values, one byte each, so every bit position is exercised on both paths."""
        for byte in range(256):
            cpu = crc16_streaming(0xA001, 0xFFFF, bytes([byte]))
            self.assertEqual(self.final("CRC-16/USB", cpu), crcref.crc(P["CRC-16/USB"], bytes([byte])), byte)

    def test_every_start_value_byte_pair(self):
        """Low and high register bytes taken separately, to catch a swapped or dropped half."""
        for init in [0x0000, 0x0001, 0x0100, 0x8000, 0x0080, 0xFF00, 0x00FF, 0xA5C3, 0x1234]:
            data = bytes([0x00])
            params = (16, 0x8005, init, True, True, 0)
            cpu = run(crc16_program(0xA001, reflected_poly(init, 16), data))
            self.assertEqual(cpu.regs[1] | (cpu.regs[2] << 8), crcref.crc(params, data), hex(init))

    def test_registers_r0_r6_r7_are_left_alone(self):
        cpu = run(crc16_program(0xA001, 0xFFFF, b"abc"))
        self.assertEqual(cpu.regs[0], ord("c"), "r0 must keep the last data byte")
        self.assertEqual((cpu.regs[6], cpu.regs[7]), (0x6C, 0x37), "r6 and r7 belong to the caller")

    def test_time_does_not_depend_on_the_data(self):
        """85 cycles per byte (CALL and RET included) for every byte value and every start value."""
        rng = random.Random(4)
        times = set()
        for _ in range(40):
            byte, init = rng.randrange(256), rng.randrange(0x10000)
            source = f"""
                .equ CRC16R_POLY_HI, 0xA0
                .equ CRC16R_POLY_LO, 0x01
                ldi r1, {init & 0xFF}
                ldi r2, {init >> 8}
                ldi r0, {byte}
                call crc16r_byte
                halt
                .include "../firmware/crc16r.asm"
            """
            times.add(run(source).cycle)
        self.assertEqual(times, {3 + 85 + 1}, "3 LDI + 85 for the call + HALT")

    def test_stack_is_balanced(self):
        cpu = run(crc16_program(0xA001, 0xFFFF, b"xyz"), strict=True)
        self.assertEqual(cpu.depth, 0)


# ---- crc8r_bits ----------------------------------------------------------------------------

class TestCrc5AndReflected8(unittest.TestCase):
    def test_every_usb_token_field(self):
        """All 2048 combinations of 7 address bits and 4 endpoint bits."""
        usb = P["CRC-5/USB"]
        for field in range(2048):
            r1, _ = token_crc5(field)
            self.assertEqual(r1 ^ 0x1F, crcref.crc_bits(usb, bits_of(field, 11)), f"field {field:#05x}")

    def test_known_tokens(self):
        r1, _ = token_crc5(0)
        self.assertEqual(r1 ^ 0x1F, 0x02, "SETUP, address 0, endpoint 0: 2D 00 10")
        for address, endpoint in ((5, 3), (127, 15), (1, 0), (0, 15)):
            field = address | (endpoint << 7)
            r1, _ = token_crc5(field)
            self.assertEqual(r1 ^ 0x1F, crcref.crc_bits(P["CRC-5/USB"], bits_of(field, 11)))

    def test_maxim_crc8_check_value(self):
        data = b"123456789"
        lines = [".equ CRC8R_POLY, 0x8C", "ldi r1, 0"]
        for byte in data:
            lines += [f"ldi r0, {byte}", "ldi r2, 8", "call crc8r_bits"]
        lines += ["halt", '.include "../firmware/crc8r.asm"']
        self.assertEqual(run("\n".join(lines)).regs[1], 0xA1)

    def test_every_bit_count_data_value_and_start_value(self):
        """n = 1..8 bits, all data values that fit, random start values, random polynomials."""
        rng = random.Random(5)
        for n in range(1, 9):
            for data in range(1 << n):
                poly = rng.randrange(1, 256) | 0x80 if n else 1
                init = rng.randrange(256)
                width = 8
                source = f".equ CRC8R_POLY, {reflected_poly(poly, width)}\nldi r1, {reflected_poly(init, width)}\n" \
                         f"ldi r0, {data}\nldi r2, {n}\ncall crc8r_bits\nhalt\n.include \"../firmware/crc8r.asm\""
                cpu = run(source)
                params = (width, poly, init, True, True, 0)
                self.assertEqual(cpu.regs[1], crcref.crc_bits(params, bits_of(data, n)),
                                 f"n={n} data={data:#x} poly={poly:#x} init={init:#x}")

    def test_registers_and_time(self):
        for n in range(1, 9):
            source = USB_TOKEN + f"ldi r0, 3\nldi r1, 0x1F\nldi r2, {n}\nldi r4, 0x44\nldi r5, 0x55\nldi r6, 0x66\n" \
                                 f"ldi r7, 0x77\ncall crc8r_bits\nhalt\n.include \"../firmware/crc8r.asm\""
            cpu = run(source)
            self.assertEqual(cpu.regs[0], 3, "r0 unchanged")
            self.assertEqual(cpu.regs[2], 0, "r2 counts down to 0")
            self.assertEqual(cpu.regs[4:], [0x44, 0x55, 0x66, 0x77], "r4 to r7 untouched")
            self.assertEqual(cpu.cycle, 7 + 4 + 4 * n + 1, f"n={n}: 7 setup, {4 + 4 * n} for the call, HALT")

    def test_time_does_not_depend_on_the_data(self):
        times = set()
        for data in range(256):
            source = USB_TOKEN + f"ldi r0, {data}\nldi r1, {data ^ 0x5A}\nldi r2, 8\ncall crc8r_bits\nhalt\n" \
                                 f".include \"../firmware/crc8r.asm\""
            times.add(run(source).cycle)
        self.assertEqual(len(times), 1)


# ---- crc8m_byte ----------------------------------------------------------------------------

class TestCrc8Msb(unittest.TestCase):
    def program(self, poly, init, data):
        lines = [f".equ CRC8M_POLY, {poly}", f"ldi r1, {init}", "ldi r6, 0x66", "ldi r7, 0x77"]
        for byte in data:
            lines += [f"ldi r0, {byte}", "call crc8m_byte"]
        lines += ["halt", '.include "../firmware/crc8m.asm"']
        return "\n".join(lines)

    def test_smbus_pec_check_value(self):
        self.assertEqual(run(self.program(0x07, 0, b"123456789")).regs[1], 0xF4)

    def test_known_smbus_pec_example(self):
        # SMBus read word: address+W 0x5A... the PEC of the bytes sent, from the model
        data = bytes([0xB4, 0x05, 0xB5, 0x12, 0x34])
        self.assertEqual(run(self.program(0x07, 0, data)).regs[1], crcref.crc(P["CRC-8/SMBUS"], data))

    def test_receiving_the_pec_gives_zero(self):
        """CRC over a message followed by its own CRC is 0: how a receiver checks a PEC."""
        data = bytes([0x68, 0x02, 0xA1, 0x3C])
        pec = crcref.crc(P["CRC-8/SMBUS"], data)
        self.assertEqual(run(self.program(0x07, 0, data + bytes([pec]))).regs[1], 0)

    def test_random_polynomials(self):
        rng = random.Random(6)
        for _ in range(80):
            poly = rng.randrange(1, 256)
            init = rng.randrange(256)
            data = bytes(rng.randrange(256) for _ in range(rng.randrange(0, 10)))
            cpu = run(self.program(poly, init, data))
            self.assertEqual(cpu.regs[1], crcref.crc((8, poly, init, False, False, 0), data),
                             f"poly={poly:#x} init={init:#x} data={data.hex()}")
            self.assertEqual((cpu.regs[6], cpu.regs[7]), (0x66, 0x77))

    def test_every_data_byte_and_time(self):
        times = set()
        for byte in range(256):
            cpu = run(self.program(0x07, 0, bytes([byte])))
            self.assertEqual(cpu.regs[1], crcref.crc(P["CRC-8/SMBUS"], bytes([byte])), byte)
            times.add(cpu.cycle)
        self.assertEqual(times, {4 + 37 + 1}, "3 setup + 37 for the call + HALT")


# ---- the example ---------------------------------------------------------------------------

class TestDemo(unittest.TestCase):
    def test_crc_demo_example(self):
        with open(os.path.join(EXAMPLES, "crc_demo.asm")) as f:
            source = f.read()
        words, _ = asm.assemble(source, os.path.join(EXAMPLES, "crc_demo.asm"))
        cpu = sim.CPU(words, strict=True)
        self.assertEqual(cpu.run(100_000), "halted")
        self.assertEqual(cpu.regs[6], crcref.crc_bits(P["CRC-5/USB"], bits_of(5 | (3 << 7), 11)))
        self.assertEqual((cpu.regs[1], cpu.regs[2]), (0xDD, 0x94))
        self.assertEqual((cpu.pout, cpu.uout), (0xDD, 0x94))

    def test_all_three_routines_fit_next_to_a_protocol(self):
        """Code size: the three routines together are small enough to sit beside a USB or I2C program."""
        text = ("\n.equ CRC8R_POLY, 0x14\n.equ CRC8M_POLY, 7\n.equ CRC16R_POLY_HI, 0xA0\n.equ CRC16R_POLY_LO, 1\n"
                "halt\n" + "".join(f'.include "../firmware/{n}.asm"\n' for n in ("crc8r", "crc8m", "crc16r")))
        self.assertEqual(len(assemble_text(text)), 1 + 8 + 9 + 18)


if __name__ == "__main__":
    unittest.main()
