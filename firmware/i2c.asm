; I2C master: one master on the bus, 7-bit addresses, clock stretching supported.
;
; Both lines are open drain. The CPU never drives a line high: UIO_OUT stays 0 and the
; routines only switch UIO_DIR. DIR = 1 pulls the line low, DIR = 0 lets go and the
; external pull-up makes it high. SDA and SCL must have pull-up resistors.
;
; The caller must define these before including this file:
;     .equ I2C_SDA, 0          ; bit of UIO_DIR / UIO_IN used as SDA
;     .equ I2C_SCL, 1          ; bit of UIO_DIR / UIO_IN used as SCL
;     .equ I2C_SU,  ...        ; wait before SCL rises         (1 or more)
;     .equ I2C_WH,  ...        ; wait after SCL has risen      (1 or more)
;     .equ I2C_WL,  ...        ; wait after SCL has fallen     (1 or more)
; Do not write UIO_OUT bits I2C_SDA or I2C_SCL, and do not use UIO_DIR with other values
; for those two bits. Other bits of UIO_DIR and UIO_OUT are left alone.
;
; Routines (all use r0 to r3 and at most 2 levels of call):
;     i2c_init    release both lines (the START that follows waits long enough by itself:
;                 its set-up time 2*WH+3 is longer than the bus free time at all three presets)
;     i2c_start   START, or a repeated START when called in the middle of a transfer
;     i2c_stop    STOP
;     i2c_wbyte   send r0.  Returns r0 = 0 if the slave answered ACK, 1 if NACK
;                 (Z = 1 for ACK).  Address byte = (address << 1) | read bit.
;     i2c_rbyte   receive a byte into r0.  Set r1 = 0 first to answer ACK (more bytes
;                 follow) or r1 = 1 to answer NACK (this is the last byte)
; A transfer is: i2c_start, i2c_wbyte (address), data bytes, i2c_stop. If the slave
; stretches the clock the routines wait for it, with no time limit.
;
; Timing in CPU cycles (60 MHz clock). The three waits set the speed. These values meet
; the I2C specification (NXP UM10204) for the mode, on a bus whose rise time is within the
; limit for that mode (1000 ns, 300 ns and 120 ns):
;     mode             I2C_SU  I2C_WH  I2C_WL   SCL period   SCL clock
;     Standard           98     240     253        600       100 kHz
;     Fast               26      40      75        150       400 kHz
;     Fast-mode Plus     10      16      25         60       1 MHz
; Seen on the line, when the rise time of SCL is R cycles and of SDA is Rd cycles:
;     SCL low time    >= I2C_SU + I2C_WL + 3 + R
;     SCL high time   >= I2C_WH + 5                        (2 of them: the input flip-flops)
;     SCL period      >= I2C_SU + I2C_WL + I2C_WH + 9      (exact when R = 0)
;     SDA set-up      >= I2C_SU + 2 - Rd                   (SDA stable before SCL rises)
;     START set-up     = 2 * I2C_WH + 5 (after SCL rises); START hold = I2C_WH + 1
;     STOP set-up      = I2C_WH + 5
; The bus-free time between a STOP and the next START is more than SCL low time + SCL high
; time, so it is long enough in every mode. A wait is at most 255 cycles. All of this is
; checked by tools/test_i2c.py against a bus model that measures the pins cycle by cycle.

; ---- release both lines ----
i2c_init:       clrb UIO_OUT, I2C_SDA           ; the output latch stays low for ever
                clrb UIO_OUT, I2C_SCL
                clrb UIO_DIR, I2C_SDA           ; both lines float high
                clrb UIO_DIR, I2C_SCL
                ret

; ---- START or repeated START ----
i2c_start:      clrb UIO_DIR, I2C_SDA           ; SDA high (SCL may be low or high)
                wait I2C_SU
                call i2c_sclhi                  ; SCL high
                wait I2C_WH                     ; set-up time for the START (two waits: in
                wait I2C_WH                     ; Standard mode it is longer than the hold time)
                setb UIO_DIR, I2C_SDA           ; SDA falls while SCL is high: START
                wait I2C_WH                     ; hold time for the START
                setb UIO_DIR, I2C_SCL           ; SCL low
                wait I2C_WL
                ret

; ---- STOP ----
i2c_stop:       setb UIO_DIR, I2C_SDA           ; SDA low (SCL is low)
                wait I2C_SU
                call i2c_sclhi                  ; SCL high
                wait I2C_WH                     ; set-up time for the STOP
                clrb UIO_DIR, I2C_SDA           ; SDA rises while SCL is high: STOP
                wait I2C_WL                     ; bus free time
                ret

; ---- send r0, return the ACK bit in r0 ----
i2c_wbyte:      ldi  r2, 8
i2c_wbit:       shl  r0                         ; C = next bit, most significant first
                bc   i2c_w1
                setb UIO_DIR, I2C_SDA           ; 0: pull SDA low
                jmp  i2c_wset
i2c_w1:         clrb UIO_DIR, I2C_SDA           ; 1: let SDA float high
                nop                             ; both paths take the same time
i2c_wset:       wait I2C_SU                     ; SDA settles
                call i2c_sclhi                  ; SCL high: the slave reads SDA
                wait I2C_WH
                setb UIO_DIR, I2C_SCL           ; SCL low
                wait I2C_WL
                djnz r2, i2c_wbit
                clrb UIO_DIR, I2C_SDA           ; let go of SDA for the slave's answer
                wait I2C_SU
                call i2c_sclhi                  ; ninth clock
                wait I2C_WH
                ldi  r0, 1
                skipb UIO_IN, I2C_SDA, 1        ; SDA high: nobody answered
                ldi  r0, 0                      ; SDA low: ACK
                setb UIO_DIR, I2C_SCL           ; SCL low
                wait I2C_WL
                or   r0, r0                     ; Z = 1 for ACK
                ret

; ---- receive a byte into r0, answer ACK (r1 = 0) or NACK (r1 = 1) ----
i2c_rbyte:      clrb UIO_DIR, I2C_SDA           ; the slave drives SDA now
                ldi  r2, 8
                ldi  r3, 1
i2c_rbit:       wait I2C_SU                     ; same low time as when sending
                call i2c_sclhi                  ; SCL high
                wait I2C_WH
                shl  r0                         ; make room (the old r0 is shifted out)
                skipb UIO_IN, I2C_SDA, 1        ; read SDA at the end of the high time
                jmp  i2c_rnx
                or   r0, r3
i2c_rnx:        setb UIO_DIR, I2C_SCL           ; SCL low
                wait I2C_WL
                djnz r2, i2c_rbit
                or   r1, r1                     ; Z = 1 when the answer is ACK
                bnz  i2c_rnak
                setb UIO_DIR, I2C_SDA           ; ACK: pull SDA low
                jmp  i2c_rack
i2c_rnak:       clrb UIO_DIR, I2C_SDA           ; NACK: leave SDA high (already released: kept so both paths cost the same)
                nop
i2c_rack:       wait I2C_SU
                call i2c_sclhi                  ; ninth clock
                wait I2C_WH
                setb UIO_DIR, I2C_SCL           ; SCL low
                wait I2C_WL
                clrb UIO_DIR, I2C_SDA           ; give SDA back to the slave
                ret

; ---- release SCL and wait until it is really high (the slave may hold it low) ----
i2c_sclhi:      clrb UIO_DIR, I2C_SCL
i2c_stch:       skipb UIO_IN, I2C_SCL, 1        ; SCL high? then skip the jump
                jmp  i2c_stch
                ret
