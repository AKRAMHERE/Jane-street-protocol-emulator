"""Disassembler for the protocol emulator CPU (ISA v0).

disassemble(word) returns assembler text that behaves exactly like the word
does on the CPU. Words that the CPU treats as NOP (reserved opcodes 0xD-0xF,
unused SYS codes, ALU function 7, branch condition 3) come back as 'nop', and
bits the CPU ignores are dropped. The text can be fed back to asm.py.
"""

import isa

PORT_NAMES = {isa.PIN_IN: "PIN_IN", isa.UIO_IN: "UIO_IN", isa.POUT: "POUT",
              isa.UIO_OUT: "UIO_OUT", isa.UIO_DIR: "UIO_DIR"}

ALU_NAMES = {0: "add", 1: "sub", 2: "and", 3: "or", 4: "xor", 5: "cmp", 6: "mov"}
BRANCH_NAMES = {0: "bz", 1: "bnz", 2: "bc"}


def _port(p):
    return PORT_NAMES.get(p, str(p))


def disassemble(word):
    op = (word >> 12) & 0xF
    rd = (word >> 9) & 7
    rs = (word >> 6) & 7
    port = word & 0x1F
    bit = (word >> 8) & 7
    imm = word & 0xFF
    target = word & 0xFF

    if op == isa.OP_SYS:
        misc = word & 0xF
        return {1: "ret", 2: "halt"}.get(misc, "nop")
    if op == isa.OP_LDI:
        return f"ldi r{rd}, {imm}"
    if op == isa.OP_ALU:
        func = (word >> 3) & 7
        return f"{ALU_NAMES[func]} r{rd}, r{rs}" if func in ALU_NAMES else "nop"
    if op == isa.OP_SHIFT:
        return f"{'shr' if word & 1 else 'shl'} r{rd}"
    if op == isa.OP_IN:
        return f"in r{rd}, {_port(port)}"
    if op == isa.OP_OUT:
        return f"out {_port(port)}, r{rd}"
    if op == isa.OP_BIT:
        return f"{'setb' if (word >> 11) & 1 else 'clrb'} {_port(port)}, {bit}"
    if op == isa.OP_SKIPB:
        return f"skipb {_port(port)}, {bit}, {(word >> 11) & 1}"
    if op == isa.OP_WAIT:
        return f"wait {imm}"
    if op == isa.OP_DJNZ:
        return f"djnz r{rd}, {target}"
    if op == isa.OP_JMP:
        return f"jmp {target}"
    if op == isa.OP_BR:
        cond = (word >> 10) & 3
        return f"{BRANCH_NAMES[cond]} {target}" if cond in BRANCH_NAMES else "nop"
    if op == isa.OP_CALL:
        return f"call {target}"
    return "nop"          # 0xD to 0xF: reserved
