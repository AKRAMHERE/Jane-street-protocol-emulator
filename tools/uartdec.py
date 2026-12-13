"""UART receiver model for checking waveforms. It knows nothing about the CPU:
it looks at a stream of line levels, one per clock cycle, and decodes it the
way a real receiver would. It finds the start edge, then samples in the middle
of each bit at the nominal baud rate.

    wave = waveform(cpu.pin_log, "POUT", bit=0, length=cpu.cycle + 1)
    data, problems = decode(wave)

Default timing is 115200 baud on a 60 MHz clock (520.83 cycles per bit).
"""

CLOCK_HZ = 60_000_000
BAUD = 115200
CYCLES_PER_BIT = CLOCK_HZ / BAUD


def waveform(pin_log, port_name, bit, length):
    """Per-cycle value of one output bit, from a simulator pin_log. The pin is 0 until written."""
    level = [0] * length
    changes = [(c, v >> bit & 1) for c, name, v in pin_log if name == port_name]
    current, i = 0, 0
    for cycle in range(length):
        while i < len(changes) and changes[i][0] <= cycle:
            current = changes[i][1]
            i += 1
        level[cycle] = current
    return level


def edges(wave):
    """[(cycle, new_level)] for every change of level."""
    return [(i, wave[i]) for i in range(1, len(wave)) if wave[i] != wave[i - 1]]


def decode(wave, cycles_per_bit=CYCLES_PER_BIT, data_bits=8):
    """Decode 8N1 frames. Returns (bytes, problems). The line must be seen high before a
    start edge counts, so the low level at reset is not mistaken for a start bit."""
    out, problems = bytearray(), []
    t = cycles_per_bit
    armed, i = False, 0
    while i < len(wave):
        if wave[i] == 1:
            armed = True
            i += 1
            continue
        if not armed:
            i += 1
            continue
        start = i                                        # falling edge: line was high, now low
        last = start + int((data_bits + 1.5) * t)
        if last >= len(wave):
            problems.append(f"frame at cycle {start} is cut off by the end of the waveform")
            break
        if wave[start + int(0.5 * t)] != 0:
            problems.append(f"glitch at cycle {start}: start bit not low at its midpoint")
            i = start + 1
            armed = False
            continue
        value = 0
        for k in range(data_bits):
            value |= wave[start + int((k + 1.5) * t)] << k
        if wave[last] != 1:
            problems.append(f"framing error at cycle {start}: stop bit is low")
        out.append(value)
        i = last
        armed = False                                    # wait for the line to be high again
    return bytes(out), problems


def frame_edges(wave, start, cycles_per_bit, data_bits=8):
    """Cycles of every edge from the start edge up to the end of the stop bit."""
    end = start + round((data_bits + 1) * cycles_per_bit)
    return [c for c, _ in edges(wave) if start <= c <= end]


def line(frames, length, t=CYCLES_PER_BIT, low=(), data_bits=8):
    """What a host sends on the RX line: one level per clock cycle, high when idle.

    frames: [(start_cycle, byte)] or [(start_cycle, byte, stop_level)]. A stop_level of 0
            makes a framing error. Bit k of a frame starts round(k * t) cycles after
            the start edge, so t can be fractional or differ from the receiver's
            521 (to test baud-rate tolerance).
    low:    [(first_cycle, last_cycle)] extra stretches held low (glitches, a break).
    """
    levels = [1] * length
    for frame in frames:
        start, byte = frame[0], frame[1]
        stop = frame[2] if len(frame) > 2 else 1
        bits = [0] + [(byte >> k) & 1 for k in range(data_bits)] + [stop]
        for k, b in enumerate(bits):
            first = start + round(k * t)
            last = start + round((k + 1) * t)
            for c in range(first, min(last, length)):
                levels[c] = b
    for first, last in low:
        for c in range(first, min(last + 1, length)):
            levels[c] = 0
    return levels
