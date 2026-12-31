"""CAN 2.0 reference encoder and receiver model, written from the frame format and knowing
nothing about the CPU. It looks at a stream of line levels, one per clock cycle (1 = recessive).

    wave = uartdec.waveform(cpu.pin_log, "POUT", bit=0, length=cpu.cycle + 1)
    frame, problems = decode(wave, tbit=120)

What it checks: every edge after SOF lies exactly on the bit grid (no tolerance, because the
firmware is cycle-exact), bit stuffing, the CRC, and that the CRC delimiter, ACK delimiter, EOF
and intermission are recessive. The ACK slot is reported, not required (a lone transmitter gets
no ACK, so it stays recessive).

Stuffing: after five equal bits a complement bit follows, from SOF to the end of the CRC
sequence. The stuff bit counts as the first bit of the next run, and a stuff bit is also sent
after the last CRC bit if the last five bits of the CRC were equal.
"""

from collections import namedtuple

POLY = 0x4599

Frame = namedtuple("Frame", "ident extended rtr dlc data crc ack stuff_bits end")


def crc15(bits):
    """CRC-15/CAN over a list of bits (MSB first). poly 0x4599, init 0, no final xor."""
    crc = 0
    for b in bits:
        feedback = b ^ ((crc >> 14) & 1)
        crc = (crc << 1) & 0x7FFF
        if feedback:
            crc ^= POLY
    return crc


def int_bits(value, width):
    return [(value >> k) & 1 for k in range(width - 1, -1, -1)]


def bits_int(bits):
    value = 0
    for b in bits:
        value = (value << 1) | b
    return value


def stuff(bits):
    """Insert a complement bit after every five equal bits (the stuff bit starts the next run)."""
    out, run, last = [], 0, None
    for b in bits:
        out.append(b)
        run = run + 1 if b == last else 1
        last = b
        if run == 5:
            out.append(1 - b)
            last, run = 1 - b, 1
    return out


def header_and_data(ident, data, extended=False, rtr=False, dlc=None):
    """Unstuffed bits from SOF to the end of the data field."""
    n = len(data)
    if dlc is None:
        dlc = n
    bits = [0]                                              # SOF
    if extended:
        bits += int_bits(ident >> 18, 11) + [1, 1]          # ID-A, SRR (recessive), IDE
        bits += int_bits(ident & 0x3FFFF, 18)               # ID-B
        bits += [1 if rtr else 0, 0, 0]                     # RTR, r1, r0
    else:
        bits += int_bits(ident, 11) + [1 if rtr else 0, 0, 0]   # ID, RTR, IDE, r0
    bits += int_bits(dlc, 4)
    if not rtr:
        for byte in data:
            bits += int_bits(byte, 8)
    return bits


def encode(ident, data, extended=False, rtr=False, dlc=None, ack=1):
    """The whole frame as raw bus bits, SOF to the end of intermission (13 recessive bits at the end)."""
    body = header_and_data(ident, data, extended, rtr, dlc)
    body = body + int_bits(crc15(body), 15)
    return stuff(body) + [1, ack, 1] + [1] * 7 + [1] * 3


def edges(wave):
    return [(i, wave[i]) for i in range(1, len(wave)) if wave[i] != wave[i - 1]]


