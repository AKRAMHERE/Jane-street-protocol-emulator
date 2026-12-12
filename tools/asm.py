#!/usr/bin/env python3
"""Assembler for the protocol emulator CPU (ISA v0).

Turns assembly text into 16-bit instruction words using the encoders in isa.py.

Syntax
    ; comment                 everything after ';' is ignored
    label:                    names the address of the next instruction
    .equ NAME, value          constant (value may use earlier names)
    .org addr                 continue at this address (gaps are filled with NOP)
    mnemonic operands         one instruction = one word

Operands
    registers   r0 .. r7
    numbers     255   0xFF   0b1010   -1 (negative numbers only for ldi)
    names       labels, .equ constants, and the port names PIN_IN, UIO_IN,
                POUT, UIO_OUT, UIO_DIR
    sums        NAME+3   NAME-1   (names and numbers joined by + or -)

Instructions
    nop   ret   halt
    ldi rd, imm8            mov rd, rs
    add rd, rs              sub rd, rs          cmp rd, rs
    and rd, rs              or rd, rs           xor rd, rs
    shl rd                  shr rd
    in rd, port             out port, rs
    setb port, bit          clrb port, bit
    skipb port, bit, level  (skip the next instruction if the bit equals level)
    wait n                  djnz rd, target
    jmp target              bz target     bnz target     bc target
    call target

Usage
    python tools/asm.py prog.asm                  print a listing
    python tools/asm.py prog.asm -o prog.hex      also write one hex word per line
"""

import argparse
import re
import sys

import isa

IMEM_WORDS = 128

PORTS = {
    "PIN_IN": isa.PIN_IN,
    "UIO_IN": isa.UIO_IN,
    "POUT": isa.POUT,
    "UIO_OUT": isa.UIO_OUT,
    "UIO_DIR": isa.UIO_DIR,
}

# mnemonic -> (operand kinds, encoder)
INSTRUCTIONS = {
    "nop": ((), isa.nop),
    "ret": ((), isa.ret),
    "halt": ((), isa.halt),
    "ldi": (("reg", "imm8"), isa.ldi),
    "mov": (("reg", "reg"), isa.mov),
    "add": (("reg", "reg"), isa.add),
    "sub": (("reg", "reg"), isa.sub),
    "and": (("reg", "reg"), isa.and_),
    "or": (("reg", "reg"), isa.or_),
    "xor": (("reg", "reg"), isa.xor),
    "cmp": (("reg", "reg"), isa.cmp_),
    "shl": (("reg",), isa.shl),
    "shr": (("reg",), isa.shr),
    "in": (("reg", "port"), isa.in_),
    "out": (("port", "reg"), isa.out),
    "setb": (("port", "bit"), isa.setb),
    "clrb": (("port", "bit"), isa.clrb),
    "skipb": (("port", "bit", "level"), isa.skipb),
    "wait": (("n",), isa.wait),
    "djnz": (("reg", "addr"), isa.djnz),
    "jmp": (("addr",), isa.jmp),
    "bz": (("addr",), isa.bz),
    "bnz": (("addr",), isa.bnz),
    "bc": (("addr",), isa.bc),
    "call": (("addr",), isa.call),
}

# allowed value range for each operand kind
RANGES = {
    "imm8": (-128, 255),
    "n": (0, 255),
    "port": (0, 31),
    "bit": (0, 7),
    "level": (0, 1),
    "addr": (0, IMEM_WORDS - 1),
}

IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
LABEL_RE = re.compile(rf"^\s*({IDENT})\s*:(.*)$")
REG_RE = re.compile(r"^[rR]([0-7])$")
NUMBER_RE = re.compile(r"^(0[xX][0-9a-fA-F]+|0[bB][01]+|[0-9]+)$")


class AsmError(Exception):
    """One or more problems in the source. .errors holds 'file:line: message' strings."""

    def __init__(self, errors):
        self.errors = errors
        super().__init__("\n".join(errors))


class Line:
    def __init__(self, number, text, addr=None, word=None):
        self.number = number
        self.text = text
        self.addr = addr
        self.word = word


def _is_reserved(name):
    return name.lower() in INSTRUCTIONS or REG_RE.match(name) is not None


def _evaluate(expr, symbols):
    """Evaluate 'term (+|-) term ...' where a term is a number or a symbol."""
    expr = expr.replace(" ", "")
    if not expr:
        raise ValueError("missing value")
    if not re.fullmatch(r"[+-]?[^+-]+([+-][^+-]+)*", expr):
        raise ValueError(f"cannot read '{expr}'")
    total = 0
    for sign, tok in re.findall(r"([+-]?)([^+-]+)", expr):
        if NUMBER_RE.match(tok):
            value = int(tok, 0)
        elif tok in symbols:
            value = symbols[tok]
        elif re.fullmatch(IDENT, tok):
            raise ValueError(f"unknown name '{tok}'")
        else:
            raise ValueError(f"cannot read '{tok}'")
        total += -value if sign == "-" else value
    return total


def _split_operands(text):
    text = text.strip()
    return [] if not text else [p.strip() for p in text.split(",")]


