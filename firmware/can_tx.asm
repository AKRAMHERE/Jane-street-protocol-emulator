; CAN 2.0 transmitter, in software: NRZ bits, bit stuffing and the 15-bit CRC, all done while the
; bits go out. One bit slot is CAN_TBIT cycles (120 at 60 MHz = 500 kbit/s; any value from 36 to
; 290 works, so up to 1 Mbit/s at 60 cycles). A frame is sent by calling can_tx_bits a few times;
; the frame layout (standard or extended ID, data or remote frame) is only a matter of which bits
; the caller hands over, so nothing here knows what a "CAN frame" is except the CRC, the stuffing
; and the closing recessive bits.
;
; The caller defines before including this file:
;     .equ CAN_BIT,  0            ; POUT bit for TXD. High = recessive (1), low = dominant (0)
;     .equ CAN_TBIT, 120          ; cycles per bit
; At reset every pin is low, which on a CAN bus is dominant: set the pin high (setb POUT, CAN_BIT)
; as the first instruction of the program.
;
; Calls, in this order (tools/cangen.py writes them for any frame):
;         setb POUT, CAN_BIT      ; recessive, and wait for the bus to be idle
;         call can_tx_init        ; clears the CRC and the stuffing history
;         ldi  r0, bits           ; up to 8 bits, first bit in bit 7
;         ldi  r4, n              ; how many of them (1 to 8)
;         call can_tx_bits        ; sends them; this is where SOF .. the data field go out
;         ...                     ; (more calls for the rest of the header and for each data byte)
;         mov  r0, r2             ; the CRC: the top 8 of its 15 bits ...
;         ldi  r4, 8
;         call can_tx_bits
;         mov  r0, r2             ; ... then the other 7
;         ldi  r4, 7
;         call can_tx_bits
;         call can_tx_end         ; CRC delimiter, ACK slot, ACK delimiter, EOF and 3 bits of
;                                 ; intermission, all recessive, then returns
;
; THE TIMING CONTRACT. Every bit slot is exactly CAN_TBIT cycles and the pin changes at slot
; start + 3. A call returns so that the next slot starts exactly on time IF the caller's code
; between "call can_tx_bits" returning and the next "call can_tx_bits" is two one-cycle
; instructions (the ldi/mov pair above) and the call itself. can_tx_end has to follow the last
; can_tx_bits directly. Stuff bits are whole slots of their own and are put in here.
;
; Registers: all eight are used. r1:r2 = the CRC register (r2 = high byte; the 15 CRC bits sit in
; bits 15..1 of the pair, bit 0 is always 0, so the top bit is r2 bit 7), r6 = the last five bits
; sent, r0 = bits left to send, r4 = how many, r3, r5, r7 = scratch.
;
; Where the time goes in a slot (S = first cycle of the slot): 0..4 pick the bit and drive the pin
; (at S+2, so it shows from S+3), 5..21 CRC step, 22..28 stuffing check, then waiting. That is
; 29 cycles of work, so the slot time cannot be less than 36. A stuff bit takes a second whole
; slot: pin at S'+2, history update, then the same tail.
;
; The CRC is CRC-15/CAN, polynomial 0x4599, start value 0, MSB first, over the unstuffed bits from
; SOF to the end of the data field. The bits go through "feedback = bit xor top; shift left; xor
; the polynomial if feedback". Left-aligned in 16 bits the polynomial is 0x4599 << 1 = 0x8B32.
; Sending the CRC register's own bits through the same routine makes the feedback 0 on every step
; (the bit being sent IS the top bit), so the register just shifts out and ends at 0.

        .equ CAN_POLY_HI, 0x8B
        .equ CAN_POLY_LO, 0x32

can_tx_init:    ldi  r1, 0                      ; CRC = 0
                ldi  r2, 0
                ldi  r6, 0x15                   ; history 10101: the idle bus never makes a run of 5
                ret

can_tx_bits:                                    ; call lands here at S+0
can_bit:        shl  r0                         ; S+0    C = the bit to send
                bc   can_b1                     ; S+1
                clrb POUT, CAN_BIT              ; S+2    dominant: pin low from S+3
                ldi  r7, 0                      ; S+3    r7 = the bit
                jmp  can_crc                    ; S+4
