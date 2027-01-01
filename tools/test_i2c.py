"""I2C master tests on the simulator. Run from the repo root:
    python -m unittest discover -s tools -p "test_i2c.py" -v

The bus and the target are i2cdec.I2cBus and I2cTarget: models that know nothing about
the CPU. The bus is fed the master's UIO_DIR and UIO_OUT every cycle, and it measures
every pulse and gap on SDA and SCL against the I2C specification (UM10204).

A second master, written in Python (Hand), exists only to prove the models: the target
must understand a master that is not our firmware before it can judge ours.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import asm
import i2cdec
import sim

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLES = os.path.join(ROOT, "examples")

SDA, SCL = 0, 1
# mode: (I2C_SU, I2C_WH, I2C_WL, largest rise time in cycles, SCL period in cycles)
PRESETS = {
    "100k": (98, 240, 253, 60, 600),
    "400k": (26, 40, 75, 18, 150),
    "1M": (10, 16, 25, 7, 60),
}
# every combination of fast and slow rising edges that matters
def rises(rmax):
    return [(0, 0), (rmax, rmax), (rmax, 0), (0, rmax)]       # (SDA, SCL)

HEADER = """
        .equ I2C_SDA, 0
        .equ I2C_SCL, 1
        .equ I2C_SU,  {su}
        .equ I2C_WH,  {wh}
        .equ I2C_WL,  {wl}
"""
LIB = '        .include "../firmware/i2c.asm"\n'


def header(mode, waits=None):
    su, wh, wl = waits if waits else PRESETS[mode][:3]
    return HEADER.format(su=su, wh=wh, wl=wl)


class Wire:
    """Connects a bus to a running simulator: feeds it UIO_DIR and UIO_OUT cycle by cycle
    and returns the line levels as uio_in. reads holds the cycle of every input read."""

    def __init__(self, bus):
        self.bus, self.cpu = bus, None
        self.fed, self.i, self.oe, self.out = -1, 0, 0, 0
        self.reads = []
        self.recording = True

    def __call__(self, cycle):
        if self.recording:
            self.reads.append(cycle)
        log = self.cpu.pin_log
        while self.fed < cycle:
            self.fed += 1
            while self.i < len(log) and log[self.i][0] <= self.fed:
                if log[self.i][1] == "UIO_DIR":
                    self.oe = log[self.i][2]
                elif log[self.i][1] == "UIO_OUT":
                    self.out = log[self.i][2]
                self.i += 1
            self.bus.step(self.oe, self.out)
        return (0, self.bus.uio_in)


def run_master(source, targets, rise=0, mode=None, sda_rise=None, scl_rise=None, max_cycles=3_000_000):
    words = asm.assemble(source, "<i2c>", base_dir=EXAMPLES)[0]
    bus = i2cdec.I2cBus(targets, rise=rise, mode=mode, sda_rise=sda_rise, scl_rise=scl_rise)
    wire = Wire(bus)
    cpu = sim.CPU(words, inputs=wire, strict=True)
    wire.cpu = cpu
    assert cpu.run(max_cycles) == "halted"
    wire.recording = False
    for c in range(wire.fed + 1, cpu.cycle + 5):      # let the bus see the last edges
        wire(c)
    return cpu, bus, wire, words


# ---------------------------------------------------------------------------
# firmware used by the tests
# ---------------------------------------------------------------------------
def write_read_program(mode, data=(0xDE, 0xAD, 0xBE), mem_addr=0x00, address=0x50, waits=None):
    """Write data at mem_addr, read it back with a repeated START. r4 = OR of all ACK bits,
    r5, r6, r7 = the first three bytes read (the last one answered with NACK)."""
    a_w, a_r = address << 1, (address << 1) | 1
    lines = [header(mode, waits), "call i2c_init", "call i2c_start", f"ldi r0, {a_w}", "call i2c_wbyte", "mov r4, r0",
             f"ldi r0, {mem_addr}", "call i2c_wbyte", "or r4, r0"]
    for b in data:
        lines += [f"ldi r0, {b}", "call i2c_wbyte", "or r4, r0"]
    lines += ["call i2c_stop", "call i2c_start", f"ldi r0, {a_w}", "call i2c_wbyte", "or r4, r0",
              f"ldi r0, {mem_addr}", "call i2c_wbyte", "or r4, r0", "call i2c_start", f"ldi r0, {a_r}",
              "call i2c_wbyte", "or r4, r0", "ldi r1, 0", "call i2c_rbyte", "mov r5, r0", "ldi r1, 0",
              "call i2c_rbyte", "mov r6, r0", "ldi r1, 1", "call i2c_rbyte", "mov r7, r0", "call i2c_stop",
              "halt", LIB]
    return "\n".join("        " + l if not l.startswith((" ", ".")) and ":" not in l else l for l in lines) + "\n"


def fill_program(mode, count):
    """Write bytes 0, 1, 2 ... (count of them) from memory address 0 in one transfer, then read
    them all back in one transfer. Every byte read is sent to POUT so the test can collect it."""
    return header(mode) + f"""
        call i2c_init
        call i2c_start
        ldi  r0, 0xA0
        call i2c_wbyte
        ldi  r0, 0
        call i2c_wbyte
        ldi  r4, 0
        ldi  r5, 1
