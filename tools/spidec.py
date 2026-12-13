"""SPI slave model for testing the master firmware. It knows nothing about the CPU:
it sees the master's pins (chip select, clock, MOSI) one cycle at a time and drives MISO
the way a real mode-0 slave does.

    slave = SpiSlave(replies=[[0xFF, 0xEF, 0x40, 0x18]])
    for pins in per_cycle_values_of_POUT:
        slave.feed(pins)
        miso = slave.miso            # what the master reads in that cycle

Mode 0: the slave samples MOSI on every rising clock edge and moves to its next output
bit on every falling clock edge. The first bit of a reply is on MISO as soon as chip
select goes low. Chip select is active low. The slave ignores everything until it has
seen chip select high once (POUT is 0 right after reset).

Anything the master does that a real slave could not cope with is listed in violations.
"""


class SpiSlave:
    def __init__(self, replies=(), cs_bit=3, sck_bit=1, mosi_bit=2):
        """replies: one list of reply bytes per transaction (chip-select-low period).
        Bytes beyond the end of a list are answered with 0x00."""
        self.replies = [list(r) for r in replies]
        self.cs_bit, self.sck_bit, self.mosi_bit = cs_bit, sck_bit, mosi_bit
        self.armed = False
        self.selected = False
        self.prev_sck = 0
        self.out = 0
        self.pending = 0
        self.bits = 0
        self.shift = 0
        self.byte_done = False
        self.transactions = []            # bytes the master sent, one list per transaction
        self.violations = []
        self.miso = 0
        self.rises = []                   # cycle of every rising clock edge while selected
        self.falls = []
        self.cycle = -1

    def _reply(self, index):
        t = len(self.transactions) - 1
        r = self.replies[t] if t < len(self.replies) else []
        return r[index] if index < len(r) else 0

    def feed(self, pins):
        """Advance one cycle with the master's output pins as they are in that cycle."""
        self.cycle += 1
        cs = (pins >> self.cs_bit) & 1
        sck = (pins >> self.sck_bit) & 1
        mosi = (pins >> self.mosi_bit) & 1
        if cs:
            self.armed = True
        selected = self.armed and cs == 0
        if selected and not self.selected:                       # chip select falls
            self.transactions.append([])
            self.bits = self.shift = 0
            self.byte_done = False
            self.out = self._reply(0)
            if sck:
                self.violations.append(f"cycle {self.cycle}: clock high when chip select fell")
        if self.selected and not selected and self.bits != 0:
            self.violations.append(f"cycle {self.cycle}: chip select released in the middle of a byte")
        if not self.selected and not selected and sck and self.armed:
            self.violations.append(f"cycle {self.cycle}: clock moved while chip select was high")
        self.selected = selected
        if selected:
            if sck and not self.prev_sck:                        # rising edge: sample MOSI
                self.rises.append(self.cycle)
                self.shift = (self.shift << 1) | mosi
                self.bits += 1
                if self.bits == 8:
                    self.transactions[-1].append(self.shift)
                    self.pending = self._reply(len(self.transactions[-1]))
                    self.bits = self.shift = 0
                    self.byte_done = True
            if self.prev_sck and not sck:                        # falling edge: next output bit
                self.falls.append(self.cycle)
                if self.byte_done:
                    self.out = self.pending
                    self.byte_done = False
                else:
                    self.out = (self.out << 1) & 0xFF
        self.prev_sck = sck
        self.miso = (self.out >> 7) & 1 if selected else 0
