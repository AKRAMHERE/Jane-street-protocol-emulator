// Test wrapper for the whole emulator core (loader + CPU + pin ports).
// Used by Makefile.emu and test_boot_rtl.py.
`default_nettype none
`timescale 1ns / 1ps

module tb_emu ();

    initial begin
        $dumpfile("tb_emu.fst");
        $dumpvars(0, tb_emu);
        #1;
    end

    reg        clk = 0;
    reg        rst_n = 0;
    reg  [7:0] ui_in = 0;
    reg  [7:0] uio_in = 0;

    wire [7:0]  uo_out, uio_out, uio_oe;
    wire        loading, halted, flag_z, flag_c;
    wire [7:0]  pc;
    wire [63:0] regs;

    emulator emu_i (
        .clk(clk), .rst_n(rst_n),
        .ui_in(ui_in), .uio_in(uio_in),
        .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe),
        .loading(loading), .pc_o(pc), .halted_o(halted),
        .flag_z_o(flag_z), .flag_c_o(flag_c), .regs_o(regs)
    );

endmodule
