# Manchester and WS2812 in firmware (step 5.3)

Two protocols the CPU was not designed around, written as firmware only. No RTL was changed.

| Piece | File |
|---|---|
| Manchester transmitter, IEEE 802.3 convention | `firmware/manchester_tx.asm` |
| Manchester 1 Mbit/s example | `examples/manchester_hello.asm` |
| Manchester 10 Mbit/s probe (one byte) | `examples/manchester_fast_probe.asm` |
| WS2812 LED transmitter | `firmware/ws2812.asm` |
| Three-LED example | `examples/ws2812_strip.asm` |
| Receiver models used by the tests | `tools/manchesterdec.py`, `tools/ws2812dec.py` |
| Tests | `tools/test_manchester.py`, `tools/test_ws2812.py`, `test/test_manchester_rtl.py`, `test/test_ws2812_rtl.py` |

## Manchester

A 1 is low then high and a 0 is high then low, most significant bit first (the IEEE 802.3 convention). Every bit has an edge in the middle, so a receiver can recover the clock from the signal. Every bit takes two half bits of `MAN_HALF` cycles.

- `manchester_tx` takes the byte in r0. `MAN_HALF` is set by the program that includes it, from 8 to 256 (30 gives 1 Mbit/s at 60 MHz, 8 gives 3.75 Mbit/s).
- Both paths of every bit have the same length, and the eighth bit leaves through `ret` so the call overhead is part of its timing. Calls with only an `ldi r0, x` between them are exactly continuous: every edge in a message is a whole number of half bits from the first.
- The first bit of a message should be a 0 (a `0x55` sync byte), so that the start of the message has an edge.

### 10 Mbit/s probe

`manchester_fast_probe.asm` sends one byte at 6 cycles per bit, half bit 3 cycles, which is the 10BASE-T bit rate. It writes the whole POUT register with `out`, so the signal is on uo[7] and uo[6:0] show junk while it runs. The bit loop is `out`, `shl`, `nop`, `out`, `shl`, `djnz`, which is 6 cycles with one spare slot. Simulator and RTL both decode it exactly.

What this shows and what it does not:

- One byte at 10 Mbit/s is possible in software on this CPU.
- A whole Ethernet frame is a different matter. It needs at least 72 bytes including the preamble, no gap between bytes, and a 32-bit CRC. Reloading the registers between bytes costs cycles that the bit loop does not have. At 6 cycles per bit there is one spare cycle per bit, which is far too little for a software CRC-32. The frame also does not fit in 256 words if it is written out bit by bit. This is an assessment, not a measurement, and it is the question for the Jan 8 go/no-go on Ethernet.

## WS2812

One data wire, 800 kbit/s, 24 bits per LED in the order green, red, blue. A 0 is a short high pulse and a 1 is a long high pulse, and every bit takes the same time. After the last bit the line must stay low for the reset time.

- `ws2812_byte` takes the byte in r0. `ws2812_latch` holds the line low for about 303 microseconds.
- The timing is set by four `.equ` lines in the program that includes the file: `WS_BIT`, `WS_TBIT` (whole bit), `WS_T0H` and `WS_T1H`. The example uses 75, 20 and 48 cycles, which is 1.25, 0.33 and 0.80 microseconds at 60 MHz.
- WS2812 datasheets disagree between versions. The decoder checks two limit sets, classic (0.4 us and 0.8 us, each plus or minus 150 ns, reset above 50 us) and newer (high time 220 to 380 ns for a 0, reset above 280 us). The example passes both.
- Between bytes, `ret`, `ldi`, `call` and the byte set-up add 4 cycles to the low time of the last bit. That stays inside the plus or minus 9 cycle limit, and the tests check it exactly.

## Not done

- A Manchester receiver.
- A test with a real LED strip or a real Ethernet PHY. Everything above is checked against receiver models written from the descriptions, in simulation.

## A lesson for the assembler

`wait 0` takes 1 cycle, not 0. Setting `MAN_HALF` below 8 or the WS2812 times below their limits assembles without any warning and gives a wrong waveform. The tests catch this, but the assembler could catch it at build time. That is the case for the timing contracts planned for the assembler.
