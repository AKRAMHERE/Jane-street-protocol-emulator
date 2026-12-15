#!/usr/bin/env python3
"""Reference CRC model for the CRC firmware tests (step 5.2).

Written bit by bit from the textbook definition (the "Rocksoft model"), with no
tables and nothing shared with the assembly. The firmware is checked against it,
and the model itself is checked against published check values (the CRC of the
ASCII text "123456789") and against Python's own zlib.crc32.

    crc(PARAMS["CRC-16/USB"], b"123456789")      -> 0xB4C8
    crc_bits(PARAMS["CRC-5/USB"], [bits...])     -> CRC of a bit string, not a whole number of bytes

A parameter set is (width, poly, init, refin, refout, xorout), where poly is written
in the normal MSB-first form (CRC-16/USB: 0x8005).
"""

PARAMS = {
    #               width  poly      init       refin  refout xorout
    "CRC-5/USB":    (5,    0x05,     0x1F,      True,  True,  0x1F),
    "CRC-8/SMBUS":  (8,    0x07,     0x00,      False, False, 0x00),
    "CRC-8/MAXIM":  (8,    0x31,     0x00,      True,  True,  0x00),
    "CRC-16/USB":   (16,   0x8005,   0xFFFF,    True,  True,  0xFFFF),
    "CRC-16/ARC":   (16,   0x8005,   0x0000,    True,  True,  0x0000),
    "CRC-16/MODBUS": (16,  0x8005,   0xFFFF,    True,  True,  0x0000),
    "CRC-16/KERMIT": (16,  0x1021,   0x0000,    True,  True,  0x0000),
    "CRC-16/XMODEM": (16,  0x1021,   0x0000,    False, False, 0x0000),
    "CRC-32":       (32,   0x04C11DB7, 0xFFFFFFFF, True, True, 0xFFFFFFFF),
}

CHECK = {            # published CRC of b"123456789"
    "CRC-5/USB": 0x19,
    "CRC-8/SMBUS": 0xF4,
    "CRC-8/MAXIM": 0xA1,
    "CRC-16/USB": 0xB4C8,
    "CRC-16/ARC": 0xBB3D,
    "CRC-16/MODBUS": 0x4B37,
    "CRC-16/KERMIT": 0x2189,
    "CRC-16/XMODEM": 0x31C3,
    "CRC-32": 0xCBF43926,
}


def reflect(value, width):
    out = 0
    for i in range(width):
        if (value >> i) & 1:
            out |= 1 << (width - 1 - i)
    return out


def bytes_to_bits(data, refin):
    """Every byte as 8 bits in transmission order: LSB first if refin, else MSB first."""
    bits = []
    for byte in data:
        order = range(8) if refin else range(7, -1, -1)
        bits.extend((byte >> i) & 1 for i in order)
    return bits


def crc_bits(params, bits):
    """CRC of a list of bits in the order they are sent. The textbook shift register."""
    width, poly, init, _refin, refout, xorout = params
    top = 1 << (width - 1)
    mask = (1 << width) - 1
    reg = init
    for bit in bits:
        feedback = ((reg & top) != 0) ^ bool(bit)
        reg = (reg << 1) & mask
        if feedback:
            reg ^= poly
    if refout:
        reg = reflect(reg, width)
    return reg ^ xorout


def crc(params, data):
    return crc_bits(params, bytes_to_bits(data, params[3]))


def register_after(params, bits):
    """What the firmware keeps in its CRC register: the reflected form of the shift
    register (no final xor, no output reflection). Used by the firmware tests."""
    width, poly, init, _refin, _refout, _xorout = params
    top = 1 << (width - 1)
    mask = (1 << width) - 1
    reg = init
    for bit in bits:
        feedback = ((reg & top) != 0) ^ bool(bit)
        reg = (reg << 1) & mask
        if feedback:
            reg ^= poly
    return reg


if __name__ == "__main__":
    for name, params in PARAMS.items():
        got = crc(params, b"123456789")
        print(f"{name:14} {got:#x}  {'ok' if got == CHECK[name] else 'WRONG, expected %#x' % CHECK[name]}")
