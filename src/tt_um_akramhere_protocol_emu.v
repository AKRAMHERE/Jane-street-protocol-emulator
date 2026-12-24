/*
 * Protocol emulator: Tiny Tapeout top module (step 8.1).
 * SPDX-License-Identifier: Apache-2.0
 *
 * A small CPU with exact cycle counts, a 256-word program memory that is loaded over
 * three pins, and pin ports that firmware uses to speak UART, SPI and other protocols.
 * All the real work is in emulator.v; this file only gives it the Tiny Tapeout port
 * list and leaves the debug outputs open.
 *
 * Pins (details in info.yaml and docs/info.md):
 *   ui[4:0]  general inputs, read by the program (port PIN_IN)
 *   ui[5]    BOOT_CLK    ui[6] BOOT_DATA    ui[7] BOOT_EN     program loader
 *   uo[7:0]  general outputs, written by the program (port POUT)
 *   uio[7:0] bidirectional; the program sets the direction (port UIO_DIR)
 */

`default_nettype none

module tt_um_akramhere_protocol_emu (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

    // Debug outputs of the core. Nothing is connected to them on the chip.
    wire        loading_unused;
    wire [7:0]  pc_unused;
    wire        halted_unused, flag_z_unused, flag_c_unused;
    wire [63:0] regs_unused;

    emulator core_i (
        .clk(clk), .rst_n(rst_n),
        .ui_in(ui_in), .uio_in(uio_in),
        .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe),
        .loading(loading_unused), .pc_o(pc_unused), .halted_o(halted_unused),
        .flag_z_o(flag_z_unused), .flag_c_o(flag_c_unused), .regs_o(regs_unused)
    );

    // List all unused signals to prevent warnings
    wire _unused = &{ena, loading_unused, pc_unused, halted_unused,
                     flag_z_unused, flag_c_unused, regs_unused, 1'b0};

endmodule

`default_nettype wire
