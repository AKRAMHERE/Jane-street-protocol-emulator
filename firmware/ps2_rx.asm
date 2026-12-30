; Experimental PS/2 receiver for the unseen-protocol challenge.
; Input: PIN_IN[0] = PS/2 clock, PIN_IN[1] = PS/2 data.
; Receives one frame: start, 8 LSB-first data bits, odd parity, stop.
; Output: POUT = byte; UIO_OUT[0] = 0 valid, 1 parity/start/stop error.
; This is deliberately polling firmware; no CPU/RTL changes.
.equ PS2_CLK, 0
.equ PS2_DATA, 1
        ldi r0, 0
        ldi r1, 8
        ldi r2, 0x80
        ldi r3, 1
        ldi r4, 0
        ldi r5, 0

; Synchronise to idle-high clock, then the first falling edge (start bit).
idle_high:
        skipb PIN_IN, PS2_CLK, 1
        jmp idle_high
start_fall:
        skipb PIN_IN, PS2_CLK, 0
        jmp start_fall
        skipb PIN_IN, PS2_DATA, 0
        jmp bad_start

data_loop:
        call next_fall
        shr r0
        skipb PIN_IN, PS2_DATA, 1
        jmp data_zero
        or r0, r2
        xor r4, r3
data_zero:
        djnz r1, data_loop

; Odd parity: XOR of all eight data bits and parity bit must be one.
        call next_fall
        skipb PIN_IN, PS2_DATA, 1
        jmp parity_zero
        xor r4, r3
parity_zero:
        cmp r4, r3
        bnz bad_parity

; Stop bit must be high.
        call next_fall
        skipb PIN_IN, PS2_DATA, 1
        jmp bad_stop
        jmp good

bad_start:
        ldi r5, 1
        jmp finish
bad_parity:
        ldi r5, 1
        jmp finish
bad_stop:
        ldi r5, 1
        jmp finish
good:
        ldi r5, 0
finish:
        out POUT, r0
        out UIO_OUT, r5
        halt

; Wait for clock high, then next falling edge. Return with data stable.
next_fall:
wait_high:
        skipb PIN_IN, PS2_CLK, 1
        jmp wait_high
wait_low:
        skipb PIN_IN, PS2_CLK, 0
        jmp wait_low
        ret
