"""I2C bus and target models for testing the master firmware. They know nothing about the
CPU: the bus is fed what the master pulls low in each cycle, and returns what the lines
look like. Everything is counted in CPU cycles at 60 MHz.

    bus = I2cBus([I2cTarget(0x50)], rise=10)
    for oe, out in per_cycle_values_of_UIO_DIR_and_UIO_OUT:
        bus.step(oe, out)
        uio_in = bus.uio_in          # what the master reads in that cycle

Lines are open drain: a line is low if anybody pulls it low, and goes high `rise` cycles
after the last one lets go (the pull-up charging the wire). Each target reacts to the
lines one cycle after it sees them.

The bus also watches the master against the I2C specification (NXP UM10204) and writes
anything wrong to violations. The limits for each mode are in SPEC, in cycles. They are
the minimum times on the line, so a slow rise time eats into the master's set-up time,
the way it does in real hardware.

Measured minima are kept in measured, for tests that check exact timing.
"""

# NXP UM10204, minimum times in ns, turned into cycles at 60 MHz (rounded up).
SPEC_NS = {
    "100k": dict(tLOW=4700, tHIGH=4000, tSUSTA=4700, tHDSTA=4000, tSUSTO=4000, tBUF=4700, tSUDAT=250, rise=1000, tPERIOD=10000),
    "400k": dict(tLOW=1300, tHIGH=600, tSUSTA=600, tHDSTA=600, tSUSTO=600, tBUF=1300, tSUDAT=100, rise=300, tPERIOD=2500),
    "1M":   dict(tLOW=500, tHIGH=260, tSUSTA=260, tHDSTA=260, tSUSTO=260, tBUF=500, tSUDAT=50, rise=120, tPERIOD=1000),
}
CYCLE_NS = 1000.0 / 60.0


