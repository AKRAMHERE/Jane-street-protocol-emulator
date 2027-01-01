; Experimental 1-Wire electrical primitives. UIO pin 0, external pull-up required.
; Drive low: UIO_OUT=0 and UIO_DIR=1. Release: UIO_DIR=0. Never drive high.
; These routines are scaffolding, not yet validated cycle-accurate protocol firmware.
.equ OW_PIN, 0
ow_release:
        ldi r0, 0
        out UIO_OUT, r0
        out UIO_DIR, r0
        ret
ow_low:
        ldi r0, 0
        out UIO_OUT, r0
        ldi r0, 1
        out UIO_DIR, r0
        ret
; R3=1 mask. R2 returns 1 if bus reads low during presence sample.
ow_reset:
        call ow_low
        ldi r1, 2
reset_wait:
        wait 255
        djnz r1, reset_wait
        call ow_release
        wait 30
        in r2, UIO_IN
        ldi r0, 1
        and r2, r0
        xor r2, r0
        ret
; R3[0] bit. One slot is nominally 70us; low width differs by bit.
ow_write_bit:
        call ow_low
        ldi r0, 1
        and r0, r3
        ldi r1, 0
        cmp r0, r1
        bnz write_one
        wait 60
        call ow_release
        ret
write_one:
        wait 6
        call ow_release
        wait 54
        ret
; R2 receives sampled line bit. R3=1 mask.
ow_read_bit:
        call ow_low
        wait 6
        call ow_release
        wait 9
        in r2, UIO_IN
        ldi r0, 1
        and r2, r0
        wait 45
        ret
; Byte routines are intentionally placeholders pending corrected bit packing.
ow_write_byte:
        ldi r4, 8
write_byte_loop:
        call ow_write_bit
        shr r3
        djnz r4, write_byte_loop
        ret
ow_read_byte:
        ldi r4, 8
        ldi r2, 0
read_byte_loop:
        call ow_read_bit
        djnz r4, read_byte_loop
        ret
