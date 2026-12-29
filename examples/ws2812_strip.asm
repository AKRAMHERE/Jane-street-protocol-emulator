; Drive three WS2812 LEDs on uo[0]: red, green, blue. Each LED takes three bytes: green, red, blue.

        .equ WS_BIT, 0
        .equ WS_TBIT, 75            ; 1.25 us
        .equ WS_T0H, 20             ; 0.33 us
        .equ WS_T1H, 48             ; 0.80 us

        wait 100
        ldi  r0, 0                  ; LED 1 = red: green 0, red 255, blue 0
        call ws2812_byte
        ldi  r0, 255
        call ws2812_byte
        ldi  r0, 0
        call ws2812_byte

        ldi  r0, 255                ; LED 2 = green
        call ws2812_byte
        ldi  r0, 0
        call ws2812_byte
        ldi  r0, 0
        call ws2812_byte

        ldi  r0, 0                  ; LED 3 = blue
        call ws2812_byte
        ldi  r0, 0
        call ws2812_byte
        ldi  r0, 255
        call ws2812_byte

        call ws2812_latch
        halt

        .include "../firmware/ws2812.asm"
