; Two CAN frames on uo[0] at 500 kbit/s (60 MHz clock), one after the other:
;   1. standard frame, ID 0x123, data DE AD BE EF
;   2. extended frame (29-bit ID), ID 0x1ABCDE12, data 01 02
; The calls were written by "python3 tools/cangen.py"; the CRC and the stuff bits are worked out by
; firmware/can_tx.asm while the bits go out. uo[0] is TXD: high = recessive. A CAN transceiver
; (or a logic analyser with a CAN decoder) on uo[0] sees the frames; nothing answers the ACK slot.

        .equ CAN_BIT, 0
        .equ CAN_TBIT, 120          ; 120 cycles per bit = 500 kbit/s

        setb POUT, CAN_BIT          ; recessive: everything is low at reset, which would look dominant
        wait 100                    ; bus idle

        ; frame 1: standard, ID 0x123, DLC 4, data DE AD BE EF
        call can_tx_init
        ldi  r0, 0x12
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0x30
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0x9b
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0xd5
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0xb7
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0xdd
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0xe0
        ldi  r4, 3
        call can_tx_bits
        mov  r0, r2
        ldi  r4, 8
        call can_tx_bits
        mov  r0, r2
        ldi  r4, 7
        call can_tx_bits
        call can_tx_end

        ; frame 2: extended, ID 0x1ABCDE12, DLC 2, data 01 02
        call can_tx_init
        ldi  r0, 0x6a
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0xfc
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0xde
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0x12
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0x04
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0x02
        ldi  r4, 8
        call can_tx_bits
        ldi  r0, 0x04
        ldi  r4, 7
        call can_tx_bits
        mov  r0, r2
        ldi  r4, 8
        call can_tx_bits
        mov  r0, r2
        ldi  r4, 7
        call can_tx_bits
        call can_tx_end

        halt

        .include "../firmware/can_tx.asm"
