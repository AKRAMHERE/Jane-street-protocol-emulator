# 1-Wire protocol experiment

This experiment is isolated on `experiment/onewire-stress`.

## Electrical model

1-Wire is an open-drain single-data-wire bus with an external pull-up. Master and slave may pull low; neither drives high. The line is high only when both release. Firmware uses UIO pin 0, UIO_OUT[0]=0, and UIO_DIR[0] to pull low or release.

## Timing

At 60 MHz, one microsecond is 60 CPU cycles. Standard-speed reset low is at least 480 us. Presence begins 15-60 us after reset release and lasts 60-240 us. Slots are 60-120 us. Write-1 uses 1-15 us low; write-0 uses 60-120 us low. Read slots use a short low start and an early sample. Limits and CRC-8/Maxim utilities are in `tools/onewire_ref.py`.

## Current scope and known gaps

The reference oracle and unit tests cover bus resolution, timing boundaries, all 256 write-byte values, and ROM CRC. Assembly files are scaffolding and are not yet a correct complete 1-Wire master. The RTL smoke test checks only assembly and direction register behaviour; it does not prove a 1-Wire exchange with a simulated slave. SEARCH ROM, strong pull-up/parasite power, alarm search and physical bus effects are out of scope.
