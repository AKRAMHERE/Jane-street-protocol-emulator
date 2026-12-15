"""Host side of the program loader (step 5.1).

Turns an assembled program into the three signals the chip's loader expects:

    BOOT_EN    ui[7]   high while loading
    BOOT_CLK   ui[5]   a bit is taken on every rising edge
    BOOT_DATA  ui[6]   the bit, most significant bit of each 16-bit word first

The program is padded to all 128 words with jump-to-self (the same filler the tests
use), because instruction memory is undefined after power-up and a program that runs
off its end must hang instead of running garbage.

Command line:
    python3 tools/boot.py examples/uart_hello.asm            # summary
    python3 tools/boot.py examples/uart_hello.asm -o out.txt # one 0/1 per line, 2048 lines
    python3 tools/boot.py examples/uart_hello.asm --wave w.txt --period 8
        # one line per clk cycle: "boot_clk boot_data boot_en", for a testbench or logic analyzer
"""

import argparse
import sys

import asm
import isa

IMEM_WORDS = 128
BOOT_CLK_BIT, BOOT_DATA_BIT, BOOT_EN_BIT = 5, 6, 7
MIN_PERIOD = 4          # boot_clk period in clk cycles; both phases must be >= 2 cycles
MIN_TAIL = 3            # boot_en stays high this many clk cycles after the last clock edge


def image(words):
    """The full 128-word memory image: the program, then jump-to-self filler."""
    if len(words) > IMEM_WORDS:
        raise ValueError(f"program has {len(words)} words, memory holds {IMEM_WORDS}")
    for i, w in enumerate(words):
        if not 0 <= w <= 0xFFFF:
            raise ValueError(f"word {i} is {w:#x}, not a 16-bit value")
    return list(words) + [isa.jmp(a) for a in range(len(words), IMEM_WORDS)]


def bits(words):
    """Every word as 16 bits, most significant first."""
    return [(w >> k) & 1 for w in words for k in range(15, -1, -1)]


def waveform(words, period=8, lead=4, tail=6, pad=True):
    """One (boot_clk, boot_data, boot_en) tuple per clk cycle for a whole load.

    Data changes while boot_clk is low. The low phase is period - period // 2 cycles
    and the high phase is period // 2 cycles, so period 4 is the fastest legal rate.
    """
    if period < MIN_PERIOD:
        raise ValueError(f"period must be at least {MIN_PERIOD} clk cycles")
    if tail < MIN_TAIL or lead < 1:
        raise ValueError(f"tail must be at least {MIN_TAIL} and lead at least 1")
    stream = bits(image(words) if pad else words)
    low, high = period - period // 2, period // 2
    wave = [(0, 0, 1)] * lead
    for b in stream:
        wave += [(0, b, 1)] * low + [(1, b, 1)] * high
    wave += [(0, 0, 1)] * tail
    wave.append((0, 0, 0))
    return wave


def decode(wave):
    """A reference loader written from the rules, to check waveform() against.

    Returns the list of words a loader would write. It shares no code with loader.v.
    """
    words, current, prev = [], [], 0
    for clk, data, en in wave:
        if not en:
            current = []
        elif clk and not prev:
            current.append(data)
            if len(current) == 16:
                if len(words) < IMEM_WORDS:
                    words.append(int("".join(map(str, current)), 2))
                current = []
        prev = clk
    return words


def pin_byte(clk, data, en, other=0):
    """ui_in byte for one cycle; `other` supplies the five pins the program uses."""
    return (other & 0x1F) | (clk << BOOT_CLK_BIT) | (data << BOOT_DATA_BIT) | (en << BOOT_EN_BIT)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Prepare a program for the chip's loader.")
    ap.add_argument("source", help="assembly file")
    ap.add_argument("-o", "--bits", help="write the bit stream, one 0 or 1 per line")
    ap.add_argument("--wave", help="write the waveform, one line per clk cycle")
    ap.add_argument("--period", type=int, default=8, help="boot_clk period in clk cycles (default 8)")
    args = ap.parse_args(argv)

    with open(args.source) as f:
        text = f.read()
    try:
        words, _ = asm.assemble(text, args.source)
        full = image(words)
        wave = waveform(words, period=args.period)
    except (asm.AsmError, ValueError) as e:
        print("\n".join(e.errors) if isinstance(e, asm.AsmError) else e, file=sys.stderr)
        return 1

    print(f"{len(words)} program words + {IMEM_WORDS - len(words)} filler = {IMEM_WORDS} words, "
          f"{IMEM_WORDS * 16} bits, {len(wave)} clk cycles at period {args.period}")
    if args.bits:
        with open(args.bits, "w") as f:
            f.write("".join(f"{b}\n" for b in bits(full)))
    if args.wave:
        with open(args.wave, "w") as f:
            f.write("".join(f"{c} {d} {e}\n" for c, d, e in wave))
    return 0


if __name__ == "__main__":
    sys.exit(main())
