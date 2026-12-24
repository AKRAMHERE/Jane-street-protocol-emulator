; USB low-speed transmitter (1.5 Mbit/s = exactly 40 cycles per bit at 60 MHz), in software.
; Sends SYNC, any number of bytes and the end of packet. NRZI coding and bit stuffing are done
; here; the bytes themselves, CRC bytes included, come from the caller (see tools/usbgen.py,
; which writes the calls and works out CRC-5 and CRC-16 for constant packets).
;
; The caller defines the pins before including this file (UIO bit numbers and their mask):
;     .equ USB_MASK, 0x0C         ; (1 << DP) | (1 << DM)
;     .equ USB_J,    0x08         ; the J state: D- high, D+ low  = 1 << DM
; K is the opposite: D+ high, D- low. Both lines go low for the end of packet (SE0).
;
; Calls (a packet always has this shape):
;         call usb_tx_start         ; takes the bus, sends SYNC
;         ldi  r0, 0x2D            ; one byte per "ldi r0 ; call usb_tx_byte" pair, first byte = PID
;         call usb_tx_byte
;         ...
;         call usb_tx_end           ; end of packet, lets the bus go
;
; THE TIMING CONTRACT. Every bit is 40 cycles. A byte returns so that the next byte's first bit
; starts exactly on time IF the caller's code between "call usb_tx_byte" returning and the next
; "call usb_tx_byte" is one instruction (ldi r0, x) and the call itself. Nothing else may sit
; between two bytes of one packet, and usb_tx_end has to follow the last byte directly.
;
; Registers: r0 = byte to send (destroyed), r3, r4 = scratch, r5 = pin mask, r6 = line value,
; r7 = count of 1s left before a stuffed 0. r1 and r2 are untouched. UIO_DIR is overwritten
; (all other UIO pins become inputs while USB runs and after it ends). Packet = 8 x 40 cycles
; per byte (320), plus 40 more for every stuffed bit.
;
; How one bit slot works (S = first cycle of the slot, "out" writes the pins at S+3):
;   0 bit:  S+2 toggle the line (NRZI: a 0 is a change), S+3 out, rest is waiting
;   1 bit:  no change on the wire, only time passes; the sixth 1 in a row is followed by a
;           stuffed 0, which is a whole extra slot: the toggle and out of the next slot are
;           done here, 40 cycles after the 1 began, then both slots share the tail.
;
usb_tx_start:   ldi  r5, USB_MASK
                ldi  r6, USB_J
                ldi  r7, 6                      ; ones allowed before a 0 must be stuffed
                out  UIO_OUT, r6                ; idle (J) first, then take the bus: no glitch
                out  UIO_DIR, r5
                ldi  r0, 0x80                   ; SYNC = KJKJKJKK = 0x80 sent least significant bit first

usb_tx_byte:    ldi  r4, 8                      ; (S-1)
utx_bit:        shr  r0                         ; S      C = the bit
                bc   utx_one                    ; S+1
                xor  r6, r5                     ; S+2    0: the line changes
                out  UIO_OUT, r6                ; S+3
                ldi  r7, 6                      ; S+4    a 0 restarts the count of 1s
                wait 30                         ; S+5 .. S+34
utx_tail:       djnz r4, utx_cont               ; S+35   more bits in this byte?
                ret                             ; S+36   next byte starts at S+40 (ret, ldi, call, ldi r4)

utx_cont:       wait 3                          ; S+36 .. S+38
                jmp  utx_bit                    ; S+39

utx_one:        djnz r7, utx_1                  ; S+2    fewer than six 1s so far
                wait 39                         ; S+3 .. S+41   the sixth 1: finish its slot ...
                xor  r6, r5                     ; S+42  ... then the stuffed 0 as a slot of its own
                out  UIO_OUT, r6                ; S+43  (its S'+3)
                ldi  r7, 6                      ; S+44
                wait 29                         ; S+45 .. S+73
                jmp  utx_tail                   ; S+74  tail at S'+35 = S+75
utx_1:          wait 31                         ; S+3 .. S+33
                jmp  utx_tail                   ; S+34

; End of packet: SE0 for 2 bit times (80 cycles), J for 1 bit time, then release the bus.
; Must be called right after the last byte, in place of the next "ldi r0 ; call usb_tx_byte".
usb_tx_end:     ldi  r3, 0                      ; call at S+37 for the byte whose slot started at S
                wait 4
                out  UIO_OUT, r3                ; both lines low: SE0, exactly 40 cycles after the last bit
                ldi  r6, USB_J
                wait 78
                out  UIO_OUT, r6                ; back to J for one bit time
                wait 39
                out  UIO_DIR, r3                ; let go: the pull-up holds J
                ret
