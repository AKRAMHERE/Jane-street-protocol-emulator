<!---
This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.
-->

## How it works

The chip is a very small CPU whose only job is to wiggle pins at exactly the right moments, so that firmware can speak a wire protocol (UART, SPI and so on) in software. This technique is called bit-banging. Protocols live in the program you load, not in the silicon.

What makes it suitable for protocols is that time is exact:

* Every instruction takes a fixed number of clock cycles. Most take 1. `WAIT n` takes n. A skip that skips makes the pair cost 1.
* There are no interrupts, no caches and one thread, so every path through a program has a cycle count you can work out by adding up instructions.
* Changing an output pin is one instruction (`SETB` / `CLRB`), and reading one is one instruction (`SKIPB`).

The CPU has 16-bit instructions, 8 registers of 8 bits (R0 to R7), an 8-bit program counter, a 256-word program memory made of flip-flops (read through 16 copies of the program counter, one per instruction bit, so each flop drives a small load), flags Z and C, and a 4-entry return stack. There are 25 instructions: moves, add, subtract, and, or, xor, compare, shifts, bit set and clear, bit skip, wait, loop, jump, branch, call and return. The full reference is in `docs/isa.md`.

Pin access goes through five ports: `PIN_IN` (ui[7:0]), `UIO_IN` (uio[7:0]), `POUT` (uo[7:0]), `UIO_OUT` and `UIO_DIR` (uio direction, 1 = output).

Every input pin passes through two flip-flops before the program can read it. The outside world is not in step with the clock, and a pin that changes close to a clock edge could otherwise be seen as 0 by some flip-flops and as 1 by others. `SKIPB` on such a pin decides the next value of all the program counter copies at once, so without the two flip-flops the copies could end up different. The cost is that a read returns the pins as they were 2 cycles earlier.

### Loading a program

The program memory is filled over three input pins, with no host CPU on the chip:

| Pin | Name | Meaning |
|---|---|---|
| ui[5] | BOOT_CLK | one bit is taken on every rising edge |
| ui[6] | BOOT_DATA | the bit, most significant bit of each 16-bit word first |
| ui[7] | BOOT_EN | high while loading |

While BOOT_EN is high the CPU and the output pins are held in reset, so every output is low and every uio pin is an input. Words go to addresses 0, 1, 2 and so on. The address restarts at 0 each time BOOT_EN rises. A partial word is dropped and words past the 256th are ignored. When BOOT_EN falls, the program starts at address 0. The memory is not cleared by a load, so the host pads the program to 256 words with jump-to-self (`tools/boot.py` does this). The minimum BOOT_CLK period is 4 clock cycles. A full 4,096-bit load takes 546 microseconds at 60 MHz with a period of 8 cycles.

### Cycle budgets

The clock divided by the bit rate is the number of instructions available per protocol bit. At 60 MHz:

| Protocol | Bit rate | Cycles per bit |
|---|---|---|
| UART | 115200 | 521 |
| I2C | 400 kHz | 150 |
| CAN | 500 kbit/s | 120 |
| SPI | 1 MHz | 60 |
| USB low speed | 1.5 Mbit/s | 40 |

The firmware in `firmware/` gives UART TX and RX, SPI master (mode 0), I2C master (open drain, with clock stretching), a USB low-speed transmitter and receiver (see `docs/usb.md`), a Manchester transmitter and a WS2812 LED transmitter (see `docs/manchester_ws2812.md`), a CAN 2.0 transmitter with bit stuffing and CRC-15 (see `docs/can.md`), and three CRC routines that run in constant time: a CRC of up to 8 bits sent LSB first (USB CRC-5), a 16-bit CRC sent LSB first (USB data packets), and an 8-bit CRC sent MSB first (I2C/SMBus).

### Timing and verification

The design closes timing at the full 60 MHz clock (16.6 ns) at all three process, voltage and temperature corners checked by the flow:

These numbers are from the build before the input flip-flops were added and will be replaced by the next build.

| Corner | Worst setup slack | Worst hold slack |
|---|---|---|
| Slow (1.08 V, 125 C) | +3.40 ns | +0.64 ns |
| Typical (1.20 V, 25 C) | +8.21 ns | +0.30 ns |
| Fast (1.32 V, -40 C) | +10.81 ns | +0.11 ns |

There are no setup or hold violations, no DRC or LVS errors and no antenna violations, and the Tiny Tapeout precheck passes. The place-and-route optimizer only looks at the typical corner, so `src/pnr.sdc` gives it a tighter 10 ns clock to make it work on the slow-corner critical path (the program memory read). The final check uses the real 60 MHz clock in `src/signoff.sdc`.

The cocotb tests run on the RTL and, in the Tiny Tapeout `gl_test` job, on the placed-and-routed gate-level netlist. A gate-level simulation starts every flip-flop as unknown, which real silicon never does, so the gate-level run first gives every flip-flop a random power-up value (`test/glinit.py`).

## How to test

1. Write a program in assembly (see `examples/`) and assemble it with `tools/asm.py`.
2. Turn it into pin waveforms with `tools/boot.py`, for example `python3 tools/boot.py examples/uart_hello.asm --wave wave.txt --period 8`. Each line is `boot_clk boot_data boot_en` for one clock cycle.
3. Drive ui[5], ui[6] and ui[7] with that waveform, with the other input pins quiet. Hold BOOT_EN low afterwards.
4. The program runs. For `uart_hello.asm`, uo[0] sends "Hello" and a newline at 115200 baud when the clock is 60 MHz.

The `test/` folder has a cocotb test of the top module (`test/test.py`) that does exactly this on the simulated chip. Run it with `make -B` in `test/`.

## External hardware

None is required. To use a protocol, connect the pins your program uses to the other device: for the example programs, UART RX on ui[0], UART TX on uo[0], SPI MISO on ui[1], SCK on uo[1], MOSI on uo[2] and CS on uo[3]. A microcontroller or a logic analyzer is enough to load a program and watch the output.