fill:   mov  r0, r4
        call i2c_wbyte
        add  r4, r5
        ldi  r6, {count & 0xFF}
        cmp  r4, r6
        bnz  fill
        call i2c_stop
        call i2c_start
        ldi  r0, 0xA0
        call i2c_wbyte
        ldi  r0, 0
        call i2c_wbyte
        call i2c_start
        ldi  r0, 0xA1
        call i2c_wbyte
        ldi  r4, 0
        ldi  r1, 0
take:   call i2c_rbyte
        out  POUT, r0
        add  r4, r5
        ldi  r6, {(count - 1) & 0xFF}
        cmp  r4, r6
        bnz  take
        ldi  r1, 1
        call i2c_rbyte
        out  POUT, r0
        call i2c_stop
        halt
""" + LIB


def stored(cpu):
    """The values the program wrote to POUT, in order (a different pin group from SDA and SCL)."""
    return [v for c, n, v in cpu.pin_log if n == "POUT"]


# ---------------------------------------------------------------------------
# Python master, independent of the firmware
# ---------------------------------------------------------------------------
class Hand:
    """A slow, simple I2C master that steps the bus directly. phase = cycles per bus state."""

    def __init__(self, bus, phase=100):
        self.bus, self.phase = bus, phase
        self.sda_low = False
        self.scl_low = False

    def hold(self, n=None, sda_low=None, scl_low=None):
        if sda_low is not None:
            self.sda_low = sda_low
        if scl_low is not None:
            self.scl_low = scl_low
        for _ in range(self.phase if n is None else n):
            self.bus.step(int(self.sda_low) | (int(self.scl_low) << 1), 0)

    def idle(self, n=None):
        self.hold(n, sda_low=False, scl_low=False)

    def start(self):
        self.hold(sda_low=False)               # SDA high
        self.hold(scl_low=False)               # SCL high
        self.hold(sda_low=True)                # START
        self.hold(scl_low=True)

    def stop(self, after=None):
        self.hold(sda_low=True)
        self.hold(scl_low=False)
        self.hold(after, sda_low=False)        # STOP

    def wbyte(self, value):
        for k in range(7, -1, -1):
            self.hold(sda_low=not (value >> k) & 1)
            self.hold(scl_low=False)
            self.hold(scl_low=True)
        self.hold(sda_low=False)               # let go for the ACK
        self.hold(scl_low=False)
        ack = self.bus.sda == 0
        self.hold(scl_low=True)
        return ack

    def rbyte(self, ack):
        self.hold(sda_low=False)
        value = 0
        for _ in range(8):
            self.hold(scl_low=False)
            value = (value << 1) | self.bus.sda
            self.hold(scl_low=True)
        self.hold(sda_low=ack)
        self.hold(scl_low=False)
        self.hold(scl_low=True)
        self.hold(sda_low=False)
        return value


# ---------------------------------------------------------------------------
class TargetModel(unittest.TestCase):
    """The bus and the target must be right before they can judge the master."""

    def setUp(self):
        self.t = i2cdec.I2cTarget(0x50)
        self.bus = i2cdec.I2cBus([self.t], rise=3)
        self.m = Hand(self.bus)
        self.m.idle()

    def test_write_then_random_read(self):
        m = self.m
        m.start()
        self.assertTrue(m.wbyte(0xA0))
        self.assertTrue(m.wbyte(0x10))
        self.assertTrue(m.wbyte(0x11))
        self.assertTrue(m.wbyte(0x22))
        m.stop()
        m.start()
        self.assertTrue(m.wbyte(0xA0))
        self.assertTrue(m.wbyte(0x10))
        m.start()                                              # repeated START
        self.assertTrue(m.wbyte(0xA1))
        self.assertEqual(m.rbyte(True), 0x11)
        self.assertEqual(m.rbyte(False), 0x22)
        m.stop()
        self.assertEqual(self.t.memory[0x10:0x12], [0x11, 0x22])
        self.assertEqual(self.t.events, [
            "START", ("ADDR", 0x50, "W", "ACK"), ("POINTER", 0x10), ("WRITE", 0x11, "ACK"),
            ("WRITE", 0x22, "ACK"), "STOP", "START", ("ADDR", 0x50, "W", "ACK"), ("POINTER", 0x10),
            "START", ("ADDR", 0x50, "R", "ACK"), ("READ", 0x11, "ACK"), ("READ", 0x22, "NACK"), "STOP"])

    def test_wrong_address_is_not_acknowledged(self):
        self.m.start()
        self.assertFalse(self.m.wbyte(0xA2))                   # address 0x51
        self.m.stop()
        self.assertEqual(self.t.events, ["START", ("ADDR", 0x51, "W", "NACK"), "STOP"])

    def test_sda_is_free_after_nack_and_stop(self):
        self.m.start()
        self.m.wbyte(0xA2)
        self.m.stop()
        self.m.idle()
        self.assertEqual((self.bus.sda, self.bus.scl), (1, 1))

    def test_data_nack(self):
        t = i2cdec.I2cTarget(0x50, nack_data_at=1)
        bus = i2cdec.I2cBus([t])
        m = Hand(bus)
        m.idle()
        m.start()
        self.assertTrue(m.wbyte(0xA0))
        self.assertTrue(m.wbyte(0x00))
        self.assertTrue(m.wbyte(0x01))
        self.assertFalse(m.wbyte(0x02))
        m.stop()
        self.assertEqual(t.events[-2], ("WRITE", 0x02, "NACK"))

    def test_busy_device_refuses_then_answers(self):
        t = i2cdec.I2cTarget(0x50, refuse=2)
        m = Hand(i2cdec.I2cBus([t]))
        m.idle()
        results = []
        for _ in range(3):
            m.start()
            results.append(m.wbyte(0xA0))
            m.stop()
        self.assertEqual(results, [False, False, True])

    def test_clock_stretching_holds_scl_low(self):
        t = i2cdec.I2cTarget(0x50, stretch=500)
        bus = i2cdec.I2cBus([t])
        m = Hand(bus, phase=40)
        m.idle()
        m.start()
        m.wbyte(0xA0)                                          # the target stretches after this one
        m.hold(700, scl_low=False)                             # this master does not wait: it just lets go
        # the Hand master does not wait, but SCL must have stayed low for the stretch
        lows = [b - a for a, b in zip(bus.scl_falls, bus.scl_rises)]
        self.assertGreater(max(lows), 450)

    def test_rise_time_is_modelled(self):
        bus = i2cdec.I2cBus([], rise=7)
        for _ in range(3):
            bus.step(2, 0)                                     # master pulls SCL low
        self.assertEqual(bus.scl, 0)
        levels = []
        for _ in range(10):
            bus.step(0, 0)
            levels.append(bus.scl)
        self.assertEqual(levels, [0] * 7 + [1] * 3)            # up after exactly 7 cycles

    def test_separate_rise_times(self):
        bus = i2cdec.I2cBus([], rise=0, sda_rise=5, scl_rise=2)
        bus.step(3, 0)
        levels = [(bus.step(0, 0), bus.sda, bus.scl)[1:] for _ in range(6)]
        self.assertEqual(levels, [(0, 0), (0, 0), (0, 1), (0, 1), (0, 1), (1, 1)])


class MonitorCatchesViolations(unittest.TestCase):
    """The specification watcher must fail a master that is too fast or wrong."""

    def hand(self, mode, phase):
        t = i2cdec.I2cTarget(0x50)
        bus = i2cdec.I2cBus([t], mode=mode)
        m = Hand(bus, phase=phase)
        m.idle(400)
        return m, bus

    def test_slow_hand_master_passes(self):
        m, bus = self.hand("400k", 100)
        m.start()
        m.wbyte(0xA0)
        m.stop()
        m.idle(400)
        self.assertEqual(bus.violations, [])

    def test_clock_too_fast(self):
        m, bus = self.hand("400k", 20)
        m.start()
        m.wbyte(0xA0)
        m.stop()
        text = "\n".join(bus.violations)
        for what in ("tHIGH", "tLOW", "tPERIOD", "tSUSTO"):
            self.assertIn(what, text)

    def test_mode_limits_differ(self):
        for mode, ok in (("100k", False), ("400k", True), ("1M", True)):
            m, bus = self.hand(mode, 100 if mode != "100k" else 100)
            m.start()
            m.wbyte(0xA0)
            m.stop()
            self.assertEqual(bus.violations == [], ok, (mode, bus.violations[:2]))

    def test_start_too_soon_after_stop(self):
        m, bus = self.hand("400k", 100)
        m.start()
        m.wbyte(0xA0)
        m.stop(after=10)
        m.hold(5, sda_low=True)                                # new START 15 cycles after the STOP
        m.hold(100, scl_low=True)
        self.assertTrue(any("tBUF" in v for v in bus.violations), bus.violations)

    def test_data_changing_too_close_to_the_clock_edge(self):
        bus = i2cdec.I2cBus([i2cdec.I2cTarget(0x50)], mode="400k")
        for oe, n in ((2, 50), (3, 3), (1, 50)):               # SCL low, SDA falls, 3 cycles later SCL rises
            for _ in range(n):
                bus.step(oe, 0)
        self.assertTrue(any("tSUDAT" in v for v in bus.violations), bus.violations)

    def test_master_driving_a_line_high_is_flagged(self):
        bus = i2cdec.I2cBus([i2cdec.I2cTarget(0x50)])
        bus.step(0x01, 0x01)                                   # DIR=1 and OUT=1 on SDA
        self.assertTrue(any("drives sda high" in v for v in bus.violations))

    def test_rise_time_over_the_limit_is_refused(self):
        with self.assertRaises(ValueError):
            i2cdec.I2cBus([], rise=19, mode="400k")

    def test_spec_numbers(self):
        s = i2cdec.SPEC
        self.assertEqual((s["400k"]["tLOW"], s["400k"]["tHIGH"], s["400k"]["tSUDAT"]), (78, 36, 6))
        self.assertEqual((s["100k"]["tLOW"], s["100k"]["tHIGH"], s["100k"]["tSUSTA"]), (282, 240, 282))
        self.assertEqual((s["1M"]["tLOW"], s["1M"]["tHIGH"], s["1M"]["tPERIOD"]), (30, 16, 60))


# ---------------------------------------------------------------------------
class Basics(unittest.TestCase):
    def test_example_program(self):
        with open(os.path.join(EXAMPLES, "i2c_eeprom.asm")) as f:
            source = f.read()
        t = i2cdec.I2cTarget(0x50)
        cpu, bus, _, _ = run_master(source, [t], rise=10, mode="400k")
        self.assertEqual(cpu.regs[4], 0, "every byte acknowledged")
        self.assertEqual(cpu.regs[5:8], [0xDE, 0xAD, 0xBE])
        self.assertEqual(t.memory[:3], [0xDE, 0xAD, 0xBE])
        self.assertEqual(t.events, [
            "START", ("ADDR", 0x50, "W", "ACK"), ("POINTER", 0), ("WRITE", 0xDE, "ACK"), ("WRITE", 0xAD, "ACK"),
            ("WRITE", 0xBE, "ACK"), "STOP", "START", ("ADDR", 0x50, "W", "ACK"), ("POINTER", 0), "START",
            ("ADDR", 0x50, "R", "ACK"), ("READ", 0xDE, "ACK"), ("READ", 0xAD, "ACK"), ("READ", 0xBE, "NACK"), "STOP"])
        self.assertEqual(bus.violations, [])

    def test_write_and_read_back_in_every_mode_and_on_every_bus(self):
        for mode, preset in PRESETS.items():
            for sda_r, scl_r in rises(preset[3]):
                with self.subTest(mode=mode, sda_rise=sda_r, scl_rise=scl_r):
                    t = i2cdec.I2cTarget(0x50)
                    cpu, bus, _, _ = run_master(write_read_program(mode, data=(0x00, 0xFF, 0xA5)), [t],
                                                mode=mode, sda_rise=sda_r, scl_rise=scl_r)
                    self.assertEqual(cpu.regs[4], 0)
                    self.assertEqual(cpu.regs[5:8], [0x00, 0xFF, 0xA5])
                    self.assertEqual(t.memory[:3], [0x00, 0xFF, 0xA5])
                    self.assertEqual(bus.violations, [])

    def test_address_and_pointer_other_than_zero(self):
        t = i2cdec.I2cTarget(0x2A)
        cpu, bus, _, _ = run_master(write_read_program("400k", data=(1, 2, 3), mem_addr=0xFE, address=0x2A), [t])
        self.assertEqual(cpu.regs[5:8], [1, 2, 3])
        self.assertEqual(t.memory[0xFE:], [1, 2])           # the pointer wraps at 256
        self.assertEqual(t.memory[0], 3)

    def test_all_256_values_each_way(self):
        for mode in PRESETS:
            with self.subTest(mode=mode):
                t = i2cdec.I2cTarget(0x50)
                cpu, bus, _, _ = run_master(fill_program(mode, 256), [t], mode=mode)
                self.assertEqual(t.memory, list(range(256)))
                self.assertEqual(stored(cpu), list(range(256)))
                self.assertEqual(bus.violations, [])

    def test_wrong_address_returns_nack(self):
        src = header("400k") + """
        call i2c_init
        call i2c_start
        ldi  r0, 0xA2
        call i2c_wbyte
        mov  r4, r0
        bnz  nack
        ldi  r5, 1
