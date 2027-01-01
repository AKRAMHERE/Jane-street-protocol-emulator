# Independent cross-checks

The firmware tests in `tools/` compare the firmware against decoders and models written for this project. A decoder written by the same author can share the author's misreading of a standard. These cross-checks use outside references instead, so a misreading would show up as a disagreement.

The checks were written with Claude, an AI assistant, after the firmware was finished. They do not change the firmware.

## What is used as the reference

| Reference | Used for |
|---|---|
| sigrok-cli decoders (`uart`, `spi`, `spiflash`, `i2c`, `can`, `usb_signalling`, `usb_packet`, `usb_request`, `rgb_led_ws281x`) | UART, SPI, I2C, USB, CAN and WS2812 waveforms |
| The `crccheck` Python package | CRC-16/USB, CRC-16/Modbus, CRC-8, CRC-8/Maxim, CRC-15/CAN check values |
| A bitwise CRC written from the specifications | CRC-5/USB (all 512 tokens tested) and the CAN CRC-15 |
| A CAN frame encoder written from ISO 11898-1 | bit for bit comparison, including remote frames |
| A low-speed USB device model with NRZI, bit stuffing and CRC-16 | host receive path |
| A 24C02-style I2C slave model with clock stretching | I2C master |
| A new Manchester decoder | Manchester (sigrok has none) |

The firmware runs on the instruction simulator in `tools/sim.py`. The RTL tests in `test/` already compare the RTL against that simulator, so the results below carry over to the chip.

## Run them

```
sudo apt install sigrok-cli
pip install crccheck
python3 tools/crosscheck/run_all.py
```

Run it from the repo root. It prints PASS or FAIL for each protocol and exits non-zero if any fails. Each script can also be run alone and prints what it measured.

## Results on `main` at the time of writing

| Protocol | What was found |
|---|---|
| UART TX | sigrok decodes `Hello\n`. A frame takes 5213 cycles against 5208 ideal (+0.09%). |
| UART RX | The echo example is correct for a sender baud rate from -5% to +5% off. -6% and +6% fail. |
| SPI | Mode 0, MSB first. sigrok decodes the JEDEC ID command `9F` and the reply `EF 40 18`. SCK is 1 MHz. Still correct when the flash changes MISO up to 917 ns late. |
| I2C | Write of 3 bytes, repeated start and read-back. The last byte gets a NACK. A wrong slave address is reported in r4. Clock stretching of 0, 150 and 600 cycles works. Fast-mode minimums (tLOW, tHIGH, tHD;STA, tSU;STA, tSU;STO, tBUF) are met on ideal edges. |
| USB low speed host | sigrok decodes SETUP, DATA0, IN and ACK. CRC5 is `0x02` and CRC16 is `0x94DD`. Reception was correct in 141 of 141 runs with worst-case bit stuffing, a device clock off by up to 1.5%, and 2, 4 or 7 bit times of turnaround. |
| Manchester | Polarity matches IEEE 802.3. Every edge is on the 30-cycle half-bit grid. Decodes with half bit 8 to 256 cycles. The 10 Mbit/s one-byte probe decodes. |
| WS2812 | sigrok decodes red, green and blue for three LEDs. High times 333 ns and 800 ns, reset about 303 us. |
| CAN | 45 random frames judged by sigrok and 120 frames from 40 programs (standard, extended and remote, 250 kbit/s to 1.67 Mbit/s) compared bit for bit with the spec encoder. No differences. Identifiers that need a stuff bit after the last CRC bit decode correctly. |
| CRC routines | No mismatches against the references for CRC-16/USB, CRC-16/Modbus, CRC-8 poly 0x07, CRC-8/Maxim and CRC-5/USB. |

## Do the checks fail when the firmware is wrong?

A check that cannot fail proves nothing. The checks were run against 19 deliberate breakages in a scratch copy of the repo, such as a wrong bit time, a wrong CRC polynomial, a changed stuffing count, a flipped bit order and a changed WS2812 pulse width. All 19 made a check fail.

Four small changes were not caught: a change of one cycle in a USB receiver delay, a change of 10 cycles in another USB receiver delay, and a change of one cycle in the UART bit time (0.19%). They stay inside the tolerance the design is meant to have, so they are not defects.

## What these checks do not show

- The waveforms have ideal edges. Rise times, ringing, pin loading and the real chip's I/O pad delays are not modelled.
- No check was run on real hardware, a real LED strip, a real flash chip or a real USB device.
- Only UART and USB have receivers. USB reception does not check the CRC. CAN is transmit-only with no ACK detection or arbitration. I2C is master-only. SPI is mode 0 only. Manchester and WS2812 are transmit-only.
- A model written from the same standard can still repeat a misreading that sigrok shares. Where two references exist (CAN, USB, CRC), they agree.

## Two problems that these checks missed

Both were found later, by asking what perfect waveforms hide, and both are fixed.

- **Input pins went straight into the CPU.** A pin that changes close to a clock edge could load different values into the 16 copies of the program counter. RTL simulation has no such moment, so no test could fail. Each input pin now passes through two flip-flops (`src/io_ports.v`). In the synthesized netlist the number of flip-flops that a raw input pin can reach directly went from 355 to 19: the 16 new ones and the 3 of the program loader.
- **USB reception expected D+ and D- to switch at the same instant.** With both lines low for a single cycle in each edge, 0 of 40 runs worked. The receiver now looks again 250 ns after a change. `tools/test_usb.py` and `test/test_usb_rtl.py` test edges with both lines low or high for 210 ns.

## Two corrections that came out of this

- `docs/manchester_ws2812.md` said MSB-first is the IEEE 802.3 convention. The polarity is 802.3. The bit order within a byte is not: Ethernet sends each byte least significant bit first. The document now says so, and lists an LSB-first variant as not done.
- The same document said the WS2812 example passes both datasheet generations. It meets every limit that the decoder checks. The newer datasheets disagree on the low time after a 1 bit, so that limit is not checked, and the example's 450 ns (517 ns at a byte boundary) fits neither value found. The document now says this. The low time after a 0 at a byte boundary is 983 ns against a classic maximum of 1000 ns.
