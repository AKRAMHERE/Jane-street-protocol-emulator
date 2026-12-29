"""WS2812 receiver model for checking waveforms. It knows nothing about the CPU: it looks at a
stream of line levels, one per clock cycle (60 MHz), measures every pulse and checks it
against a datasheet limit set.

    wave = uartdec.waveform(cpu.pin_log, "POUT", bit=0, length=cpu.cycle + 1)
    data, problems = decode(wave)                 # classic WS2812B limits
    data, problems = decode(wave, spec=NEWER)     # the newer, tighter high-time limits

Limits are in clock cycles at 60 MHz (1 cycle = 16.67 ns). The datasheets of different WS2812
versions disagree, so there are two sets:
  CLASSIC: 0.4 us +-150 ns high for a 0, 0.8 us +-150 ns high for a 1, 0.85 us +-150 ns low
           after a 0, 0.45 us +-150 ns low after a 1, reset above 50 us.
  NEWER:   high 220 to 380 ns for a 0, 580 ns to 1 us for a 1, low 580 ns to 1 us after a 0,
           reset above 280 us. No limit is checked for the low time after a 1 because the
           datasheets that list this version disagree about it.
"""

CLASSIC = {"t0h": (15, 33), "t1h": (39, 57), "t0l": (42, 60), "t1l": (18, 36), "reset": 3000}
NEWER = {"t0h": (14, 22), "t1h": (35, 60), "t0l": (35, 60), "t1l": None, "reset": 16800}


def edges(wave):
    """[(cycle, new_level)] for every change of level."""
    return [(i, wave[i]) for i in range(1, len(wave)) if wave[i] != wave[i - 1]]


def pulses(wave):
    """[(rise_cycle, high_cycles, low_cycles_after_or_None)] for every pulse."""
    found = edges(wave)
    out = []
    for k in range(0, len(found) - 1, 2):
        rise, fall = found[k][0], found[k + 1][0]
        nxt = found[k + 2][0] if k + 2 < len(found) else None
        out.append((rise, fall - rise, None if nxt is None else nxt - fall))
    return out


def decode(wave, spec=CLASSIC):
    """Returns (bytes, problems). Bits are grouped into bytes, most significant bit first. The
    line must be low for the spec's reset time after the last pulse, or that is a problem."""
    problems = []
    bits = []
    found = pulses(wave)
    midpoint = (24 + 48) / 2                     # between the nominal 0 and 1 high times
    for rise, high, low in found:
        bit = 1 if high > midpoint else 0
        bits.append(bit)
        high_range = spec["t1h" if bit else "t0h"]
        if not high_range[0] <= high <= high_range[1]:
            problems.append(f"pulse at cycle {rise}: high for {high} cycles is outside {high_range} for a {bit}")
        low_range = spec["t1l" if bit else "t0l"]
        if low is not None and low < spec["reset"] and low_range and not low_range[0] <= low <= low_range[1]:
            problems.append(f"pulse at cycle {rise}: low for {low} cycles is outside {low_range} after a {bit}")
    if found:
        end_low = len(wave) - 1 - (found[-1][0] + found[-1][1])
        if end_low < spec["reset"]:
            problems.append(f"line is low for only {end_low} cycles after the last pulse, reset needs {spec['reset']}")
    if len(bits) % 8:
        problems.append(f"{len(bits)} bits is not a whole number of bytes")
    out = bytearray()
    for i in range(0, len(bits) - len(bits) % 8, 8):
        value = 0
        for b in bits[i:i + 8]:
            value = (value << 1) | b
        out.append(value)
    return bytes(out), problems


def ideal_wave(data, tbit=75, t0h=20, t1h=48, latch=18000, idle=10):
    """A perfect waveform for the bytes (to test the decoder itself)."""
    levels = [0] * idle
    for byte in data:
        for k in range(7, -1, -1):
            high = t1h if (byte >> k) & 1 else t0h
            levels += [1] * high + [0] * (tbit - high)
    return levels + [0] * latch
