; Write 3 bytes to a 24C02-style I2C EEPROM (7-bit address 0x50) and read them back, at
; 400 kHz. Needs pull-up resistors on both lines (4.7 k is a good start).
;   SDA uio[0]   SCL uio[1]
; At the end r4 = 0 if every byte was acknowledged, and r5, r6, r7 hold the bytes read.

        .equ I2C_SDA, 0
        .equ I2C_SCL, 1
        .equ I2C_SU,  26
        .equ I2C_WH,  40
        .equ I2C_WL,  77

        call i2c_init
        call i2c_start              ; write: memory address 0, then DE AD BE
        ldi  r0, 0xA0               ; device address 0x50, write
        call i2c_wbyte
        mov  r4, r0                 ; collect the answers: 0 = ACK
        ldi  r0, 0x00
        call i2c_wbyte
        or   r4, r0
        ldi  r0, 0xDE
        call i2c_wbyte
        or   r4, r0
        ldi  r0, 0xAD
        call i2c_wbyte
        or   r4, r0
        ldi  r0, 0xBE
        call i2c_wbyte
        or   r4, r0
        call i2c_stop

        call i2c_start              ; read back: point at address 0 ...
        ldi  r0, 0xA0
        call i2c_wbyte
        or   r4, r0
        ldi  r0, 0x00
        call i2c_wbyte
        or   r4, r0
        call i2c_start              ; ... repeated START, now in read mode
        ldi  r0, 0xA1               ; device address 0x50, read
        call i2c_wbyte
        or   r4, r0
        ldi  r1, 0                  ; ACK: more bytes follow
        call i2c_rbyte
        mov  r5, r0
        ldi  r1, 0
        call i2c_rbyte
        mov  r6, r0
        ldi  r1, 1                  ; NACK: this is the last byte
        call i2c_rbyte
        mov  r7, r0
        call i2c_stop
        halt

        .include "../firmware/i2c.asm"
