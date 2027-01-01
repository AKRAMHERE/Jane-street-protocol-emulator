"""USB low-speed bus, packet encoder/decoder and device model for testing the USB firmware.
They know nothing about the CPU. Everything is counted in CPU cycles at 60 MHz, where one
low-speed bit (1.5 Mbit/s) is 40 cycles.

    bus = UsbBus(UsbDevice())
    for oe, out in per_cycle_values_of_UIO_DIR_and_UIO_OUT:
        bus.step(oe, out)
        uio_in = bus.uio_in          # what the CPU reads in that cycle

Signalling (USB 2.0, chapter 7): idle is J (D+ low, D- high, held by the 1.5 kohm pull-up the
device puts on D-). K is the opposite. SE0 is both lines low. Bits are sent least significant
bit first, NRZI coded (a 0 is a change of level, a 1 is no change), with a 0 stuffed after
six 1s. A packet is SYNC (KJKJKJKK), the bytes, then EOP (SE0 for about 2 bit times, then J).

The bus watches everything the CPU sends against the specification and writes any
violation to bus.violations. The device model has its own clock, so it can be slightly
fast or slow (the low-speed limit is 1.5 %), to test that the firmware's receiver keeps in step.
"""

import crcref

BIT = 40                                    # cycles per low-speed bit
J, K, SE0, SE1 = "J", "K", "0", "1"         # line symbols
EOP_MIN, EOP_MAX = 75, 90                   # SE0 width a source may send: 1.25 to 1.5 us (USB 2.0 table 7-9)
TURNAROUND_MAX = 7.5 * BIT                  # a device must answer within 7.5 bit times (USB 2.0 7.1.19.1)
TURNAROUND_MIN = 1 * BIT

PID = {"OUT": 0x1, "IN": 0x9, "SOF": 0x5, "SETUP": 0xD, "DATA0": 0x3, "DATA1": 0xB,
       "ACK": 0x2, "NAK": 0xA, "STALL": 0xE}
PID_NAME = {v: k for k, v in PID.items()}
TOKENS = ("OUT", "IN", "SOF", "SETUP")
DATAS = ("DATA0", "DATA1")
HANDSHAKES = ("ACK", "NAK", "STALL")


def pid_byte(name):
    n = PID[name]
    return n | ((~n & 0xF) << 4)


def symbol(dp, dm):
    return {(0, 1): J, (1, 0): K, (0, 0): SE0, (1, 1): SE1}[(dp, dm)]


LEVELS = {J: (0, 1), K: (1, 0), SE0: (0, 0)}


# ---------------------------------------------------------------------------
# packets as bytes
# ---------------------------------------------------------------------------
def crc5_of(field11):
    return crcref.crc_bits(crcref.PARAMS["CRC-5/USB"], [(field11 >> i) & 1 for i in range(11)])


def crc16_of(data):
    return crcref.crc(crcref.PARAMS["CRC-16/USB"], bytes(data))


def token_bytes(name, address, endpoint):
    field = (address & 0x7F) | ((endpoint & 0xF) << 7)
    value = field | (crc5_of(field) << 11)
    return bytes([pid_byte(name), value & 0xFF, value >> 8])


def data_bytes(name, payload):
    crc = crc16_of(payload)
    return bytes([pid_byte(name)]) + bytes(payload) + bytes([crc & 0xFF, crc >> 8])


def handshake_bytes(name):
    return bytes([pid_byte(name)])


# ---------------------------------------------------------------------------
# bits on the wire
# ---------------------------------------------------------------------------
def bits_lsb_first(data):
    return [(b >> i) & 1 for b in data for i in range(8)]


def stuff(bits):
    """Insert a 0 after every six 1s, including after the last bit of the packet."""
    out, ones = [], 0
    for b in bits:
        out.append(b)
        ones = ones + 1 if b else 0
        if ones == 6:
            out.append(0)
            ones = 0
    return out


def nrzi(bits, level=J):
    """Symbols for the bits: a 0 changes the level, a 1 keeps it."""
    out = []
    for b in bits:
        if not b:
            level = K if level == J else J
        out.append(level)
    return out


def wire_symbols(packet):
    """Symbols of a whole packet from SYNC to the last data bit, one per bit time."""
    return nrzi(stuff(bits_lsb_first(b"\x80" + bytes(packet))))


