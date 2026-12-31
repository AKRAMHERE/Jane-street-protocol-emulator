"""Writes the assembly calls that send a CAN frame with firmware/can_tx.asm, so that frames do not
have to be split into 8-bit pieces by hand.

    python3 tools/cangen.py 0x123 DE AD BE EF            # standard frame, hex data bytes
    python3 tools/cangen.py 0x1ABCDE12 01 02 --extended
    python3 tools/cangen.py 0x555 --remote --dlc 3       # remote frame (no data field)

Prints the calls for one frame (from "call can_tx_init" to "call can_tx_end"). The frame's bits
up to the end of the data field are cut into pieces of 8; the CRC is not computed here, the
firmware computes it while sending (the two "mov r0, r2" calls hand it to the wire).
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import candec


def frame_calls(ident, data=b"", extended=False, rtr=False, dlc=None):
    bits = candec.header_and_data(ident, data, extended, rtr, dlc)
    lines = ["        call can_tx_init"]
    for i in range(0, len(bits), 8):
        chunk = bits[i:i + 8]
        value = candec.bits_int(chunk) << (8 - len(chunk))
        lines += [f"        ldi  r0, {value:#04x}", f"        ldi  r4, {len(chunk)}", "        call can_tx_bits"]
    lines += ["        mov  r0, r2", "        ldi  r4, 8", "        call can_tx_bits",
              "        mov  r0, r2", "        ldi  r4, 7", "        call can_tx_bits",
              "        call can_tx_end"]
    return lines


def program(frames, tbit=120, bit=0, gap=100):
    """A whole program that sends each frame in the list of dicts (ident, data, extended, rtr, dlc)."""
    lines = [f"        .equ CAN_BIT, {bit}", f"        .equ CAN_TBIT, {tbit}",
             "        setb POUT, CAN_BIT", f"        wait {gap}"]
    for frame in frames:
        lines += frame_calls(**frame)
    lines += ["        halt", '        .include "../firmware/can_tx.asm"']
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ident", help="identifier (decimal or 0x...)")
    ap.add_argument("data", nargs="*", help="data bytes in hex")
    ap.add_argument("--extended", action="store_true", help="29-bit identifier")
    ap.add_argument("--remote", action="store_true", help="remote frame (RTR), no data")
    ap.add_argument("--dlc", type=int, help="data length code (default: number of data bytes)")
    args = ap.parse_args(argv)
    ident = int(args.ident, 0)
    data = bytes(int(b, 16) for b in args.data)
    if len(data) > 8:
        ap.error("at most 8 data bytes")
    print("\n".join(frame_calls(ident, data, args.extended, args.remote, args.dlc)))


if __name__ == "__main__":
    main()
