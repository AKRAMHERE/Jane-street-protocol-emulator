; Normal (most significant bit first) 8-bit CRC, one byte per call.
; Covers the I2C/SMBus packet error check (CRC-8, poly 0x07) and any other 8-bit CRC that is
; sent MSB first.
;
; Call:    r1 = CRC register (load the start value before the first byte)
;          r0 = data byte
;          call crc8m_byte
; Returns: r1 = new CRC register (apply the algorithm's final xor, if it has one, yourself)
; Uses:    r2 (0 on return), r3 (the poly). r0 is unchanged. r4 to r7 are untouched.
;
; The caller must define the polynomial before including this file:
;     .equ CRC8M_POLY, 0x07       ; SMBus PEC: x^8 + x^2 + x + 1, top bit left out
;
; Timing: 4 cycles per bit whatever the data is, so 5 + 4 x 8 = 37 cycles per byte counting the
; CALL and RET, and the time does not depend on the data.

crc8m_byte:     xor  r1, r0                     ; fold the byte into the register
                ldi  r2, 8
                ldi  r3, CRC8M_POLY
crc8m_loop:     shl  r1                         ; C = bit that falls off the top
                bc   crc8m_xor
                jmp  crc8m_next                 ; same time as the path through crc8m_xor
crc8m_xor:      xor  r1, r3
crc8m_next:     djnz r2, crc8m_loop
                ret
