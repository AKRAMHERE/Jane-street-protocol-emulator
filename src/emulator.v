// The protocol emulator core: program loader + CPU + pin ports (step 5.1)
//
// The Tiny Tapeout top module (step 8) only has to connect its pins to this module.
//
// Pin use:
//   ui_in[5]  BOOT_CLK    program loader, see loader.v
//   ui_in[6]  BOOT_DATA
//   ui_in[7]  BOOT_EN
// The CPU can still read these pins (port PIN_IN); programs just do not use them.
//
// While BOOT_EN is high the CPU and the pin registers are held in reset, so every
// output pin is low and every uio pin is an input during a load.

`default_nettype none

module emulator (
    input  wire        clk,
    input  wire        rst_n,

    input  wire [7:0]  ui_in,
    input  wire [7:0]  uio_in,
    output wire [7:0]  uo_out,
    output wire [7:0]  uio_out,
    output wire [7:0]  uio_oe,

    // Debug outputs (left open in the Tiny Tapeout top module)
    output wire        loading,
    output wire [6:0]  pc_o,
    output wire        halted_o,
    output wire        flag_z_o,
    output wire        flag_c_o,
    output wire [63:0] regs_o
);

    localparam BOOT_CLK_BIT  = 5;
    localparam BOOT_DATA_BIT = 6;
    localparam BOOT_EN_BIT   = 7;

    wire        imem_we;
    wire [6:0]  imem_waddr;
    wire [15:0] imem_wdata;

    loader loader_i (
        .clk(clk), .rst_n(rst_n),
        .boot_clk(ui_in[BOOT_CLK_BIT]),
        .boot_data(ui_in[BOOT_DATA_BIT]),
        .boot_en(ui_in[BOOT_EN_BIT]),
        .imem_we(imem_we), .imem_waddr(imem_waddr), .imem_wdata(imem_wdata),
        .loading(loading)
    );

    // The CPU and the pin registers restart whenever a load begins.
    wire run_rst_n = rst_n && !loading;

    wire [4:0] io_addr;
    wire       io_we;
    wire [7:0] io_wdata, io_rdata;

    cpu cpu_i (
        .clk(clk), .rst_n(run_rst_n),
        .imem_we(imem_we), .imem_waddr(imem_waddr), .imem_wdata(imem_wdata),
        .io_addr(io_addr), .io_we(io_we), .io_wdata(io_wdata), .io_rdata(io_rdata),
        .pc_o(pc_o), .halted_o(halted_o),
        .flag_z_o(flag_z_o), .flag_c_o(flag_c_o), .regs_o(regs_o)
    );

    io_ports ports_i (
        .clk(clk), .rst_n(run_rst_n),
        .addr(io_addr), .we(io_we), .wdata(io_wdata), .rdata(io_rdata),
        .ui_in(ui_in), .uio_in(uio_in),
        .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe)
    );

endmodule

`default_nettype wire
