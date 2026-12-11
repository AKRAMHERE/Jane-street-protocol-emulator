<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

**Current state.** The repository currently contains the unmodified Tiny Tapeout example design (`tt_um_example` in `src/project.v`). It is combinational and does not use the clock:

- `ui[7:0]` is input A.
- `uio[7:0]` is input B. The bidirectional pins are configured as inputs only.
- `uo[7:0]` is the sum A + B, truncated to 8 bits (carry-out is discarded).
- `clk`, `rst_n` and `ena` are not used.

**Planned design (not implemented yet).** This repository is an entry for Jane Street's protocol emulator ASIC competition. The target is a small reprogrammable CPU whose instruction set is built for pin I/O (read pins, write pins, count cycles, branch), so protocols are implemented in firmware rather than fixed in hardware. Planned protocols: UART, SPI and I2C first, then low-speed USB and 10BASE-T Ethernet as stretch goals. Small hardware helpers (shift register, CRC unit, Manchester/NRZI codec) are planned for the protocols that are too fast for firmware at a 60 MHz clock. The planned architecture may change as the design is built. This file will be updated with the real architecture, instruction set and pin map.

## How to test

**Current state.** Apply two 8-bit values to `ui[7:0]` (A) and `uio[7:0]` (B). `uo[7:0]` shows (A + B) mod 256. The cocotb test in `test/` checks this behaviour.

**Planned.** Testing will use cocotb and Verilator, with assembly programs for each protocol run on the CPU and checked against protocol models. A verification write-up will be added to this repository.

## External hardware

None at the moment. The USB and Ethernet stretch goals will need external parts on a real board (for example USB pull-ups and Ethernet magnetics). They will be listed here if those goals are implemented.
