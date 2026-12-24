"""Random program generator for fuzzing the CPU against the simulator.

random_image(rng) returns a 256-word instruction memory image:

    0 .. 5      prologue: writes random non-zero values to POUT, UIO_OUT and UIO_DIR, so a
                bug that leaks an output register onto another port shows up
    6 .. N-1    main program: random instructions, mostly forward jumps
    N           HALT
    S .. S+M    a subroutine of plain instructions ending in RET (CALL always targets S)
    the rest    jump-to-self, as in the cocotb harness

Rules that keep the programs meaningful on the real hardware:
  - RET only appears at the end of the subroutine, and the subroutine is only
    entered with CALL, so the return stack is never read before it is written
    (the hardware does not reset it).
  - Jumps, branches and DJNZ stay inside the main program.
  - Bits the CPU ignores are set at random in 30% of words, so the decoder is
    tested for ignoring them.
Some programs loop forever or run off the end. The caller drops those, which it
can tell from the simulator.
"""

import isa

# bits of each opcode's word that the CPU ignores (read off cpu.v)
DONT_CARE = {
    0x0: 0x0FF0, 0x1: 0x0100, 0x2: 0x0007, 0x3: 0x01FE,
    0x4: 0x01E0, 0x5: 0x01E0, 0x6: 0x00E0, 0x7: 0x00E0,
    0x8: 0x0F00, 0x9: 0x0180, 0xA: 0x0F80, 0xB: 0x0380, 0xC: 0x0F80,
    0xD: 0x0FFF, 0xE: 0x0FFF, 0xF: 0x0FFF,
}


def _port(rng):
    return rng.randrange(5) if rng.random() < 0.65 else rng.randrange(5, 32)   # real ports vs reserved ones


def _noise(rng, word):
    if rng.random() < 0.3:
        mask = DONT_CARE[word >> 12]
        word |= rng.randrange(0x10000) & mask
    return word


def _straight(rng):
    """One instruction with no control flow."""
    kind = rng.choices(
        ["ldi", "alu", "shift", "in", "out", "bit", "wait", "nop", "reserved"],
        [12, 22, 6, 8, 8, 10, 4, 2, 2])[0]
    r = lambda: rng.randrange(8)
    if kind == "ldi":
        return isa.ldi(r(), rng.randrange(256))
    if kind == "alu":
        func = rng.randrange(8)               # 7 is the reserved function
        return (0x2 << 12) | (r() << 9) | (r() << 6) | (func << 3)
    if kind == "shift":
        return isa.shr(r()) if rng.random() < 0.5 else isa.shl(r())
    if kind == "in":
        return isa.in_(r(), _port(rng))
    if kind == "out":
        return isa.out(_port(rng), r())
    if kind == "bit":
        fn = isa.setb if rng.random() < 0.5 else isa.clrb
        return fn(_port(rng), rng.randrange(8))
    if kind == "wait":
        return isa.wait(rng.choice([0, 1, 2, 3, 5, 9, 17, 40]))
    if kind == "nop":
        return rng.choice([isa.nop(), 0x0003 | (rng.randrange(16) << 4), 0x000F])
    return rng.randrange(0xD000, 0x10000)      # reserved opcodes


def random_image(rng):
    n = rng.randint(12, 56)                    # main program length
    sub_at = rng.randint(n + 2, 230)
    sub_len = rng.randint(1, 8)

    def target(pc):
        if rng.random() < 0.8:
            return rng.randint(pc + 1, n)      # forward, up to the HALT
        return rng.randint(0, n)               # anywhere: may loop

    image = [isa.jmp(a) for a in range(256)]
    for i, port in enumerate((isa.POUT, isa.UIO_OUT, isa.UIO_DIR)):
        reg = rng.randrange(8)
        image[2 * i] = isa.ldi(reg, rng.randrange(1, 256))
        image[2 * i + 1] = isa.out(port, reg)
    for pc in range(6, n):
        kind = rng.choices(["straight", "skipb", "djnz", "jmp", "br", "br_reserved", "call", "halt"],
                           [60, 8, 8, 4, 8, 2, 4, 1])[0]
        if kind == "straight":
            word = _straight(rng)
        elif kind == "skipb":
            word = isa.skipb(_port(rng), rng.randrange(8), rng.randrange(2))
        elif kind == "djnz":
            word = isa.djnz(rng.randrange(8), rng.randint(0, pc) if rng.random() < 0.6 else target(pc))
        elif kind == "jmp":
            word = isa.jmp(target(pc))
        elif kind == "br":
            word = rng.choice([isa.bz, isa.bnz, isa.bc])(target(pc))
        elif kind == "br_reserved":            # condition 3 never jumps
            word = (0xB << 12) | (3 << 10) | target(pc)
        elif kind == "call":
            word = isa.call(sub_at)
        else:
            word = isa.halt()
        image[pc] = _noise(rng, word)

    image[n] = _noise(rng, isa.halt())
    for i in range(sub_len):
        image[sub_at + i] = _noise(rng, _straight(rng))
    image[sub_at + sub_len] = _noise(rng, isa.ret())
    return image
