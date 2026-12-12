; Blink output pin 0 forever, with a visible delay between toggles.
; Demonstrates labels, .equ, WAIT and DJNZ.

        .equ LED_BIT, 0
        .equ DELAY_OUTER, 200

start:  setb POUT, LED_BIT
        call delay
        clrb POUT, LED_BIT
        call delay
        jmp start

; about 200 * 3 cycles per call (WAIT 2 + DJNZ 1 per pass)
delay:  ldi r0, DELAY_OUTER
again:  wait 2
        djnz r0, again
        ret
