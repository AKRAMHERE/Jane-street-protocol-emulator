![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Protocol emulator: a tiny exact-cycle CPU for bit-banged protocols

A small reprogrammable ASIC for Jane Street's protocol emulator competition, built with Tiny Tapeout on the IHP SG13CMOS5L process (8x4 tiles, 60 MHz).

The chip is a 16-bit CPU whose only job is to move pins at exactly the right clock cycle. The program is loaded over three input pins after power-up, so one chip can speak UART, SPI, I2C, USB low speed, CAN and others depending on the firmware it is given. The protocols live in the program, not in the silicon.

![Pin waveforms of UART, SPI, I2C, CAN, USB low speed, Manchester and WS2812, all produced by the same chip with different firmware](docs/img/waveforms.png)

One chip, seven protocols. These are the pins of the Verilog top module in RTL simulation (Icarus Verilog): each program in `examples/` is loaded over the three boot pins, and every pin is sampled once per clock. SPI, I2C and USB have a model of the other device on the wire. This is simulation, not a measurement on silicon.

![Clock, program counter, instruction and output pin for 18 clock cycles: every instruction takes one cycle and the pin changes one cycle after each out instruction](docs/img/rtl_closeup.png)

To redraw both pictures:

```
cd test && make -B COCOTB_TEST_MODULES=record_waves && cd ..
python3 tools/plot_waveforms.py
```

- Full description, pinout, loader and cycle budgets: [docs/info.md](docs/info.md)
- Instruction set reference: [docs/isa.md](docs/isa.md)
- USB low speed in firmware: [docs/usb.md](docs/usb.md)
- Manchester and WS2812 in firmware: [docs/manchester_ws2812.md](docs/manchester_ws2812.md)
- CAN in firmware: [docs/can.md](docs/can.md)
- Independent cross-checks of every protocol: [docs/crosscheck.md](docs/crosscheck.md)

## Why exact cycles

- Every instruction takes a fixed number of clock cycles (`WAIT n` takes n).
- There are no interrupts, no caches and one thread, so the cycle count of any path is the sum of its instructions.
- A pin write is one instruction and a pin read is one instruction. Inputs pass through two flip-flops, so a read is always exactly 2 cycles behind the pin.

At 60 MHz that gives 521 cycles per UART bit at 115200 baud, 150 per I2C bit at 400 kHz, 120 per CAN bit at 500 kbit/s, 60 per SPI bit at 1 MHz and 40 per USB low-speed bit.

## What is in the CPU

- 16-bit instructions, 25 of them, 8 registers of 8 bits, an 8-bit program counter, flags Z and C, a 4-entry return stack.
- 256 words of program memory made of flip-flops, filled by a 3-pin serial loader (`ui[5]` clock, `ui[6]` data, `ui[7]` enable).
- Five pin ports: `PIN_IN` (ui[7:0]), `UIO_IN`, `POUT` (uo[7:0]), `UIO_OUT` and `UIO_DIR`.

## Firmware and examples

| Protocol | File |
|---|---|
| UART TX and RX | `firmware/uart_tx.asm`, `firmware/uart_rx.asm` |
| SPI master, mode 0 | `firmware/spi.asm` |
| I2C master with clock stretching | `firmware/i2c.asm` |
| USB low-speed transmitter and receiver | `firmware/usb_tx.asm`, `firmware/usb_rx.asm` |
| Manchester transmitter (IEEE 802.3 polarity, most significant bit first) | `firmware/manchester_tx.asm` |
| WS2812 LED transmitter | `firmware/ws2812.asm` |
| CAN 2.0 transmitter: bit stuffing and CRC-15 while sending | `firmware/can_tx.asm` |
| CRC-5, CRC-16 (LSB first) and CRC-8 (MSB first), constant time | `firmware/crc8r.asm`, `firmware/crc16r.asm`, `firmware/crc8m.asm` |

Complete programs in `examples/`: `blink`, `uart_hello`, `uart_echo`, `spi_read_id`, `i2c_eeprom`, `crc_demo`, `usb_get_descriptor`, `manchester_hello`, `manchester_fast_probe`, `ws2812_strip`, `can_frame`.

## Try it

```
python3 tools/asm.py examples/uart_hello.asm
python3 tools/boot.py examples/uart_hello.asm --wave wave.txt --period 8
```

`asm.py` assembles a program. `boot.py` turns it into the pin waveform (`boot_clk boot_data boot_en`, one line per clock cycle) that loads it into the chip. Drive `ui[5]`, `ui[6]` and `ui[7]` with that waveform, then hold `ui[7]` low and the program runs. For `uart_hello.asm`, `uo[0]` sends "Hello" and a newline at 115200 baud when the clock is 60 MHz.

`tools/` also has a disassembler (`disasm.py`), a cycle-accurate instruction-set simulator (`sim.py`) and decoders for the UART, SPI, I2C and USB waveforms, used by the tests.

## Hardware results

Run on the main branch with the LibreLane flow, 60 MHz (16.6 ns) clock, all three corners:

These numbers are from the build before the input flip-flops were added and will be replaced by the next build.

| Corner | Worst setup slack | Worst hold slack |
|---|---|---|
| Slow (1.08 V, 125 C) | +3.40 ns | +0.64 ns |
| Typical (1.20 V, 25 C) | +8.21 ns | +0.30 ns |
| Fast (1.32 V, -40 C) | +10.81 ns | +0.11 ns |

No setup or hold violations, no DRC, LVS or antenna errors, and the Tiny Tapeout precheck passes. How timing was closed (and why `src/pnr.sdc` and `src/signoff.sdc` differ) is in [docs/info.md](docs/info.md).

## Verification

- `test/` holds cocotb and Icarus Verilog tests: the top module over the real pins, the CPU against an instruction-set model, the loader, and each protocol's firmware decoded back from the output pins (UART TX and RX, SPI, I2C, USB, CRC, Manchester, WS2812, CAN).
- `tools/test_*.py` check the assembler, simulator, loader tool and protocol decoders.
- The same top-level tests run in CI on the placed-and-routed gate-level netlist (`gl_test`). The gate-level run starts every flip-flop at a random 0 or 1, as real silicon does, because the simulator would otherwise start them all unknown (`test/glinit.py`).

Run the top-level test with `make -B` in `test/`.

## Resources

- [Tiny Tapeout FAQ](https://tinytapeout.com/faq/)
- [Build your design locally](https://www.tinytapeout.com/guides/local-hardening/)
- [Enabling GitHub Pages](https://tinytapeout.com/faq/#my-github-action-is-failing-on-the-pages-part)
