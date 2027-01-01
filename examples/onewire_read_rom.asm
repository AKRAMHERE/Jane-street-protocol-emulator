; Illustrative single-drop READ ROM command sequence. Not yet a validated application.
.include "../firmware/onewire.asm"
        ldi r3, 1
        call ow_reset
        ldi r3, 0x33
        call ow_write_byte
        ldi r7, 8
rom_loop:
        call ow_read_byte
        out POUT, r2
        djnz r7, rom_loop
        halt