def assemble(source, filename="<input>"):
    """Assemble source text. Returns (words, lines).

    words: list of 16-bit ints from address 0 up to the last used address.
    lines: list of Line objects (with .addr and .word set where an instruction was emitted).
    Raises AsmError listing every problem found.
    """
    errors = []
    symbols = dict(PORTS)
    defined_at = {}          # name -> line number, for the duplicate check
    lines, pending = [], []  # pending: (Line, mnemonic, operand strings)
    pc = 0

    def err(number, msg):
        errors.append(f"{filename}:{number}: {msg}")

    # ---- pass 1: labels, constants, addresses ----
    for number, raw in enumerate(source.splitlines(), start=1):
        line = Line(number, raw.rstrip())
        lines.append(line)
        text = raw.split(";", 1)[0]

        while True:  # one or more labels at the start of the line
            m = LABEL_RE.match(text)
            if not m:
                break
            name, text = m.group(1), m.group(2)
            if _is_reserved(name):
                err(number, f"'{name}' is an instruction or register name, so it cannot be a label")
            elif name in symbols:
                where = f" (first defined at line {defined_at[name]})" if name in defined_at else " (it is a port name)"
                err(number, f"'{name}' is already defined{where}")
            else:
                symbols[name] = pc
                defined_at[name] = number

        text = text.strip()
        if not text:
            continue

        head, _, rest = text.partition(" ")
        head_lower = head.lower()

        if head_lower == ".equ":
            parts = _split_operands(rest)
            if len(parts) != 2 or not re.match(f"^{IDENT}$", parts[0]):
                err(number, ".equ needs a name and a value, like: .equ BIT_TX, 3")
                continue
            name = parts[0]
            if _is_reserved(name):
                err(number, f"'{name}' is an instruction or register name, so it cannot be a constant")
                continue
            if name in symbols:
                err(number, f"'{name}' is already defined")
                continue
            try:
                symbols[name] = _evaluate(parts[1], symbols)
                defined_at[name] = number
            except ValueError as e:
                err(number, f".equ {name}: {e}")
            continue

        if head_lower == ".org":
            try:
                target = _evaluate(rest, symbols)
            except ValueError as e:
                err(number, f".org: {e}")
                continue
            if not 0 <= target < IMEM_WORDS:
                err(number, f".org address must be 0 to {IMEM_WORDS - 1}, got {target}")
            elif target < pc:
                err(number, f".org {target} would move backwards (already at {pc})")
            else:
                pc = target
            continue

        if head_lower.startswith("."):
            err(number, f"unknown directive '{head}'")
            continue

        if head_lower not in INSTRUCTIONS:
            err(number, f"unknown instruction '{head}'")
            continue

        if pc >= IMEM_WORDS:
            err(number, f"program is longer than the {IMEM_WORDS}-word instruction memory")
            continue
        line.addr = pc
        pending.append((line, head_lower, _split_operands(rest)))
        pc += 1

    # ---- pass 2: encode ----
    for line, mnemonic, operands in pending:
        kinds, encode = INSTRUCTIONS[mnemonic]
        if len(operands) != len(kinds):
            err(line.number, f"'{mnemonic}' takes {len(kinds)} operand(s), got {len(operands)}")
            continue
        values, ok = [], True
        for kind, text in zip(kinds, operands):
            if kind == "reg":
                m = REG_RE.match(text)
                if not m:
                    err(line.number, f"expected a register r0-r7, got '{text}'")
                    ok = False
                else:
                    values.append(int(m.group(1)))
                continue
            try:
                value = _evaluate(text, symbols)
            except ValueError as e:
                err(line.number, str(e))
                ok = False
                continue
            low, high = RANGES[kind]
            if not low <= value <= high:
                err(line.number, f"{kind} must be {low} to {high}, got {value}")
                ok = False
                continue
            if kind == "imm8":
                value &= 0xFF
            values.append(value)
        if ok:
            line.word = encode(*values)

    if errors:
        errors.sort(key=lambda e: int(e.split(":")[1]))
        raise AsmError(errors)

    words = []
    for line in lines:
        if line.word is not None:
            words.extend([isa.nop()] * (line.addr - len(words)))
            words.append(line.word)
    return words, lines


def format_listing(lines):
    out = []
    for line in lines:
        if line.word is not None:
            out.append(f"{line.addr:03d}  {line.word:04x}  {line.text}")
        else:
            out.append(f"{'':3}  {'':4}  {line.text}")
    return "\n".join(out)


def format_hex(words):
    """One 4-digit hex word per line, the format Verilog $readmemh reads."""
    return "".join(f"{w:04x}\n" for w in words)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Assemble a protocol emulator program.")
    ap.add_argument("source", help="assembly file")
    ap.add_argument("-o", "--output", help="write hex words to this file")
    ap.add_argument("-q", "--quiet", action="store_true", help="do not print the listing")
    args = ap.parse_args(argv)

    with open(args.source) as f:
        text = f.read()
    try:
        words, lines = assemble(text, args.source)
    except AsmError as e:
        print("\n".join(e.errors), file=sys.stderr)
        return 1

    if not args.quiet:
        print(format_listing(lines))
    print(f"{len(words)} of {IMEM_WORDS} words used", file=sys.stderr)
    if args.output:
        with open(args.output, "w") as f:
            f.write(format_hex(words))
    return 0


if __name__ == "__main__":
    sys.exit(main())