can_b1:         setb POUT, CAN_BIT              ; S+2    recessive: pin high from S+3
                ldi  r7, 1                      ; S+3
                jmp  can_crc                    ; S+4

; --- CRC step: r3 = feedback = top bit xor bit; masks for the polynomial in r3 (high) and r5 (low)
can_crc:        mov  r3, r2                     ; S+5
                shl  r3                         ; S+6    C = the top bit of the CRC
                bc   can_t1                     ; S+7
                ldi  r3, 0                      ; S+8
                jmp  can_f                      ; S+9
can_t1:         ldi  r3, 1                      ; S+8
                nop                             ; S+9
can_f:          xor  r3, r7                     ; S+10   r3 = feedback, Z = (feedback == 0)
                bz   can_nf                     ; S+11
                ldi  r3, CAN_POLY_HI            ; S+12
                ldi  r5, CAN_POLY_LO            ; S+13
                jmp  can_sh                     ; S+14
can_nf:         ldi  r3, 0                      ; S+12
                ldi  r5, 0                      ; S+13
                nop                             ; S+14
can_sh:         shl  r2                         ; S+15   16-bit shift left, in two halves
                shl  r1                         ; S+16   C = the bit that moves up into r2
                xor  r2, r3                     ; S+17   the polynomial, or 0 (xor leaves C alone)
                xor  r1, r5                     ; S+18
                bc   can_ci                     ; S+19
                nop                             ; S+20
                jmp  can_h                      ; S+21
can_ci:         ldi  r3, 1                      ; S+20   carry into bit 0 of r2 (it is 0 after the shift)
                xor  r2, r3                     ; S+21

; --- stuffing check: history = last five bits; five equal bits in a row need a complement bit
can_h:          shl  r6                         ; S+22
                or   r6, r7                     ; S+23
                ldi  r3, 0x1F                   ; S+24
                and  r6, r3                     ; S+25   keep five bits, Z = all five were 0
                bz   can_za                     ; S+26
                cmp  r6, r3                     ; S+27   Z = all five were 1
                bz   can_stuff                  ; S+28
                wait CAN_TBIT-35                ; S+29 .. S+TBIT-7
                jmp  can_tail                   ; S+TBIT-6
can_za:         nop                             ; S+27
                jmp  can_stuff                  ; S+28   (can_stuff at S+29 on both ways in)

; --- a stuff bit: a whole slot, S' = S + CAN_TBIT. It is the complement of the bit just sent.
can_stuff:      ldi  r3, 1                      ; S+29
                xor  r7, r3                     ; S+30   r7 = the stuff bit
                wait CAN_TBIT-31                ; S+31 .. S+TBIT-1
                or   r7, r7                     ; S'+0
                bz   can_sz                     ; S'+1
                setb POUT, CAN_BIT              ; S'+2
                jmp  can_sh2                    ; S'+3
can_sz:         clrb POUT, CAN_BIT              ; S'+2
                nop                             ; S'+3
can_sh2:        shl  r6                         ; S'+4   the stuff bit is part of the next run
                or   r6, r7                     ; S'+5
                ldi  r3, 0x1F                   ; S'+6
                and  r6, r3                     ; S'+7
                wait CAN_TBIT-13                ; S'+8 .. S'+TBIT-6

; --- end of a slot (data bit or its stuff bit): next bit of this call, or return
can_tail:       djnz r4, can_cont               ; S+TBIT-5
                ret                             ; S+TBIT-4   the caller's 3 instructions follow
can_cont:       wait 3                          ; S+TBIT-4 .. S+TBIT-2
                jmp  can_bit                    ; S+TBIT-1   next slot starts at S+TBIT

; End of the frame, called right after the last can_tx_bits returned. Puts the line high exactly
; where the next slot would have changed it, then holds it there for 13 bit times (CRC delimiter,
; ACK slot, ACK delimiter, 7 EOF, 3 intermission bits). The ACK slot is not read: this is a
; transmitter on its own bus.
can_tx_end:     wait 4                          ; first cycle here is S+TBIT-2
                setb POUT, CAN_BIT              ; S'+2
                ldi  r4, 13                     ; S'+3
can_idle:       wait CAN_TBIT-1
                djnz r4, can_idle
                ret