nack:   call i2c_stop
        halt
""" + LIB
        t = i2cdec.I2cTarget(0x50)
        cpu, bus, _, _ = run_master(src, [t], mode="400k")
        self.assertEqual(cpu.regs[4], 1)
        self.assertEqual(cpu.regs[5], 0, "Z must be 0 for a NACK")
        self.assertEqual(t.events, ["START", ("ADDR", 0x51, "W", "NACK"), "STOP"])
        self.assertEqual(bus.violations, [])

    def test_no_device_on_the_bus(self):
        src = header("400k") + """
        call i2c_init
        call i2c_start
        ldi  r0, 0xA0
        call i2c_wbyte
        mov  r4, r0
        call i2c_stop
        halt
""" + LIB
        cpu, bus, _, _ = run_master(src, [], mode="400k")
        self.assertEqual(cpu.regs[4], 1)
        self.assertEqual(bus.violations, [])

    def test_acknowledge_polling_of_a_busy_device(self):
        src = header("400k") + """
        call i2c_init
        ldi  r5, 0
        ldi  r6, 1
poll:   add  r5, r6                 ; count the tries
        call i2c_start
        ldi  r0, 0xA0
        call i2c_wbyte
        bz   done                   ; ACK: the device is ready
        call i2c_stop
        jmp  poll
