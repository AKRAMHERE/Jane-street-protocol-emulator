// Test wrapper for the CPU: cpu + io_ports with every signal exposed to cocotb.
// Used by Makefile.cpu and test_cpu.py. The template's tb.v is untouched.
`default_nettype none
`timescale 1ns / 1ps

module tb_cpu ();

    initial begin
        $dumpfile("tb_cpu.fst");
        $dumpvars(0, tb_cpu);
        #1;
    end

    // Driven by the test
    reg        clk = 0;
    reg        rst_n = 0;
    reg        imem_we = 0;
    reg [7:0]  imem_waddr = 0;
    reg [15:0] imem_wdata = 0;
    reg [7:0]  ui_in = 0;
    reg [7:0]  uio_in = 0;

    // Observed by the test
    wire [7:0]  uo_out, uio_out, uio_oe;
    wire [7:0]  pc;
    wire        halted, flag_z, flag_c;
    wire [63:0] regs;

    // Port bus between the CPU and the pin ports
    wire [4:0] io_addr;
    wire       io_we;
    wire [7:0] io_wdata, io_rdata;

    cpu cpu_i (
        .clk(clk), .rst_n(rst_n),
        .imem_we(imem_we), .imem_waddr(imem_waddr), .imem_wdata(imem_wdata),
        .io_addr(io_addr), .io_we(io_we), .io_wdata(io_wdata), .io_rdata(io_rdata),
        .pc_o(pc), .halted_o(halted),
        .flag_z_o(flag_z), .flag_c_o(flag_c), .regs_o(regs)
    );

    // Self-check: every fetch PC copy must equal the architectural PC at all
    // times. Sticky until the next reset, read by run() in test_cpu.py.
    reg     pc_copy_err = 0;
    integer q;
    always @(negedge clk) begin
        if (!rst_n)
            pc_copy_err <= 0;
        else
            for (q = 0; q < cpu_i.PC_COPIES; q = q + 1)
                if (cpu_i.pcf[8*q +: 8] !== cpu_i.pc) pc_copy_err <= 1;
    end

    io_ports ports_i (
        .clk(clk), .rst_n(rst_n),
        .addr(io_addr), .we(io_we), .wdata(io_wdata), .rdata(io_rdata),
        .ui_in(ui_in), .uio_in(uio_in),
        .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe)
    );

endmodule
