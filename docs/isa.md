# Instruction set reference (ISA v0)

This page is the reference for the CPU's instruction set. The encodings come from `tools/isa.py`, the behaviour from `src/cpu.v` and `src/io_ports.v`, and the cycle counts from the instruction-level simulator `tools/sim.py`. That simulator is checked against the RTL cycle for cycle by `test/test_diff.py`.

## Programmer's model

| Item | Value |
|---|---|
| Instruction width | 16 bits, one word per instruction |
| Registers | R0 to R7, 8 bits each. All are 0 after reset |
| Program counter | 8 bits, starts at 0 |
| Program memory | 256 words of flip-flops, loaded over three pins (see `docs/info.md`) |
| Flags | Z (zero) and C (carry or borrow), both 0 after reset |
| Return stack | 4 entries. Not cleared by reset. Nesting deeper than 4 calls overwrites the oldest return address, and RET with nothing to return to is undefined |
| Threads, interrupts, caches | None |

## Timing rules

These rules are what make every program's cycle count a sum.

- Every instruction takes 1 clock cycle, except WAIT.
- `WAIT n` takes exactly n cycles in total. `WAIT 0` and `WAIT 1` both take 1.
- A skip (`SKIPB`) that skips makes the pair cost 1 cycle, because the skipped instruction does not run. A skip that does not skip costs 1 cycle, and the next instruction then costs its own cycles.
- Taken and not-taken branches cost the same: 1 cycle. `DJNZ`, `JMP`, `CALL` and `RET` also cost 1.
- An `OUT`, `SETB` or `CLRB` that runs in cycle k shows on the pins from cycle k+1. Two such instructions in consecutive cycles give a pulse exactly 1 cycle wide.
- Input pins pass through two flip-flops, so an instruction that reads `PIN_IN` or `UIO_IN` in cycle k gets the pins as they were in cycle k-2. A program that only reads pins does not notice, because every read is late by the same amount. It matters when a program changes a pin and then reads the answer: an `OUT` in cycle k can be seen by a read in cycle k+3 at the earliest.

## Ports

The port number is a 5-bit field in `IN`, `OUT`, `SETB`, `CLRB` and `SKIPB`.

| Port | Name | Access | Pins |
|---|---|---|---|
| 0 | `PIN_IN` | read | ui[7:0] |
| 1 | `UIO_IN` | read | uio[7:0] as inputs |
| 2 | `POUT` | read and write | uo[7:0] |
| 3 | `UIO_OUT` | read and write | uio[7:0] output value |
| 4 | `UIO_DIR` | read and write | uio direction, 1 = output |
| 5 to 31 | - | reserved | read as 0, writes ignored |

All port registers are 0 after reset, so every output is low and every uio pin is an input. Writes to ports 0 and 1 are ignored. `SETB` and `CLRB` read the port, change one bit and write it back, so they only have an effect on ports 2 to 4.

## Instructions

25 instructions. Registers are written `rd` (destination) and `rs` (source). Z and C are changed only where the table says so.

| Mnemonic | Operation | Flags | Cycles |
|---|---|---|---|
| `nop` | nothing | - | 1 |
| `halt` | stop. The PC stays where it is | - | 1 |
| `ret` | PC = top of return stack, pop | - | 1 |
| `ldi rd, imm8` | rd = imm8 | - | 1 |
| `mov rd, rs` | rd = rs | - | 1 |
| `add rd, rs` | rd = rd + rs | Z, C = carry out | 1 |
| `sub rd, rs` | rd = rd - rs | Z, C = borrow (1 if rd < rs) | 1 |
| `cmp rd, rs` | like `sub`, result discarded | Z, C as `sub` | 1 |
| `and rd, rs` | rd = rd AND rs | Z | 1 |
| `or rd, rs` | rd = rd OR rs | Z | 1 |
| `xor rd, rs` | rd = rd XOR rs | Z | 1 |
| `shl rd` | rd = rd << 1, bit 0 gets 0 | C = old bit 7 | 1 |
| `shr rd` | rd = rd >> 1, bit 7 gets 0 | C = old bit 0 | 1 |
| `in rd, port` | rd = port | - | 1 |
| `out port, rs` | port = rs | - | 1 |
| `setb port, bit` | set one bit of a port | - | 1 |
| `clrb port, bit` | clear one bit of a port | - | 1 |
| `skipb port, bit, level` | skip the next instruction if the bit equals level (0 or 1) | - | 1 |
| `wait n` | do nothing for n cycles (n = 0 to 255) | - | n (min 1) |
| `djnz rd, addr` | rd = rd - 1, jump if the new rd is not 0 | - | 1 |
| `jmp addr` | PC = addr | - | 1 |
| `bz addr` | jump if Z = 1 | - | 1 |
| `bnz addr` | jump if Z = 0 | - | 1 |
| `bc addr` | jump if C = 1 | - | 1 |
| `call addr` | push PC + 1, PC = addr | - | 1 |