done:   call i2c_stop
        halt
""" + LIB
        t = i2cdec.I2cTarget(0x50, refuse=4)
        cpu, bus, _, _ = run_master(src, [t], mode="400k")
        self.assertEqual(cpu.regs[5], 5)
        self.assertEqual(bus.violations, [])

    def test_data_nack_is_reported(self):
        src = header("400k") + """
        call i2c_init
        call i2c_start
        ldi  r0, 0xA0
        call i2c_wbyte
        ldi  r0, 0
        call i2c_wbyte
        ldi  r0, 5
        call i2c_wbyte
        mov  r4, r0
        ldi  r0, 6
        call i2c_wbyte
        mov  r5, r0
        call i2c_stop
        halt
""" + LIB
        t = i2cdec.I2cTarget(0x50, nack_data_at=1)
        cpu, bus, _, _ = run_master(src, [t], mode="400k")
        self.assertEqual((cpu.regs[4], cpu.regs[5]), (0, 1))

    def test_clock_stretching_is_waited_for(self):
        for stretch in (300, 3000):
            for mode in PRESETS:
                with self.subTest(mode=mode, stretch=stretch):
                    t = i2cdec.I2cTarget(0x50, stretch=stretch)
                    cpu, bus, _, _ = run_master(write_read_program(mode), [t], mode=mode)
                    self.assertEqual(cpu.regs[5:8], [0xDE, 0xAD, 0xBE])
                    self.assertEqual(cpu.regs[4], 0)
                    self.assertEqual(bus.violations, [])
                    lows = [b - a for a, b in zip(bus.scl_falls, bus.scl_rises)]
                    self.assertGreaterEqual(max(lows), stretch)

    def test_matches_the_python_master(self):
        """The firmware and the independent Python master leave the target in the same state
        and produce the same event list."""
        t1 = i2cdec.I2cTarget(0x50)
        run_master(write_read_program("400k"), [t1], mode="400k")
        t2 = i2cdec.I2cTarget(0x50)
        m = Hand(i2cdec.I2cBus([t2]), phase=60)
        m.idle(300)
        m.start()
        for b in (0xA0, 0x00, 0xDE, 0xAD, 0xBE):
            m.wbyte(b)
        m.stop()
        m.start()
        m.wbyte(0xA0)
        m.wbyte(0x00)
        m.start()
        m.wbyte(0xA1)
        self.assertEqual([m.rbyte(True), m.rbyte(True), m.rbyte(False)], [0xDE, 0xAD, 0xBE])
        m.stop()
        self.assertEqual(t1.events, t2.events)
        self.assertEqual(t1.memory, t2.memory)


class Pins(unittest.TestCase):
    """What the routines do to the pins themselves."""

    def test_open_drain_and_other_pins_untouched(self):
        src = header("400k") + """
        setb UIO_OUT, 7             ; some other pin is an output driving high
        setb UIO_DIR, 7
        setb UIO_DIR, 5             ; and another is an output driving low
