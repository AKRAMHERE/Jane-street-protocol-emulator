; Reflected (least significant bit first) CRC of up to 8 bits wide, 1 to 8 data bits per call.
; Covers USB CRC-5 (token packets, 11 bits = one call of 8 bits and one of 3), Dallas/Maxim
; CRC-8 (poly 0x8C) and any other CRC of 8 bits or less that is sent LSB first.
;
; Call:    r1 = CRC register (load the reflected start value before the first call)
;          r0 = data bits, first-sent bit in bit 0; bits above the count MUST be 0
;          r2 = number of data bits, 1 to 8   (0 would loop 256 times)
;          call crc8r_bits
; Returns: r1 = new CRC register. This is the register as the wire sees it: the finished
;          CRC is r1 xor the algorithm's final-xor value (USB CRC-5: r1 xor 0x1F).
; Uses:    r2 (0 on return), r3 (the poly). r0 is unchanged. r4 to r7 are untouched.
;
; The caller must define the REFLECTED polynomial before including this file:
;     .equ CRC8R_POLY, 0x14       ; USB CRC-5: x^5 + x^2 + 1 = 0x05, reflected in 5 bits = 0x14
; Common values: USB CRC-5 = 0x14 (start 0x1F, final xor 0x1F); Maxim CRC-8 = 0x8C (start 0x00).
;
; Timing: every bit takes 4 cycles whatever the data is, so the call takes 4 + 4 x bits cycles
; (8 bits: 36, 3 bits: 16), counting the CALL and RET, and the time does not depend on the data.

crc8r_bits:     xor  r1, r0                     ; fold the data bits into the register
                ldi  r3, CRC8R_POLY
crc8r_loop:     shr  r1                         ; C = bit that falls off the end
                bc   crc8r_xor
                jmp  crc8r_next                 ; same time as the path through crc8r_xor
crc8r_xor:      xor  r1, r3
crc8r_next:     djnz r2, crc8r_loop
                ret
