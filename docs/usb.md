# USB low speed in firmware (step 6)

Low speed is 1.5 Mbit/s: exactly 40 cycles per bit at 60 MHz. Everything below is software on the
base CPU: no RTL was changed for it.

| Piece | File | Size |
|---|---|---|
| Transmitter: SYNC, NRZI, bit stuffing, EOP | `firmware/usb_tx.asm` | 35 words |
| Receiver: edge-window decoder, destuffing, bytes on POUT | `firmware/usb_rx.asm` | 43 words |
| Host demo: SETUP+DATA0 -> ACK, IN -> DATA1 -> ACK | `examples/usb_get_descriptor.asm` | 125 of 256 words in all |
| Packet writer (CRC-5 and CRC-16 worked out when the file is written) | `tools/usbgen.py` | - |

## What was measured

- TX: every edge of every packet is on the 40-cycle grid with 0 cycles of error; the end of packet is
  80 cycles of SE0 then 40 of J, then the bus is let go; only D+ and D- are ever driven.
- RX: a packet with heavy stuffing is received intact from a device whose clock is off by anything from
  -6.4 % to +4.4 % (the specification asks for +-1.5 %). It keeps in step by looking for each edge in a
  30-cycle window and re-centring on it.
- RX with real-looking edges: D+ and D- do not switch at the same moment on a cable, so both can look low (or
  high) for up to 210 ns inside a normal edge (USB 2.0 table 7-10). The receiver reads the symbol again 15
  cycles (250 ns) after it sees a change. Tested with both lines low and both lines high for up to 13 cycles
  (217 ns) in every edge, over the whole range of clock error above. An earlier version took the first such
  moment for the end of the packet and failed.
- The demo transfer takes 12,461 cycles (208 us).
- RTL matches the simulator pin for pin and cycle for cycle on the demo (device clock -1.5 %, 0, +1.5 %, and edges
  with both lines low or high for 210 ns),
  on TX of packets with and without stuffing, and on RX with the sender's clock at -1.5 %, 0, +1.5 %.

## What does not fit, and why

- **No CRC check on received data.** A CRC-16 step is 10 cycles per bit. After a 1 bit the receiver has 9
  cycles left, all in use. Narrowing the edge window from 30 to 20 cycles would free 10 more, but it halves
  the clock-error margin. The memory has room for it since it grew to 256 words, but it is not written.
  Received bytes go out on POUT as they arrive; CRC bytes are there too.
- **No CRC computing on transmit.** The packets are constants, so `usbgen.py` computes the CRCs when the
  program is written. A payload that changes at run time would need another approach.
- **No data RAM:** nothing can be kept from one byte to the next except what fits in 8 registers.
- **Full speed (12 Mbit/s) is not possible:** 5 cycles per bit.
- The return from `usb_rx` waits a fixed 101 cycles for the end of the device's EOP instead of watching the
  line.
