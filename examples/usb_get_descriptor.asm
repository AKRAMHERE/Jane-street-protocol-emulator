; Host: GET_DESCRIPTOR(device) from a low-speed device at address 0, in software.
;   SETUP + DATA0 (8 byte request) -> ACK from the device
;   IN -> DATA1 (first 8 bytes of the descriptor, written to POUT as they arrive) -> ACK from us
; The CRCs were worked out by tools/usbgen.py when this file was written: the firmware only
; sends bytes. Receiver output on POUT: 0x80 (SYNC), PID, data, CRC.
        .equ USB_MASK, 0x0C         ; D+ = uio[2], D- = uio[3]
        .equ USB_J,    0x08
        ; SETUP addr 0 endp 0
        call usb_tx_start
        ldi  r0, 0x2d
        call usb_tx_byte
        ldi  r0, 0x00
        call usb_tx_byte
        ldi  r0, 0x10
        call usb_tx_byte
        call usb_tx_end
        ; DATA0: 80 06 00 01 00 00 40 00 (GET_DESCRIPTOR, device, 64 bytes)
        call usb_tx_start
        ldi  r0, 0xc3
        call usb_tx_byte
        ldi  r0, 0x80
        call usb_tx_byte
        ldi  r0, 0x06
        call usb_tx_byte
        ldi  r0, 0x00
        call usb_tx_byte
        ldi  r0, 0x01
        call usb_tx_byte
        ldi  r0, 0x00
        call usb_tx_byte
        ldi  r0, 0x00
        call usb_tx_byte
        ldi  r0, 0x40
        call usb_tx_byte
        ldi  r0, 0x00
        call usb_tx_byte
        ldi  r0, 0xdd
        call usb_tx_byte
        ldi  r0, 0x94
        call usb_tx_byte
        call usb_tx_end
        call usb_rx                  ; ACK
        ; IN addr 0 endp 0
        call usb_tx_start
        ldi  r0, 0x69
        call usb_tx_byte
        ldi  r0, 0x00
        call usb_tx_byte
        ldi  r0, 0x10
        call usb_tx_byte
        call usb_tx_end
        call usb_rx                  ; DATA1 + CRC
        ; ACK
        call usb_tx_start
        ldi  r0, 0xd2
        call usb_tx_byte
        call usb_tx_end
        halt
        .include "../firmware/usb_tx.asm"
        .include "../firmware/usb_rx.asm"