""" + """
        call i2c_init
        call i2c_start
        ldi  r0, 0xA0
        call i2c_wbyte
        ldi  r0, 0
        call i2c_wbyte
        ldi  r0, 0x5A
        call i2c_wbyte
        call i2c_stop
        halt
""" + LIB
        t = i2cdec.I2cTarget(0x50)
        cpu, bus, _, _ = run_master(src, [t], mode="400k")
        mask = (1 << SDA) | (1 << SCL)
        outs = [v for c, n, v in cpu.pin_log if n == "UIO_OUT"]
        dirs = [v for c, n, v in cpu.pin_log if n == "UIO_DIR"]
        self.assertTrue(all(v & mask == 0 for v in outs), "UIO_OUT bits 0 and 1 must stay low")
        self.assertTrue(all(v & 0xA0 == 0xA0 for v in dirs[1:]), "bits 7 and 5 stay outputs")
        self.assertTrue(all(v & 0x1C == 0 for v in dirs), "no other pin changes direction")
        self.assertEqual(cpu.udir, 0xA0, "both lines are released at the end")
        self.assertEqual(cpu.uout & 0x80, 0x80)
        self.assertEqual(bus.violations, [])
        self.assertEqual(t.memory[0], 0x5A)

    def test_lines_are_released_between_transfers(self):
        t = i2cdec.I2cTarget(0x50)
        cpu, bus, _, _ = run_master(write_read_program("400k"), [t], mode="400k")
        self.assertEqual(cpu.udir & 3, 0)
        self.assertEqual((bus.sda, bus.scl), (1, 1))


class Contracts(unittest.TestCase):
    """What each routine promises about the lines when it starts and when it returns.
    Found by bug injection: with the library's own call order these promises are never
    needed, so only a test that breaks the order can see them."""

    DIRTY = """
        setb UIO_OUT, I2C_SDA
        setb UIO_OUT, I2C_SCL
        setb UIO_DIR, I2C_SDA
        setb UIO_DIR, I2C_SCL