# ---------------------------------------------------------------------------
# decoding a captured packet
# ---------------------------------------------------------------------------
class Packet:
    def __init__(self, start, end):
        self.start, self.end = start, end        # cycle of the SOP edge, cycle the line is back to J
        self.data = b""                          # all bytes after SYNC
        self.pid = None
        self.problems = []                       # anything that breaks the specification
        self.fields = {}

    @property
    def ok(self):
        return not self.problems

    def __repr__(self):
        return f"Packet({self.pid}, {self.data.hex()}, {'ok' if self.ok else self.problems})"


def decode(changes, period=BIT, tol=1.6):
    """changes: [(cycle, symbol)] from the K that starts the packet to the J that ends the EOP.
    Measures every edge against bit boundaries counted from the SOP edge (period cycles per bit,
    tol cycles of allowed error) and checks everything that the specification asks of a source."""
    pkt = Packet(changes[0][0], changes[-1][0])
    t0 = changes[0][0]
    bits, pos = [], 0.0                          # pos: bit boundary reached, in bits
    se0_start = None
    for (c, s), nxt in zip(changes, changes[1:]):
        if s == SE0:
            se0_start = c
            width = nxt[0] - c
            if not EOP_MIN * period / BIT - 1 <= width <= EOP_MAX * period / BIT + 1:
                pkt.problems.append(f"EOP: SE0 lasted {width} cycles, allowed {EOP_MIN} to {EOP_MAX}")
            break
        if s not in (J, K):
            pkt.problems.append(f"illegal symbol {s} at cycle {c}")
            return pkt
        n = round((nxt[0] - t0) / period) - round(pos)
        expect = t0 + (pos) * period
        if abs(c - expect) > tol:
            pkt.problems.append(f"edge at cycle {c} is {c - expect:+.1f} cycles from the bit boundary")
        if n < 1:
            pkt.problems.append(f"pulse of {nxt[0] - c} cycles is shorter than one bit")
            n = 1
        bits += [0] + [1] * (n - 1)
        pos = round(pos) + n
    if se0_start is None:
        pkt.problems.append("no EOP")
        return pkt
    if changes[-1][1] != J:
        pkt.problems.append("EOP must end with J")
    # remove stuffed bits
    out, ones = [], 0
    for b in bits:
        if ones == 6:
            if b:
                pkt.problems.append("bit stuffing violated: seven 1s in a row")
            ones = 0
            if not b:
                continue
        out.append(b)
        ones = ones + 1 if b else 0
    if ones == 6:
        pkt.problems.append("missing stuffed 0 after six 1s at the end of the packet")
    if out[:8] != [0, 0, 0, 0, 0, 0, 0, 1]:
        pkt.problems.append(f"bad SYNC {out[:8]}")
    body = out[8:]
    if len(body) % 8:
        pkt.problems.append(f"{len(body)} bits after SYNC is not a whole number of bytes")
        body = body[:len(body) // 8 * 8]
    pkt.data = bytes(sum(b << i for i, b in enumerate(body[k:k + 8])) for k in range(0, len(body), 8))
    if not pkt.data:
        pkt.problems.append("no PID")
        return pkt
    p = pkt.data[0]
    if (p ^ (p >> 4)) & 0xF != 0xF:
        pkt.problems.append(f"PID check bits are wrong: {p:#04x}")
        return pkt
    pkt.pid = PID_NAME.get(p & 0xF, f"PID{p & 0xF:#x}")
    n = len(pkt.data)
    if pkt.pid in TOKENS:
        if n != 3:
            pkt.problems.append(f"{pkt.pid} token has {n} bytes, expected 3")
        else:
            v = pkt.data[1] | (pkt.data[2] << 8)
            field = v & 0x7FF
            pkt.fields = dict(address=field & 0x7F, endpoint=field >> 7)
            if (v >> 11) != crc5_of(field):
                pkt.problems.append(f"CRC5 is {v >> 11:#04x}, expected {crc5_of(field):#04x}")
    elif pkt.pid in DATAS:
        if n < 3:
            pkt.problems.append(f"{pkt.pid} packet has {n} bytes")
        else:
            payload, crc = pkt.data[1:-2], pkt.data[-2] | (pkt.data[-1] << 8)
            pkt.fields = dict(payload=payload)
            if n - 3 > 8:
                pkt.problems.append(f"low-speed data packet of {n - 3} bytes (limit 8)")
            if crc != crc16_of(payload):
                pkt.problems.append(f"CRC16 is {crc:#06x}, expected {crc16_of(payload):#06x}")
    elif pkt.pid in HANDSHAKES:
        if n != 1:
            pkt.problems.append(f"{pkt.pid} has {n} bytes, expected 1")
    return pkt


# ---------------------------------------------------------------------------
# peers on the wire, each with its own clock
# ---------------------------------------------------------------------------
def waveform(packet, start, period=BIT):
    """[(cycle, (dp, dm) or None)] for a whole packet that starts at cycle start: SYNC, bytes,
    EOP (SE0 for two bit times), J for one bit time, then the driver lets go (None).
    period is the source's bit time in cycles and may be fractional (a clock that is off)."""
    syms = wire_symbols(packet)
    events, last = [], J
    for i, s in enumerate(syms):
        if s != last:
            events.append((start + round(i * period), LEVELS[s]))
            last = s
    n = len(syms)
    events.append((start + round(n * period), LEVELS[SE0]))
    events.append((start + round((n + 2) * period), LEVELS[J]))
    events.append((start + round((n + 3) * period), None))
    return events


class Peer:
    """Base class: drives the bus from a queue of timed events."""

    def __init__(self):
        self.pending = []                        # [(cycle, level or None)], in time order
        self.level = None                        # what it drives now
        self.sent = []                           # (start cycle, bytes) of every packet it sent

    def drive(self, cycle):
        while self.pending and self.pending[0][0] <= cycle:
            self.level = self.pending.pop(0)[1]
        return self.level

    def send(self, packet, start, period=BIT):
        self.sent.append((start, bytes(packet)))
        self.pending += waveform(packet, start, period)

    def on_cpu_packet(self, pkt, cycle):
        pass


class UsbSource(Peer):
    """Sends fixed packets at fixed cycles, whatever the CPU does. packets: [(start, bytes)].
    skew is the fractional error of its clock (0.015 = 1.5 % slow)."""

    def __init__(self, packets, skew=0.0):
        super().__init__()
        self.period = BIT * (1 + skew)
        for start, p in packets:
            self.send(p, start, self.period)


DEFAULT_DESCRIPTOR = bytes([0x12, 0x01, 0x10, 0x01, 0x00, 0x00, 0x00, 0x08, 0x6A, 0x0B, 0x00, 0x00,
                            0x00, 0x01, 0x00, 0x00, 0x00, 0x01])


class UsbDevice(Peer):
    """A low-speed device at one address with one control endpoint. SETUP + DATA0 is answered with
    ACK; IN is answered with the next chunk of its descriptor (DATA1, DATA0, ...) and moves on only
    when the host's ACK comes. skew: clock error. delay: cycles from the end of the host's packet
    to the start of its answer. nak_in: NAK the first n INs. bad_crc: corrupt its data CRC.
    ignore: stay silent for the first n tokens."""

    def __init__(self, address=0, descriptor=DEFAULT_DESCRIPTOR, skew=0.0, delay=120, nak_in=0, bad_crc=False,
                 ignore=0, chunk=8):
        super().__init__()
        self.address, self.descriptor, self.chunk = address, bytes(descriptor), chunk
        self.period = BIT * (1 + skew)
        self.delay, self.nak_in, self.bad_crc, self.ignore = delay, nak_in, bad_crc, ignore
        self.sent_ok = 0                         # descriptor bytes the host has acknowledged
        self.toggle = 1                          # PID of the next data packet it sends: DATA1 first
        self.expect = None                       # the token that the next packet belongs to
        self.setup = None
        self.last_chunk = 0
        self.events = []                         # what happened, in order, for the tests

    def on_cpu_packet(self, pkt, cycle):
        if not pkt.ok:
            self.events.append(("BAD", pkt.problems[0]))
            return
        at = cycle + self.delay
        if pkt.pid in TOKENS:
            if pkt.fields["address"] != self.address:
                self.expect = None
                return
            if self.ignore:
                self.ignore -= 1
                self.events.append(("IGNORED", pkt.pid))
                return
            self.expect = pkt.pid
            self.events.append((pkt.pid, pkt.fields["endpoint"]))
            if pkt.pid == "IN":
                if self.nak_in:
                    self.nak_in -= 1
                    self.events.append(("NAK",))
                    self.send(handshake_bytes("NAK"), at, self.period)
                elif self.setup is None:
                    self.events.append(("STALL",))
                    self.send(handshake_bytes("STALL"), at, self.period)
                else:
                    chunk = self.descriptor[self.sent_ok:self.sent_ok + self.chunk]
                    self.last_chunk = len(chunk)
                    packet = bytearray(data_bytes("DATA1" if self.toggle else "DATA0", chunk))
                    if self.bad_crc:
                        packet[-1] ^= 0x01
                    self.events.append(("DATA", chunk.hex()))
                    self.send(bytes(packet), at, self.period)
        elif pkt.pid in DATAS and self.expect == "SETUP":
            self.setup = pkt.fields["payload"]
            self.sent_ok, self.toggle, self.expect = 0, 1, None
            self.events.append(("SETUP-DATA", self.setup.hex()))
            self.send(handshake_bytes("ACK"), at, self.period)
        elif pkt.pid == "ACK" and self.expect == "IN":
            self.sent_ok += self.last_chunk
            self.toggle ^= 1
            self.expect = None
            self.events.append(("HOST-ACK", self.sent_ok))


class UsbBus:
    """Connects the CPU's UIO pins to a peer. dp, dm: the UIO bits used as D+ and D-. The line is
    driven by whoever has its output enabled; with nobody driving, D+ is low (the host's pull-down)
    and D- is high (the device's pull-up): J. Call step(oe, out) once per cycle with the CPU's
    UIO_DIR and UIO_OUT values; uio_in is the level of the pins in that cycle.

    cross, cross_level: on a real cable D+ and D- do not switch at the same moment. At every change
    between J and K sent by the peer, both pins read cross_level (0 = both low, 1 = both high) for
    `cross` cycles. USB 2.0 table 7-10 allows up to 210 ns, which is 12.6 cycles."""

    def __init__(self, peer, dp=2, dm=3, cross=0, cross_level=0):
        self.cross, self.cross_level, self.cross_until = cross, cross_level, -1
        self.peer, self.dp, self.dm = peer, dp, dm
        self.cycle = -1
        self.sym = J
        self.uio_in = dm and (1 << dm)
        self.changes = []                        # [(cycle, symbol)]
        self.violations = []
        self.cpu_packets = []                    # decoded packets the CPU sent
        self._cur = None                         # changes of the packet being received
        self._cur_cpu = False
        self.cpu_driving = False

    def step(self, oe, out):
        self.cycle += 1
        c = self.cycle
        cpu = {n: (out >> b) & 1 for n, b in (("dp", self.dp), ("dm", self.dm)) if (oe >> b) & 1}
        self.cpu_driving = bool(cpu)
        pr = self.peer.drive(c)
        peer = {} if pr is None else {"dp": pr[0], "dm": pr[1]}
        if cpu and peer:
            self.violations.append(f"cycle {c}: bus fight, CPU drives {cpu}, peer drives {peer}")
        lv = {}
        for n, idle in (("dp", 0), ("dm", 1)):
            lv[n] = cpu.get(n, peer.get(n, idle))
        sym = symbol(lv["dp"], lv["dm"])
        self.uio_in = (lv["dp"] << self.dp) | (lv["dm"] << self.dm)
        if sym == SE1:
            self.violations.append(f"cycle {c}: both lines high")
        if sym != self.sym:
            if {sym, self.sym} == {J, K} and not self.cpu_driving:
                self.cross_until = c + self.cross
            self.changes.append((c, sym))
            self._edge(c, sym)
            self.sym = sym
        if c < self.cross_until:
            self.uio_in = ((1 << self.dp) | (1 << self.dm)) if self.cross_level else 0

    def _edge(self, c, sym):
        if self._cur is None:
            if sym == K and self.sym == J:
                self._cur, self._cur_cpu = [(c, K)], self.cpu_driving
            return
        self._cur.append((c, sym))
        if sym == J and self._cur[-2][1] == SE0:
            if self._cur_cpu:
                pkt = decode(self._cur)
                self.cpu_packets.append(pkt)
                for p in pkt.problems:
                    self.violations.append(f"CPU packet at cycle {pkt.start}: {p}")
                self.peer.on_cpu_packet(pkt, c)
            self._cur = None