Details that matter when counting cycles:

- `djnz` with rd = 0 on entry wraps to 255, so the loop runs 256 times. `djnz` changes no flags.
- `mov`, `ldi` and `in` leave Z and C alone. `shl` and `shr` change C only, not Z.
- After `cmp rd, rs`: `bz` jumps if rd = rs, and `bc` jumps if rd < rs (unsigned).
- Addresses are absolute and 8 bits wide, 0 to 255.

## Reserved encodings

These are defined to be harmless, so firmware written today stays valid:

- Opcodes 0xD, 0xE and 0xF act as `nop`.
- ALU function 7 acts as `nop`.
- The system opcode (0x0) with a minor code other than 1 (`ret`) or 2 (`halt`) acts as `nop`.
- Branch condition 3 never jumps.

## Encoding

Bits are numbered 15 (left) to 0. The opcode is bits [15:12].

| Opcode | Mnemonic | Bits [11:0] |
|---|---|---|
| 0x0 | `nop`, `ret`, `halt` | minor code in bits [3:0]: 0 nop, 1 ret, 2 halt. The rest is 0 |
| 0x1 | `ldi` | rd [11:9], imm8 [7:0] |
| 0x2 | ALU | rd [11:9], rs [8:6], function [5:3] |
| 0x3 | `shl`, `shr` | rd [11:9], bit 0 = 0 for shl, 1 for shr |
| 0x4 | `in` | rd [11:9], port [4:0] |
| 0x5 | `out` | rs [11:9], port [4:0] |
| 0x6 | `setb`, `clrb` | bit 11 = 1 for setb, 0 for clrb. Bit number [10:8], port [4:0] |
| 0x7 | `skipb` | level [11], bit number [10:8], port [4:0] |
| 0x8 | `wait` | n [7:0] |
| 0x9 | `djnz` | rd [11:9], address [7:0] |
| 0xA | `jmp` | address [7:0] |
| 0xB | `bz`, `bnz`, `bc` | condition [11:10]: 0 bz, 1 bnz, 2 bc. Address [7:0] |
| 0xC | `call` | address [7:0] |
| 0xD to 0xF | reserved | acts as nop |

ALU function codes (bits [5:3]): 0 `add`, 1 `sub`, 2 `and`, 3 `or`, 4 `xor`, 5 `cmp`, 6 `mov`, 7 reserved.

Examples (hexadecimal words):

| Instruction | Word |
|---|---|
| `ldi r3, 0x5A` | 165A |
| `add r1, r2` | 2280 |
| `sub r1, r2` | 2288 |
| `cmp r4, r5` | 2968 |
| `mov r0, r7` | 21F0 |
| `shr r2` | 3401 |
| `in r1, PIN_IN` | 4200 |
| `out POUT, r6` | 5C02 |
| `setb POUT, 3` | 6B02 |
| `clrb POUT, 3` | 6302 |
| `skipb PIN_IN, 0, 1` | 7800 |
| `wait 40` | 8028 |
| `djnz r1, 0x10` | 9210 |
| `jmp 0x20` | A020 |
| `bnz 0x20` | B420 |
| `call 0x30` | C030 |

## Assembler

`tools/asm.py` turns assembly into these words. It accepts `;` comments, labels, `.equ NAME, value`, `.org addr`, `.include "file.asm"`, numbers as decimal, `0x` or `0b`, and sums such as `NAME+3`. The port names `PIN_IN`, `UIO_IN`, `POUT`, `UIO_OUT` and `UIO_DIR` are built in. Run `python3 tools/asm.py prog.asm` for a listing, or add `-o prog.hex` to write the words.

To check a program's cycle count without hardware, run `python3 tools/sim.py prog.asm --pins`. It prints every pin change with its cycle number.

## Cycle-counting example

A loop that makes a pin high for 40 cycles, then low for 40 cycles:

```
loop:   setb  POUT, 0      ; 1 cycle, pin high from the next cycle
        wait  39           ; 39 cycles
        clrb  POUT, 0      ; 1 cycle, pin low from the next cycle
        wait  38           ; 38 cycles
        jmp   loop         ; 1 cycle
```

High time: `wait 39` + the `clrb` cycle = 40. Low time: `wait 38` + `jmp` + `setb` + the `clrb` cycle = 40 cycles. The whole loop is 1 + 39 + 1 + 38 + 1 = 80 cycles. Running `python3 tools/sim.py` on it with `--pins` shows the pin rising at cycles 1, 81, 161 and falling at 41, 121, 201. Writing the budget out like this is how every protocol routine in `firmware/` was timed.