"""

    def go(self, body, mode="400k", **target_args):
        t = i2cdec.I2cTarget(0x50, **target_args)
        cpu, bus, _, _ = run_master(header(mode) + body + LIB, [t], mode=mode)
        return cpu, bus, t

    def test_init_releases_both_lines_and_clears_the_latch(self):
        cpu, bus, _ = self.go(self.DIRTY + "call i2c_init\nhalt\n")
        self.assertEqual(cpu.udir & 3, 0)
        self.assertEqual(cpu.uout & 3, 0)

    def test_init_touches_only_sda_and_scl(self):
        cpu, bus, _ = self.go("setb UIO_OUT, 6\nsetb UIO_DIR, 6\nsetb UIO_DIR, 5\ncall i2c_init\nhalt\n")
        self.assertEqual((cpu.udir, cpu.uout), (0x60, 0x40))

    def test_start_works_from_a_bus_held_low(self):
        body = "setb UIO_DIR, I2C_SDA\nsetb UIO_DIR, I2C_SCL\n" + """
        call i2c_start
        ldi  r0, 0xA0
        call i2c_wbyte
        mov  r4, r0
        call i2c_stop
        halt
"""
        cpu, bus, t = self.go(body)
        self.assertEqual(cpu.regs[4], 0)
        # the caller's own pulls were a START (SDA fell while SCL was high); ours is the second
        self.assertEqual(t.events, ["START", "START", ("ADDR", 0x50, "W", "ACK"), "STOP"])

    def test_start_releases_sda_first(self):
        body = "call i2c_init\nsetb UIO_DIR, I2C_SDA\ncall i2c_start\nhalt\n"
        cpu, bus, t = self.go(body)
        # the caller's own pull-down was a START (SCL was high); letting go of SDA is a STOP, then the START
        self.assertEqual(t.events, ["START", "STOP", "START"])
        self.assertEqual(cpu.udir & 3, 3, "after a START the master holds both lines low")

    def test_rbyte_releases_sda_before_the_first_clock(self):
        body = """
        call i2c_init
        call i2c_start
        ldi  r0, 0xA1
        call i2c_wbyte
        setb UIO_DIR, I2C_SDA
        ldi  r1, 1
        call i2c_rbyte
        mov  r5, r0
        call i2c_stop
        halt
