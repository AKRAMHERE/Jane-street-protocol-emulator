#!/usr/bin/env python3
"""Instruction-level simulator for the protocol emulator CPU (ISA v0).

A second, independent model of the CPU. It is written from the RTL's bit
slices rather than from isa.py, and the fuzz test in test/test_diff.py checks
that it matches the real hardware cycle for cycle.

Use it to debug firmware without a Verilog simulation:

    python tools/sim.py prog.asm                       run, print final state
    python tools/sim.py prog.asm --trace               one line per instruction
    python tools/sim.py prog.asm --ui 0x08 --pins      set ui_in, show pin changes

From Python:

    cpu = sim.CPU(words, inputs=lambda cycle: (ui_in, uio_in))
    reason = cpu.run(max_cycles=10000)      # 'halted', 'spin' or 'max_cycles'
    cpu.regs, cpu.z, cpu.c, cpu.pc, cpu.cycle, cpu.pout, cpu.pin_log

Timing matches the hardware: one cycle per instruction, WAIT n takes n cycles,
and an OUT/SETB/CLRB at cycle k shows on the pins from cycle k+1. Input pins
go through two flip-flops, so a read at cycle k returns the pins as they were in
cycle k - 2. inputs(cycle) gives the (ui_in, uio_in) values on the pins in that
cycle, cycle 0 being the first instruction. Before cycle 0 the pins are taken to
have been at their cycle 0 values.
"""

import argparse
import sys

import disasm

IMEM_WORDS = 256
INPUT_DELAY = 2                       # input synchronizer: two flip-flops per pin
JMP_SELF_OPCODE = 0xA


class SimError(Exception):
    pass