def _cycles(ns):
    return int(-(-ns * 60 // 1000))              # ceil(ns * 60 / 1000)


SPEC = {mode: {k: _cycles(v) for k, v in d.items()} for mode, d in SPEC_NS.items()}


class I2cTarget:
    """A 24C02-like memory. Write: address, pointer byte, then data bytes (the pointer
    counts up). Read: data from the pointer on, the pointer counts up. A repeated START
    between the pointer byte and the read address is the usual random read.

    stretch:     cycles to hold SCL low after the ninth clock of the address byte
    refuse:      number of times to NACK its own address before answering (a busy chip)
    nack_data_at: index of a written data byte to answer NACK to (0 = the first one)
    """

    def __init__(self, address=0x50, memory=None, stretch=0, refuse=0, nack_data_at=None):
        self.address = address
        self.memory = list(memory) if memory is not None else [0xFF] * 256
        self.stretch = stretch
        self.refuse = refuse
        self.nack_data_at = nack_data_at
        self.sda_low = False
        self.scl_low = False
        self.events = []                          # what happened, for the tests to compare
        self.state = "IDLE"
        self.pointer = 0
        self.psda, self.pscl = 1, 1
        self.hold = 0
        self.bits = 0
        self.shift = 0
        self.need_pointer = False
        self.rw = 0
        self.byte = 0
        self.master_acked = False
        self.written = 0                          # data bytes received in this write

    # ---- one cycle ----
    def feed(self, sda, scl):
        psda, pscl = self.psda, self.pscl
        self.psda, self.pscl = sda, scl
        if self.hold:
            self.hold -= 1
            if not self.hold:
                self.scl_low = False
        if pscl and scl and psda and not sda:
            self._start()
        elif pscl and scl and not psda and sda:
            self._stop()
        elif not pscl and scl:
            self._rise(sda)
        elif pscl and not scl:
            self._fall()

    def _start(self):
        self.events.append("START")
        self.state, self.bits, self.shift = "ADDR", 0, 0
        self.sda_low = False

    def _stop(self):
        self.events.append("STOP")
        self.state = "IDLE"
        self.sda_low = False

    def _rise(self, sda):
        if self.state in ("ADDR", "WDATA"):
            self.shift = (self.shift << 1) | sda
            self.bits += 1
        elif self.state == "RACK":
            self.master_acked = (sda == 0)

    def _drive_bit(self):
        self.sda_low = not (self.byte >> (7 - self.bits)) & 1

    def _fall(self):
        s = self.state
        if s in ("ADDR", "WDATA") and self.bits == 8:
            value, self.bits, self.shift = self.shift, 0, 0
            if s == "ADDR":
                address, self.rw = value >> 1, value & 1
                ack = address == self.address
                if ack and self.refuse:
                    self.refuse -= 1
                    ack = False
                self.events.append(("ADDR", address, "R" if self.rw else "W", "ACK" if ack else "NACK"))
                if ack:
                    self.sda_low = True
                    self.state = "WACK"
                    if not self.rw:
                        self.need_pointer, self.written = True, 0
                else:
                    self.state = "IGNORE"
            else:
                ack = not (self.nack_data_at is not None and not self.need_pointer
                           and self.written == self.nack_data_at)
                if self.need_pointer:
                    self.pointer, self.need_pointer = value, False
                    self.events.append(("POINTER", value))
                else:
                    self.memory[self.pointer] = value
                    self.pointer = (self.pointer + 1) & 0xFF
                    self.written += 1
                    self.events.append(("WRITE", value, "ACK" if ack else "NACK"))
                if ack:
                    self.sda_low = True
                    self.state = "WACK"
                else:
                    self.state = "IGNORE"
        elif s == "WACK":
            self.sda_low = False
            if self.stretch and self.events and isinstance(self.events[-1], tuple) and self.events[-1][0] == "ADDR":
                self.scl_low, self.hold = True, self.stretch
            if self.rw:
                self.byte, self.bits = self.memory[self.pointer], 0
                self.state = "RDATA"
                self._drive_bit()
            else:
                self.state, self.bits, self.shift = "WDATA", 0, 0
        elif s == "RDATA":
            self.bits += 1
            if self.bits == 8:
                self.sda_low = False
                self.state = "RACK"
            else:
                self._drive_bit()
        elif s == "RACK":
            self.events.append(("READ", self.byte, "ACK" if self.master_acked else "NACK"))
            if self.master_acked:
                self.pointer = (self.pointer + 1) & 0xFF
                self.byte, self.bits = self.memory[self.pointer], 0
                self.state = "RDATA"
                self._drive_bit()
            else:
                self.sda_low = False
                self.state = "IGNORE"


class I2cBus:
    def __init__(self, targets, rise=0, sda=0, scl=1, mode=None, sda_rise=None, scl_rise=None):
        """rise: cycles a line needs to come up after everybody let go. sda_rise and scl_rise
        set one line's rise time on its own (the worst case is a slow SDA and a fast SCL).
        mode: '100k', '400k' or '1M' to check the master against that specification."""
        self.targets = list(targets)
        self.rises = {"sda": rise if sda_rise is None else sda_rise,
                      "scl": rise if scl_rise is None else scl_rise}
        rise = max(self.rises.values())
        self.sda_bit, self.scl_bit = sda, scl
        self.mode = mode
        self.limits = SPEC[mode] if mode else None
        if self.limits and rise > self.limits["rise"]:
            raise ValueError(f"rise time {rise} cycles is slower than the {mode} limit of {self.limits['rise']}")
        self.cycle = -1
        self.sda, self.scl = 1, 1
        self.pulled = {"sda": set(), "scl": set()}
        self.released_at = {"sda": -10**9, "scl": -10**9}
        self.last_releasers = {"sda": set(), "scl": set()}
        self.violations = []
        self.measured = {}
        self.t = dict(scl_fall=None, scl_rise=None, sda_master=None, start=None, stop=None)
        self.scl_rises, self.scl_falls = [], []
        self.sda_events = []                      # (cycle, level) of every SDA change
        self.master_changes = 0
        self.uio_in = 0

    def _note(self, name, value, limit_key=None):
        self.measured[name] = min(self.measured.get(name, value), value)
        if self.limits and limit_key and value < self.limits[limit_key]:
            self.violations.append(f"cycle {self.cycle}: {name} was {value} cycles, the {self.mode} limit is {self.limits[limit_key]}")

    def step(self, oe, out):
        """Advance one cycle. oe and out are the master's UIO_DIR and UIO_OUT in this cycle."""
        self.cycle += 1
        c = self.cycle
        for bit, name in ((self.sda_bit, "sda"), (self.scl_bit, "scl")):
            if (oe >> bit) & 1 and (out >> bit) & 1:
                self.violations.append(f"cycle {c}: master drives {name} high")
        pulls = {
            "sda": {"master"} if (oe >> self.sda_bit) & 1 and not (out >> self.sda_bit) & 1 else set(),
            "scl": {"master"} if (oe >> self.scl_bit) & 1 and not (out >> self.scl_bit) & 1 else set(),
        }
        for i, t in enumerate(self.targets):
            if t.sda_low:
                pulls["sda"].add(i)
            if t.scl_low:
                pulls["scl"].add(i)
        levels, causes = {}, {}
        for name in ("sda", "scl"):
            prev_pulled = self.pulled[name]
            now = pulls[name]
            if now:
                level = 0
                self.released_at[name] = None
            else:
                if self.released_at[name] is None:
                    self.released_at[name] = c
                    self.last_releasers[name] = set(prev_pulled)
                level = 1 if c - self.released_at[name] >= self.rises[name] else 0
            levels[name] = level
            causes[name] = (now - prev_pulled) if level == 0 else self.last_releasers[name]
            self.pulled[name] = set(now)
        old_sda, old_scl = self.sda, self.scl
        self.sda, self.scl = levels["sda"], levels["scl"]
        self._monitor(c, old_sda, old_scl, causes)
        for t in self.targets:
            t.feed(self.sda, self.scl)
        self.uio_in = (self.sda << self.sda_bit) | (self.scl << self.scl_bit)

    # ---- the specification watcher ----
    def _monitor(self, c, old_sda, old_scl, causes):
        sda, scl, t = self.sda, self.scl, self.t
        if scl != old_scl:
            if scl:                                           # SCL rises
                self.scl_rises.append(c)
                if t["scl_fall"] is not None:
                    self._note("tLOW", c - t["scl_fall"], "tLOW")
                if t["scl_rise"] is not None:
                    self._note("tPERIOD", c - t["scl_rise"], "tPERIOD")
                if t["sda_master"] is not None and t["scl_fall"] is not None and t["sda_master"] > t["scl_fall"]:
                    self._note("tSUDAT", c - t["sda_master"], "tSUDAT")
                t["scl_rise"] = c
            else:                                             # SCL falls
                self.scl_falls.append(c)
                if t["scl_rise"] is not None:
                    self._note("tHIGH", c - t["scl_rise"], "tHIGH")
                if t["start"] is not None and t["start"] > (t["scl_fall"] or -1):
                    self._note("tHDSTA", c - t["start"], "tHDSTA")
                t["scl_fall"] = c
        if sda != old_sda:
            self.sda_events.append((c, sda))
            if scl and old_scl:                               # SDA moved while SCL is high
                if not sda:                                   # START
                    if t["scl_rise"] is not None and t["scl_fall"] is not None and t["scl_rise"] > t["scl_fall"]:
                        self._note("tSUSTA", c - t["scl_rise"], "tSUSTA")
                    if t["stop"] is not None:
                        self._note("tBUF", c - t["stop"], "tBUF")
                    t["start"] = c
                else:                                         # STOP
                    if t["scl_rise"] is not None:
                        self._note("tSUSTO", c - t["scl_rise"], "tSUSTO")
                    t["stop"] = c
            elif "master" in causes["sda"]:
                t["sda_master"] = c

    @property
    def events(self):
        return self.targets[0].events

    def period(self):
        """SCL period (rise to rise) in cycles, from the rises seen so far, excluding long gaps."""
        gaps = [b - a for a, b in zip(self.scl_rises, self.scl_rises[1:])]
        return min(gaps) if gaps else None