"""
        t = i2cdec.I2cTarget(0x50, memory=[0x96] + [0] * 255)
        cpu, bus, _, _ = run_master(header("400k") + body + LIB, [t], mode="400k")
        self.assertEqual(cpu.regs[5], 0x96)

    def test_rbyte_gives_sda_back_after_ack_and_after_nack(self):
        for last in (0, 1):
            with self.subTest(nack=last):
                body = f"""
        call i2c_init
        call i2c_start
        ldi  r0, 0xA1
        call i2c_wbyte
        ldi  r1, {last}
        call i2c_rbyte
        halt
"""
                cpu, bus, t = self.go(body)
                self.assertEqual(cpu.udir & 1, 0, "SDA must be released when rbyte returns")
                self.assertEqual(cpu.udir & 2, 2, "SCL is low")

    def test_wbyte_gives_sda_back(self):
        body = "call i2c_init\ncall i2c_start\nldi r0, 0x00\ncall i2c_wbyte\nhalt\n"
        cpu, bus, t = self.go(body)
        self.assertEqual(cpu.udir & 1, 0)

    def test_start_set_up_covers_the_bus_free_time(self):
        """i2c_init has no wait of its own: the START that follows must be slow enough alone."""
        for mode, (su, wh, wl, _, _) in PRESETS.items():
            self.assertGreaterEqual(2 * wh + 3, i2cdec.SPEC[mode]["tBUF"], mode)


class Timing(unittest.TestCase):
    """The numbers in the header of firmware/i2c.asm are true, and they meet the specification."""

    def measure(self, mode, sda_r, scl_r):
        t = i2cdec.I2cTarget(0x50)
        cpu, bus, _, _ = run_master(write_read_program(mode), [t], mode=mode, sda_rise=sda_r, scl_rise=scl_r)
        return cpu, bus

    def test_every_mode_meets_the_specification(self):
        for mode, preset in PRESETS.items():
            for sda_r, scl_r in rises(preset[3]):
                with self.subTest(mode=mode, sda_rise=sda_r, scl_rise=scl_r):
                    _, bus = self.measure(mode, sda_r, scl_r)
                    self.assertEqual(bus.violations, [])
                    for key in ("tLOW", "tHIGH", "tPERIOD", "tSUDAT", "tSUSTA", "tHDSTA", "tSUSTO", "tBUF"):
                        self.assertIn(key, bus.measured, key)

    def test_formulas_in_the_header(self):
        for mode, (su, wh, wl, rmax, period) in PRESETS.items():
            with self.subTest(mode=mode):
                _, bus = self.measure(mode, 0, 0)
                m = bus.measured
                self.assertEqual(m["tLOW"], su + wl + 3)
                self.assertEqual(m["tHIGH"], wh + 5)              # 2 cycles: input flip-flops
                self.assertEqual(m["tPERIOD"], su + wl + wh + 9)
                self.assertEqual(m["tSUSTA"], 2 * wh + 5)
                self.assertEqual(m["tHDSTA"], wh + 1)
                self.assertEqual(m["tSUSTO"], wh + 5)
                self.assertEqual(m["tSUDAT"], su + 2)

    def test_formulas_with_slow_edges(self):
        for mode, (su, wh, wl, rmax, period) in PRESETS.items():
            with self.subTest(mode=mode):
                _, bus = self.measure(mode, rmax, rmax)           # both edges slow: low time grows by R
                self.assertGreaterEqual(bus.measured["tLOW"], su + wl + 3 + rmax)
                _, bus = self.measure(mode, rmax, 0)              # slow SDA, fast SCL: the set-up time shrinks by Rd
                self.assertGreaterEqual(bus.measured["tSUDAT"], su + 2 - rmax)
                self.assertLess(bus.measured["tSUDAT"], su + 3)

    def test_frequencies(self):
        """The table in the header is true: each preset runs at the speed on its line."""
        for mode, (su, wh, wl, rmax, period) in PRESETS.items():
            _, bus = self.measure(mode, 0, 0)
            self.assertEqual(bus.measured["tPERIOD"], period)
            self.assertEqual(60e6 / period, {"100k": 100e3, "400k": 400e3, "1M": 1e6}[mode])

    def test_one_cycle_faster_would_break_the_specification(self):
        """The presets sit exactly on the limit: take one cycle off the waits and the monitor objects."""
        for mode in PRESETS:
            su, wh, wl = PRESETS[mode][:3]
            for name, (s2, h2, l2) in (("SU", (su - 1, wh, wl)), ("WL", (su, wh, wl - 1)), ("WH", (su, wh - 1, wl))):
                if name == "WL" and wl <= 1:
                    continue
                t = i2cdec.I2cTarget(0x50)
                _, bus, _, _ = run_master(write_read_program(mode, waits=(s2, h2, l2)), [t], mode=mode)
                self.assertNotEqual(bus.violations, [], f"{mode}: {name} - 1 should violate the period limit")

    def test_waits_stay_within_255(self):
        for mode, (su, wh, wl, _, _) in PRESETS.items():
            self.assertLessEqual(max(su, wh, wl), 255)


class Size(unittest.TestCase):
    def test_library_and_example_fit(self):
        words = asm.assemble(write_read_program("400k"), "<i2c>", base_dir=EXAMPLES)[0]
        self.assertLessEqual(len(words), 128)
        path = os.path.join(EXAMPLES, "i2c_eeprom.asm")
        with open(path) as f:
            example = asm.assemble(f.read(), path)[0]
        self.assertLessEqual(len(example), 128)
        lib = asm.assemble(header("400k") + "halt\n" + LIB, "<i2c>", base_dir=EXAMPLES)[0]
        self.assertLessEqual(len(lib), 90)

    def test_call_depth_is_two(self):
        src = header("400k") + "call i2c_init\ncall i2c_start\nldi r0,0xA0\ncall i2c_wbyte\nldi r1,1\ncall i2c_rbyte\ncall i2c_stop\nhalt\n" + LIB
        words = asm.assemble(src, "<i2c>", base_dir=EXAMPLES)[0]
        wire = Wire(i2cdec.I2cBus([i2cdec.I2cTarget(0x50)]))
        cpu = sim.CPU(words, inputs=wire, strict=True)
        wire.cpu = cpu
        deepest = 0
        while not cpu.halted and cpu.cycle < 400_000:
            cpu.step()
            deepest = max(deepest, cpu.depth)
        self.assertTrue(cpu.halted)
        self.assertEqual(deepest, 2)


if __name__ == "__main__":
    unittest.main()