class CPU:
    def __init__(self, program, inputs=(0, 0), strict=False):
        """program: list of words. Unused memory holds jump-to-self, like the cocotb harness.
        inputs: (ui_in, uio_in) constants, or a function cycle -> (ui_in, uio_in).
        strict: raise SimError on RET with nothing to return to (the hardware stack
                is not reset, so that case is undefined there)."""
        if len(program) > IMEM_WORDS:
            raise SimError(f"program has {len(program)} words, memory holds {IMEM_WORDS}")
        self.imem = [(JMP_SELF_OPCODE << 12) | addr for addr in range(IMEM_WORDS)]
        for addr, word in enumerate(program):
            if not 0 <= word <= 0xFFFF:
                raise SimError(f"word {addr} is not 16 bits: {word:#x}")
            self.imem[addr] = word
        self._inputs = inputs if callable(inputs) else (lambda cycle, v=tuple(inputs): v)
        self.strict = strict

        self.regs = [0] * 8
        self.z = 0
        self.c = 0
        self.pc = 0
        self.halted = False
        self.cycle = 0                    # cycles elapsed since reset release
        self.stack = [0] * 4
        self.sp = 0
        self.depth = 0                    # real call depth, for strict mode only
        self.pout = 0
        self.uout = 0
        self.udir = 0
        self.pin_log = []                 # (cycle, 'POUT'|'UIO_OUT'|'UIO_DIR', value)
        self.trace = None                 # set to a list to collect one text line per instruction

    # ---- port bus ----
    def _read(self, port):
        if port in (0, 1):
            return self._inputs(max(0, self.cycle - INPUT_DELAY))[port] & 0xFF
        return {2: self.pout, 3: self.uout, 4: self.udir}.get(port, 0)

    def _write(self, port, value):
        names = {2: "POUT", 3: "UIO_OUT", 4: "UIO_DIR"}
        if port not in names:
            return                         # input and reserved ports ignore writes
        value &= 0xFF
        if port == 2:
            self.pout = value
        elif port == 3:
            self.uout = value
        else:
            self.udir = value
        self.pin_log.append((self.cycle + 1, names[port], value))   # visible from the next cycle

    # ---- execution ----
    def step(self):
        """Execute one instruction. Returns the number of cycles it took (0 if halted)."""
        if self.halted:
            return 0
        w = self.imem[self.pc]
        before = (self.pc, list(self.regs), self.z, self.c, self.pout, self.uout, self.udir)

        op = (w >> 12) & 0xF
        rd = (w >> 9) & 7
        rs = (w >> 6) & 7
        func = (w >> 3) & 7
        imm = w & 0xFF
        target = w & 0xFF
        port = w & 0x1F
        bit = (w >> 8) & 7
        a = self.regs[rd]
        b = self.regs[rs]
        next_pc = (self.pc + 1) & 0xFF
        cost = 1

        if op == 0x0:
            misc = w & 0xF
            if misc == 1:                                   # RET
                if self.strict and self.depth == 0:
                    raise SimError(f"RET with empty stack at pc={self.pc}")
                self.sp = (self.sp - 1) & 3
                self.depth -= 1
                next_pc = self.stack[self.sp]
            elif misc == 2:                                 # HALT
                self.halted = True
                next_pc = self.pc
        elif op == 0x1:                                     # LDI
            self.regs[rd] = imm
        elif op == 0x2:                                     # ALU
            if func == 0:
                full = a + b
            elif func in (1, 5):
                full = (a - b) & 0x1FF
            elif func == 2:
                full = a & b
            elif func == 3:
                full = a | b
            elif func == 4:
                full = a ^ b
            elif func == 6:
                full = b
            else:
                full = None                                 # func 7: reserved, acts as NOP
            if full is not None:
                if func != 5:
                    self.regs[rd] = full & 0xFF
                if func != 6:
                    self.z = int((full & 0xFF) == 0)
                if func in (0, 1, 5):
                    self.c = (full >> 8) & 1
        elif op == 0x3:                                     # SHL / SHR
            if w & 1:
                self.regs[rd] = a >> 1
                self.c = a & 1
            else:
                self.regs[rd] = (a << 1) & 0xFF
                self.c = a >> 7
        elif op == 0x4:                                     # IN
            self.regs[rd] = self._read(port)
        elif op == 0x5:                                     # OUT
            self._write(port, a)
        elif op == 0x6:                                     # SETB / CLRB
            mask = 1 << bit
            value = self._read(port)
            self._write(port, value | mask if (w >> 11) & 1 else value & ~mask)
        elif op == 0x7:                                     # SKIPB
            if (self._read(port) >> bit) & 1 == (w >> 11) & 1:
                next_pc = (self.pc + 2) & 0xFF
        elif op == 0x8:                                     # WAIT
            if imm > 1:
                cost = imm
        elif op == 0x9:                                     # DJNZ
            new = (a - 1) & 0xFF
            self.regs[rd] = new
            if new != 0:
                next_pc = target
        elif op == 0xA:                                     # JMP
            next_pc = target
        elif op == 0xB:                                     # BZ / BNZ / BC
            cond = (w >> 10) & 3
            if (cond == 0 and self.z) or (cond == 1 and not self.z) or (cond == 2 and self.c):
                next_pc = target
        elif op == 0xC:                                     # CALL
            self.stack[self.sp] = (self.pc + 1) & 0xFF
            self.sp = (self.sp + 1) & 3
            self.depth += 1
            next_pc = target
        # 0xD to 0xF: reserved, NOP

        if self.trace is not None:
            self.trace.append(self._trace_line(before, w, cost))
        self.cycle += cost
        self.pc = next_pc
        return cost

    def run(self, max_cycles=100000):
        """Run until HALT, a jump-to-self, or max_cycles. Returns the reason."""
        while self.cycle < max_cycles:
            w = self.imem[self.pc]
            if (w >> 12) == JMP_SELF_OPCODE and (w & 0xFF) == self.pc:
                return "spin"
            self.step()
            if self.halted:
                return "halted"
        return "max_cycles"

    # ---- trace ----
    def _trace_line(self, before, w, cost):
        return f"{self.cycle:6d}  {before[0]:03d}  {w:04x}  {disasm.disassemble(w):<22}" + self._changes(before)

    def _changes(self, before):
        pc0, regs0, z0, c0, pout0, uout0, udir0 = before
        parts = []
        for i in range(8):
            if self.regs[i] != regs0[i]:
                parts.append(f"r{i}={self.regs[i]:#04x}")
        if self.z != z0:
            parts.append(f"Z={self.z}")
        if self.c != c0:
            parts.append(f"C={self.c}")
        if self.pout != pout0:
            parts.append(f"POUT={self.pout:#04x}")
        if self.uout != uout0:
            parts.append(f"UIO_OUT={self.uout:#04x}")
        if self.udir != udir0:
            parts.append(f"UIO_DIR={self.udir:#04x}")
        return ("; " + " ".join(parts)) if parts else ""

    def summary(self):
        regs = " ".join(f"r{i}={v:02x}" for i, v in enumerate(self.regs))
        return (f"pc={self.pc} cycles={self.cycle} Z={self.z} C={self.c}\n"
                f"{regs}\n"
                f"POUT={self.pout:#04x} UIO_OUT={self.uout:#04x} UIO_DIR={self.udir:#04x}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run a program on the instruction-level simulator.")
    ap.add_argument("source", help="assembly file")
    ap.add_argument("--ui", type=lambda s: int(s, 0), default=0, help="ui_in value (default 0)")
    ap.add_argument("--uio", type=lambda s: int(s, 0), default=0, help="uio_in value (default 0)")
    ap.add_argument("--max-cycles", type=int, default=100000)
    ap.add_argument("--trace", action="store_true", help="print one line per instruction")
    ap.add_argument("--pins", action="store_true", help="print every output pin change")
    args = ap.parse_args(argv)

    import asm
    with open(args.source) as f:
        text = f.read()
    try:
        words, _ = asm.assemble(text, args.source)
    except asm.AsmError as e:
        print("\n".join(e.errors), file=sys.stderr)
        return 1

    cpu = CPU(words, inputs=(args.ui, args.uio))
    if args.trace:
        cpu.trace = []
    try:
        reason = cpu.run(args.max_cycles)
    except SimError as e:
        print(f"simulation error: {e}", file=sys.stderr)
        return 1
    if args.trace:
        print("\n".join(cpu.trace))
    if args.pins:
        for cycle, name, value in cpu.pin_log:
            print(f"cycle {cycle:6d}  {name:<8} = {value:#04x}")
    print(f"stopped: {reason}")
    print(cpu.summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())
