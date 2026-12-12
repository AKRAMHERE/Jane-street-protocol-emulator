"""Instruction encoding for the protocol emulator CPU (ISA v0).

Single source of truth for the 16-bit instruction format, matching the
Encoding tab of the pin map spreadsheet. The cocotb tests use it now, and
the assembler (step 3) builds on it.

Every function returns one 16-bit instruction word.
"""

# ---- port numbers (see the header of src/io_ports.v) ----
PIN_IN = 0     # read:  ui_in
UIO_IN = 1     # read:  uio_in
POUT = 2       # r/w:   uo_out
UIO_OUT = 3    # r/w:   uio_out
UIO_DIR = 4    # r/w:   uio_oe (1 = output)

# ---- opcodes ----
OP_SYS, OP_LDI, OP_ALU, OP_SHIFT = 0x0, 0x1, 0x2, 0x3
OP_IN, OP_OUT, OP_BIT, OP_SKIPB = 0x4, 0x5, 0x6, 0x7
OP_WAIT, OP_DJNZ, OP_JMP, OP_BR, OP_CALL = 0x8, 0x9, 0xA, 0xB, 0xC

# ALU function codes (bits [5:3])
F_ADD, F_SUB, F_AND, F_OR, F_XOR, F_CMP, F_MOV = range(7)

# branch conditions (bits [11:10])
C_BZ, C_BNZ, C_BC = 0, 1, 2


def _check(name, value, low, high):
    if not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}, got {value!r}")
    return value


def _reg(r):
    return _check("register", r, 0, 7)


def _port(p):
    return _check("port", p, 0, 31)


def _bit(b):
    return _check("bit", b, 0, 7)


def _addr(a):
    return _check("address", a, 0, 127)


# ---- system ----
def nop():
    return 0x0000


def ret():
    return 0x0001


def halt():
    return 0x0002


# ---- data ----
def ldi(rd, imm8):
    return (OP_LDI << 12) | (_reg(rd) << 9) | _check("imm8", imm8, 0, 255)


def _alu(fn, rd, rs):
    return (OP_ALU << 12) | (_reg(rd) << 9) | (_reg(rs) << 6) | (fn << 3)


def add(rd, rs):
    return _alu(F_ADD, rd, rs)


def sub(rd, rs):
    return _alu(F_SUB, rd, rs)


def and_(rd, rs):
    return _alu(F_AND, rd, rs)


def or_(rd, rs):
    return _alu(F_OR, rd, rs)


def xor(rd, rs):
    return _alu(F_XOR, rd, rs)


def cmp_(rd, rs):
    return _alu(F_CMP, rd, rs)


def mov(rd, rs):
    return _alu(F_MOV, rd, rs)


def shl(rd):
    return (OP_SHIFT << 12) | (_reg(rd) << 9)


def shr(rd):
    return (OP_SHIFT << 12) | (_reg(rd) << 9) | 1


# ---- I/O ----
def in_(rd, port):
    return (OP_IN << 12) | (_reg(rd) << 9) | _port(port)


def out(port, rs):
    return (OP_OUT << 12) | (_reg(rs) << 9) | _port(port)


def setb(port, bit):
    return (OP_BIT << 12) | (1 << 11) | (_bit(bit) << 8) | _port(port)


def clrb(port, bit):
    return (OP_BIT << 12) | (_bit(bit) << 8) | _port(port)


def skipb(port, bit, level):
    return (OP_SKIPB << 12) | (_check("level", level, 0, 1) << 11) | (_bit(bit) << 8) | _port(port)


# ---- timing and control ----
def wait(n):
    return (OP_WAIT << 12) | _check("n", n, 0, 255)


def djnz(rd, addr):
    return (OP_DJNZ << 12) | (_reg(rd) << 9) | _addr(addr)


def jmp(addr):
    return (OP_JMP << 12) | _addr(addr)


def _br(cond, addr):
    return (OP_BR << 12) | (cond << 10) | _addr(addr)


def bz(addr):
    return _br(C_BZ, addr)


def bnz(addr):
    return _br(C_BNZ, addr)


def bc(addr):
    return _br(C_BC, addr)


def call(addr):
    return (OP_CALL << 12) | _addr(addr)
