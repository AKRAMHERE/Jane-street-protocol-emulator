; SPI master, mode 0 (clock idles low, data sampled on the rising edge), most
; significant bit first. The clock speed is set by two WAIT lengths.
;
; Call:    ldi r0, <byte to send>
;          call spi_xfer
; Returns: r0 = byte received at the same time
; Uses:    r0, r1, r2, r3 (r2 is 0 on return). Chip select is the caller's job.
;
; The caller must define these before including this file:
;     .equ SCK_BIT,  1        ; bits of POUT that drive the clock and MOSI
;     .equ MOSI_BIT, 2
;     .equ MISO_BIT, 1        ; bit of PIN_IN that reads MISO
;     .equ SPI_W1,   24       ; wait before the rising edge  (1 or more)
;     .equ SPI_W2,   26       ; wait after  the rising edge  (1 or more)
; and keep SCK low while idle (POUT resets to 0, so it is).
;
; Timing, in CPU cycles at 60 MHz:
;     clock low  time = 6 + SPI_W1
;     clock high time = 4 + SPI_W2
;     bit period      = 10 + SPI_W1 + SPI_W2
;     MOSI is set 2 + SPI_W1 cycles before the rising edge and held for 8 + SPI_W2 after it
;     MISO is taken from the pin SPI_W2 - 1 cycles after the rising edge, which is always 5 cycles
;       before the falling edge (the input pins pass through two flip-flops, so the SKIPB sees
;       the pin as it was 2 cycles earlier)
; Choosing the speed (equal high and low time needs SPI_W1 = SPI_W2 - 2):
;     SPI_W1  SPI_W2   period   clock
;       24      26       60      1 MHz
;        9      11       30      2 MHz
;        1       4       15      4 MHz
;        1       1       12      5 MHz (fastest this routine can do)

spi_xfer:       ldi  r2, 8                      ; bits to go (r1 builds the received byte; it needs no clearing)
                ldi  r3, 1                      ; constant for setting the new bit
spi_bit:        shl  r0                         ; C = next bit to send, MSB first
                bc   spi_one
                clrb POUT, MOSI_BIT
                jmp  spi_data
spi_one:        setb POUT, MOSI_BIT
                nop                             ; both paths take the same time
spi_data:       wait SPI_W1                     ; MOSI settles
                setb POUT, SCK_BIT              ; rising edge: the slave samples MOSI
                shl  r1                         ; make room for the new bit
                wait SPI_W2
                skipb PIN_IN, MISO_BIT, 1       ; MISO high? then skip the jump and set the bit
                jmp  spi_join
                or   r1, r3
spi_join:       clrb POUT, SCK_BIT              ; falling edge: the slave shifts to its next bit
                djnz r2, spi_bit
                mov  r0, r1
                ret
