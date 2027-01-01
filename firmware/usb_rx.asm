; USB low-speed receiver in software (1.5 Mbit/s = 40 cycles per bit at 60 MHz).
; Waits for the start of a packet, decodes NRZI and bit stuffing, writes every byte to POUT
; (the SYNC byte 0x80 first, then PID, data and the CRC bytes as they come) and returns after
; the end of packet. It does not check CRCs: see the notes at the end.
;
; The caller defines the pins before including this file (same names as usb_tx.asm):
;     .equ USB_MASK, 0x0C         ; (1 << DP) | (1 << DM)
;     .equ USB_J,    0x08         ; the J state: D- high, D+ low  = 1 << DM
;
; Call:    call usb_rx           ; UIO_DIR must have both USB pins as inputs
; Returns: 121 to 125 cycles after the end of packet began, just after the device let go of the bus
; Uses:    r0, r3, r4, r5, r6, r7 (r6 = USB_J on return is NOT guaranteed). r1 and r2 are untouched.
;
; How it keeps in step with a device whose clock is up to 1.5 % off:
;   There is no data RAM and a bit is only 40 cycles, so the receiver does not sample at a
;   fixed time. For every bit it LOOKS FOR AN EDGE in a window of 6 polls (5 cycles each,
;   30 cycles, centred on where the edge should be). An edge in the window is a 0 bit; the
;   next window is placed 40 cycles after THAT edge, so the clock error is thrown away at
;   every 0. No edge by the end of the window is a 1 bit and the next window follows 40
;   cycles after this one. Stuffing allows at most six 1s in a row, so the error that builds
;   up between two edges is at most 7 x 0.6 = 4.2 cycles, and the window allows +-15.
;
; Per bit the loop has 9 cycles to spare after a 1, which is all the room there is:
; a 16-bit CRC step is 10 cycles per bit (see crc16r.asm), so it does not fit after a 1.

usb_rx:         ldi  r5, USB_MASK
                ldi  r6, USB_J                  ; r6 = the symbol before this bit
                ldi  r4, 0x80                   ; bit collector; the 1 is a marker that tells when 8 bits are in
                ldi  r7, 6                      ; 1s that may still come before a stuffed 0

; Wait for the line to leave J: the start of SYNC. Same timing as the poll loop below, so the
; edge path afterwards can be shared (I = the cycle of the "in" that saw the change).
urx_idle:       in   r0, UIO_IN                 ; I
                and  r0, r5                     ; I+1
                cmp  r0, r6                     ; I+2
                bz   urx_idle                   ; I+3

; The line moved. D+ and D- never switch at exactly the same moment: for up to 210 ns both can look
; low (or both high) in the middle of a normal edge. So the value seen at I only says "something
; changed". The symbol is read again 15 cycles (250 ns) later, when the lines have settled. Only a
; real end of packet (at least 670 ns long at a receiver) is still low on both lines then.
urx_edge:       wait 11                         ; I+4 .. I+14
                in   r6, UIO_IN                 ; I+15  the settled symbol
                and  r6, r5                     ; I+16
                bz   urx_eop                    ; I+17  both lines still low: end of packet
                and  r7, r7                     ; I+18  otherwise this bit is a 0
                bz   urx_stuff                  ; I+19  six 1s came before this edge: it is a stuffed 0
                ldi  r7, 6                      ; I+20
                shr  r4                         ; I+21  C = the marker fell out: the byte is complete
                bc   urx_zbyte                  ; I+22
                wait 2                          ; I+23 .. I+24
                jmp  urx_win                    ; I+25
urx_zbyte:      out  POUT, r4                   ; I+23  the last bit was a 0: nothing to add
                ldi  r4, 0x80                   ; I+24
                jmp  urx_win                    ; I+25
urx_stuff:      ldi  r7, 6                      ; I+20
                wait 5                          ; I+21 .. I+25, then straight into the window at I+26

; The window: 6 polls, the first "in" is F.
urx_win:        ldi  r3, 6                      ; F-1
urx_poll:       in   r0, UIO_IN                 ; F, F+5, ... F+25
                and  r0, r5
                cmp  r0, r6
                bnz  urx_edge                   ; edge seen by the "in" at I: continue at urx_edge
                djnz r3, urx_poll               ; F+29 after the sixth poll
; no edge: a 1 bit; next window opens at F+40
                djnz r7, urx_one                ; F+30  count the 1 (when r7 reaches 0 the next edge is a stuffed 0)
urx_one:        shr  r4                         ; F+31
                ldi  r3, 0x80                   ; F+32
                or   r4, r3                     ; F+33  put the 1 in (OR does not touch C)
                bc   urx_obyte                  ; F+34
                wait 3                          ; F+35 .. F+37
                jmp  urx_win                    ; F+38
urx_obyte:      out  POUT, r4                   ; F+35
                ldi  r4, 0x80                   ; F+36
                nop                             ; F+37
                jmp  urx_win                    ; F+38

; End of packet: the SE0 began 18 to 22 cycles ago. It lasts 80 cycles (+-1.2 for a 1.5 % clock),
; then the device drives J for one more bit and lets go, 120 cycles after the SE0 began. Waiting a
; fixed 101 cycles and returning means the caller's next "out" lands after the device let go.
urx_eop:        wait 101
                ret
