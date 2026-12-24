"""Writes assembly for USB low-speed packets. The packets are constants, so the CRCs are worked out
here, when the program is written, and the firmware only has to send bytes.

    python tools/usbgen.py SETUP 5 3          token  (name, address, endpoint)
    python tools/usbgen.py DATA0 80 06 00 01 00 00 40 00
    python tools/usbgen.py ACK
"""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))
import usbdec


def tx_asm(packet, comment=None):
    """Assembly that sends one packet (the bytes after SYNC) with the usb_tx.asm engine."""
    lines = []
    if comment:
        lines.append(f"        ; {comment}")
    lines.append("        call usb_tx_start")
    for b in packet:
        lines.append(f"        ldi  r0, {b:#04x}")
        lines.append("        call usb_tx_byte")
    lines.append("        call usb_tx_end")
    return "\n".join(lines)


def main(argv):
    name = argv[1]
    nums = [int(a, 0) if a.lower().startswith("0x") else int(a, 16) if name in usbdec.DATAS else int(a)
            for a in argv[2:]]
    if name in usbdec.DATAS:
        p = usbdec.data_bytes(name, bytes(nums))
    elif name in usbdec.TOKENS:
        p = usbdec.token_bytes(name, nums[0], nums[1])
    else:
        p = usbdec.handshake_bytes(name)
    print(tx_asm(p, f"{name} {' '.join(argv[2:])}  ->  {p.hex()}"))


if __name__ == "__main__":
    main(sys.argv)
