"""Manchester receiver model for checking waveforms (IEEE 802.3 convention: a 1 is low then
high, a 0 is high then low, most significant bit first). It knows nothing about the CPU: it
looks at a stream of line levels, one per clock cycle.

    wave = uartdec.waveform(cpu.pin_log, "POUT", bit=0, length=cpu.cycle + 1)
    data, problems = decode(wave, half=30)

The first edge of the waveform must be the start of a 0 bit (low to high), as for a 0x55 sync
byte. Every later edge must lie a whole number of half bits after it. That check is exact, with
no tolerance, because the firmware's edges are cycle-exact.
"""


def edges(wave):
    """[(cycle, new_level)] for every change of level."""
    return [(i, wave[i]) for i in range(1, len(wave)) if wave[i] != wave[i - 1]]


def decode(wave, half):
    """Returns (bytes, problems). Decoding stops when the line goes idle (low)."""
    problems = []
    found = edges(wave)
    if not found:
        return b"", []
    t0, level = found[0]
    if level != 1:
        return b"", [f"first edge at cycle {t0} is falling: a message must start with a 0 bit"]

    for cycle, _ in found:
        if (cycle - t0) % half != 0:
            problems.append(f"edge at cycle {cycle} is {(cycle - t0) % half} cycles off the {half}-cycle half-bit grid")

    bits, k = [], 0
    while t0 + (k + 1) * 2 * half <= len(wave):
        start = t0 + k * 2 * half
        first = wave[start + half // 2]
        second = wave[start + half + half // 2]
        if first == 0 and second == 1:
            bits.append(1)
        elif first == 1 and second == 0:
            bits.append(0)
        else:
            if any(wave[start:]):
                problems.append(f"no middle edge in the bit at cycle {start}")
            break
        k += 1

    if len(bits) % 8:
        problems.append(f"{len(bits)} bits is not a whole number of bytes")
    out = bytearray()
    for i in range(0, len(bits) - len(bits) % 8, 8):
        value = 0
        for b in bits[i:i + 8]:
            value = (value << 1) | b
        out.append(value)
    return bytes(out), problems


def ideal_wave(data, half, idle=20, tail=40):
    """A perfect waveform for the bytes (to test the decoder itself)."""
    levels = [0] * idle
    for byte in data:
        for k in range(7, -1, -1):
            b = (byte >> k) & 1
            levels += ([0] * half + [1] * half) if b else ([1] * half + [0] * half)
    return levels + [0] * tail
