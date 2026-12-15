; USB low-speed CRCs, the way the USB firmware (step 6) will use the CRC routines.
;
;  1. CRC-5 of a SETUP token to address 5, endpoint 3 (11 bits: 7 address bits, 4 endpoint
;     bits, each field sent LSB first).  Result in r6, ready to be sent after the 11 bits.
;  2. CRC-16 of the 8 data bytes of a GET_DESCRIPTOR request.
;     Result: r1 = first CRC byte sent (0xDD), r2 = second (0x94).
;
; Expected at HALT:  r6 = 0x09   r1 = 0xDD   r2 = 0x94   (POUT = 0xDD, UIO_OUT = 0x94)

        .equ CRC8R_POLY,     0x14        ; USB CRC-5, reflected
        .equ CRC16R_POLY_HI, 0xA0        ; USB CRC-16, reflected 0x8005
        .equ CRC16R_POLY_LO, 0x01

        ; ---- token CRC-5: field = address | endpoint << 7, 11 bits, LSB first ----
        ldi  r1, 0x1F                    ; start value
        ldi  r0, 0x85                    ; low 8 bits of the field: address 5, endpoint bit 0 = 1
        ldi  r2, 8
        call crc8r_bits
        ldi  r0, 0x01                    ; high 3 bits of the field: endpoint bits 1 to 3 = 001
        ldi  r2, 3
        call crc8r_bits
        ldi  r0, 0x1F
        xor  r1, r0                      ; final xor
        mov  r6, r1

        ; ---- data CRC-16 over 80 06 00 01 00 00 40 00 ----
        ldi  r1, 0xFF                    ; start value 0xFFFF
        ldi  r2, 0xFF
        ldi  r0, 0x80
        call crc16r_byte
        ldi  r0, 0x06
        call crc16r_byte
        ldi  r0, 0x00
        call crc16r_byte
        ldi  r0, 0x01
        call crc16r_byte
        ldi  r0, 0x00
        call crc16r_byte
        ldi  r0, 0x00
        call crc16r_byte
        ldi  r0, 0x40
        call crc16r_byte
        ldi  r0, 0x00
        call crc16r_byte
        ldi  r0, 0xFF
        xor  r1, r0                      ; final xor 0xFFFF
        xor  r2, r0
        out  POUT, r1
        out  UIO_OUT, r2
        halt

        .include "../firmware/crc8r.asm"
        .include "../firmware/crc16r.asm"
