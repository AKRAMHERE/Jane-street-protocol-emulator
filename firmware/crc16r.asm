; Reflected (least significant bit first) 16-bit CRC, one byte per call.
; Covers USB data packets (CRC-16/USB, poly 0x8005), Modbus, ARC, Kermit and any other 16-bit
; CRC that is sent LSB first. The CRC lives in two registers: r1 = low byte, r2 = high byte.
;
; Call:    r1, r2 = CRC register (load the reflected start value before the first byte)
;          r0     = data byte
;          call crc16r_byte
; Returns: r1, r2 = new CRC register. The finished CRC is this xor the algorithm's final xor
;          value (USB: xor 0xFFFF). The low byte r1 is the first byte sent on the wire.
; Uses:    r3, r4, r5 as scratch. r0 is unchanged. r6 and r7 are untouched.
;
; The caller must define the REFLECTED polynomial before including this file, as two bytes:
;     .equ CRC16R_POLY_HI, 0xA0   ; USB, Modbus, ARC: 0x8005 reflected = 0xA001
;     .equ CRC16R_POLY_LO, 0x01
; Other values: Kermit (0x1021 reflected = 0x8408) is HI 0x84, LO 0x08.
; Start values: USB 0xFFFF, Modbus 0xFFFF, ARC 0x0000, Kermit 0x0000.
;
; Timing: every bit takes the same 10 cycles whatever the data is, so the call takes
; 5 + 8 x 10 = 85 cycles, counting the CALL and RET, and the time does not depend on the
; data. USB low speed sends a byte in 320 cycles at 60 MHz, so this fits inside a byte time.
;
; How it works: one bit step is "shift the 16-bit register right by one; if the bit that fell
; off was 1, xor in the polynomial". There is no rotate-through-carry instruction, so the bit
; that moves from the high byte into the low byte is carried by hand.

crc16r_byte:    xor  r1, r0                     ; fold the byte into the low half
                ldi  r3, 8                      ; bits to go
                ldi  r5, 0x80                   ; constant: bit that enters the low byte from the high byte
crc16r_bit:     shr  r2                         ; C = bit that moves from the high byte into the low byte
                bc   crc16r_in
                shr  r1                         ; C = bit that fell off the end of the register
                jmp  crc16r_fb                  ; same time as the path through crc16r_in
crc16r_in:      shr  r1                         ; C = bit that fell off the end of the register
                or   r1, r5                     ; carry the high byte's bit into bit 7 (OR leaves C alone)
crc16r_fb:      bc   crc16r_xor
                wait 3                          ; same time as the 4 instructions of crc16r_xor
                jmp  crc16r_next
crc16r_xor:     ldi  r4, CRC16R_POLY_HI
                xor  r2, r4
                ldi  r4, CRC16R_POLY_LO
                xor  r1, r4
crc16r_next:    djnz r3, crc16r_bit
                ret