def decode(wave, tbit, start=0, single=True):
    """Returns (Frame or None, problems) for the first frame at or after cycle `start`. The line
    must be recessive before SOF; whatever came before the first recessive level (the reset state
    of the pins) is ignored. With single=True nothing may follow the frame but a recessive line.
    Frame.end is the cycle at which the frame, intermission included, is over."""
    problems = []
    if 1 not in wave[start:]:
        return None, ["the line never went recessive"]
    idle = wave.index(1, start)
    sof = next((i for i in range(idle, len(wave)) if wave[i] == 0), None)
    if sof is None:
        return None, ["no start of frame"]

    raw = []
    k = 0
    while sof + (k + 1) * tbit <= len(wave):
        raw.append(wave[sof + k * tbit + tbit // 2])
        k += 1

    bits, stuffs, run, last, i = [], 0, 0, None, 0
    need = 19                                               # until IDE is known
    def pull():
        nonlocal i
        if i >= len(raw):
            return None
        i += 1
        return raw[i - 1]

    extended = None
    header_done = False
    while len(bits) < need:
        b = pull()
        if b is None:
            return None, problems + ["the waveform ends inside the frame"]
        if run == 5:                                        # this has to be a stuff bit
            if b == last:
                problems.append(f"stuff error at bit {i - 1}: six equal bits in a row")
                return None, problems
            stuffs += 1
            last, run = b, 1
            continue
        bits.append(b)
        run = run + 1 if b == last else 1
        last = b
        if len(bits) == 14:                                 # SOF + 11 + RTR/SRR + IDE
            extended = bool(bits[13])
            need = 39 if extended else 19
        if not header_done and len(bits) == need:
            header_done = True
            dlc = bits_int(bits[need - 4:need])
            rtr = bool(bits[32] if extended else bits[12])
            need += 0 if rtr else 8 * min(dlc, 8)
            need += 15
    if run == 5:                                            # a stuff bit can follow the last CRC bit
        b = pull()
        if b is None or b == last:
            problems.append("missing stuff bit after the CRC")
        else:
            stuffs += 1

    head = 39 if extended else 19
    rtr = bool(bits[32] if extended else bits[12])
    dlc = bits_int(bits[head - 4:head])
    n = 0 if rtr else min(dlc, 8)
    data = bytes(bits_int(bits[head + 8 * j:head + 8 * j + 8]) for j in range(n))
    sent_crc = bits_int(bits[-15:])
    if crc15(bits[:-15]) != sent_crc:
        problems.append(f"CRC mismatch: sent {sent_crc:#06x}, computed {crc15(bits[:-15]):#06x}")
    if extended:
        ident = (bits_int(bits[1:12]) << 18) | bits_int(bits[14:32])
    else:
        ident = bits_int(bits[1:12])

    tail = raw[i:i + 13]
    if len(tail) < 13:
        problems.append("the waveform ends before the end of the frame")
    else:
        if tail[0] != 1:
            problems.append("CRC delimiter is not recessive")
        if tail[2] != 1:
            problems.append("ACK delimiter is not recessive")
        if any(b != 1 for b in tail[3:]):
            problems.append("EOF or intermission is not recessive")
    ack = tail[1] if len(tail) > 1 else None
    end = sof + (i + 13) * tbit
    for cycle, _ in edges(wave):
        if sof < cycle < end and (cycle - sof) % tbit != 0:
            problems.append(f"edge at cycle {cycle} is {(cycle - sof) % tbit} cycles off the {tbit}-cycle bit grid")
    if single and 0 in wave[end:]:
        problems.append("the line goes dominant again after the frame")
    return Frame(ident, extended, rtr, dlc, data, sent_crc, ack, stuffs, end), problems


def decode_all(wave, tbit):
    """Every frame in the waveform, one after the other. Returns (frames, problems)."""
    frames, problems, pos = [], [], 0
    while 1 in wave[pos:] and 0 in wave[wave.index(1, pos):]:
        frame, found = decode(wave, tbit, start=pos, single=False)
        problems += [f"frame {len(frames) + 1}: {p}" for p in found]
        if frame is None:
            break
        frames.append(frame)
        pos = frame.end
    return frames, problems


def ideal_wave(ident, data, tbit, extended=False, rtr=False, idle=40, tail=60, dlc=None):
    """A perfect waveform for a frame (to test the decoder itself)."""
    levels = [0] * 10 + [1] * idle
    for b in encode(ident, data, extended, rtr, dlc):
        levels += [b] * tbit
    return levels + [1] * tail
