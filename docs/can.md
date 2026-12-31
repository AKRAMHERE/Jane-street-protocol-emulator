# CAN in firmware

CAN 2.0 transmit, as firmware only. No RTL was changed. The CPU was not designed with CAN in mind: the program does the bit stuffing and the 15-bit CRC while the bits go out.

| Piece | File |
|---|---|
| Transmitter | `firmware/can_tx.asm` |
| Example: a standard and an extended frame | `examples/can_frame.asm` |
| Frame to assembly calls | `tools/cangen.py` |
| Reference encoder and receiver model | `tools/candec.py` |
| Tests | `tools/test_can.py`, `test/test_can_rtl.py` |

## What it does

- Sends NRZ bits on one pin, high = recessive, one bit slot = `CAN_TBIT` cycles. 120 gives 500 kbit/s at 60 MHz. Any value from 36 (1.67 Mbit/s) to 256 works, so 1 Mbit/s is 60.
- Inserts a complement bit after five equal bits, from SOF to the end of the CRC. The stuff bit counts as the first bit of the next run, and a stuff bit follows the last CRC bit when its last five bits are equal.
- Computes CRC-15/CAN (polynomial 0x4599) over the unstuffed bits while sending them. The CRC register is two 8-bit registers, and the CRC is then sent by feeding the register's own top bits back through the same routine, where the feedback is 0 on every step.
- Closes the frame with the CRC delimiter, the ACK slot, the ACK delimiter, 7 EOF bits and 3 intermission bits, all recessive.

The frame layout is not in the firmware. The caller hands over bits, up to 8 per call, so one routine sends standard frames, extended (29-bit ID) frames and remote frames. `python3 tools/cangen.py 0x123 DE AD BE EF` writes the calls for a frame.

## Cycle budget

A bit slot has 120 cycles at 500 kbit/s. The work in a slot is 29 cycles: pick the bit and drive the pin (5), CRC step (17), stuffing check (7). The rest is waiting. A stuff bit is a whole extra slot. The pin changes at slot start + 3 on every path, data bit or stuff bit, which is what keeps the edges on the grid.

This is where the timing rule shows up again: `wait 0` takes 1 cycle. At 35 cycles per bit one wait becomes `wait 0` and the slot comes out one cycle long with no warning from the assembler. The tests check that this case is caught by the decoder.

## Verification

- The receiver model in `tools/candec.py` was written from the frame format and knows nothing about the CPU. It requires every edge after SOF to lie exactly on the bit grid, checks the stuffing, the CRC and the recessive fields, and reports the ACK slot.
- The CRC code reproduces the catalogue check value for CRC-15/CAN (0x059E for the ASCII string "123456789").
- The bits on the wire are compared one by one with an independent encoder, for the example, for random frames, for the all-zero and all-one worst cases of stuffing, for every seventh identifier from 0 to 0x7FF, and for frames whose CRC ends in a stuff bit.
- Bit rates 36, 40, 48, 60, 120, 240 and 256 cycles per bit decode exactly.
- The RTL tests run the same programs on the real CPU and compare the pin cycle for cycle with the simulator.
- 16 deliberate breaks of the firmware (wrong polynomial, no stuffing after five ones or zeros, no carry between the CRC bytes, a wait one cycle off, and others) are each caught by the simulator tests.

## What it does not do

- No receiver, no arbitration, no error frames and no bit-timing resynchronisation. It is a transmitter on an idle bus. The ACK slot is not read.
- At reset every pin is low, which on a CAN bus is dominant. The first instruction of a program must set the TXD pin high. A transceiver with TXD pulled up, or an inverted pin, would also cover the time while the program is being loaded.
- Slower than 234 kbit/s (256 cycles per bit) needs two waits where this code has one.
- All 8 registers are used while a frame is sent, and there is no data memory, so the frame's bytes are constants in the program. Each 8 bits cost 3 words of the 256-word program memory, so a program holds about four frames. A frame with 8 data bytes takes about 43 words on top of the firmware's 72.
- Tested against a model of my own written from the frame format, not against a real CAN transceiver or controller. In particular, the rule that a stuff bit follows the last CRC bit when its last five bits are equal is my reading of "stuffing runs through the last bit of the CRC sequence"; it has not been checked against a real controller.
