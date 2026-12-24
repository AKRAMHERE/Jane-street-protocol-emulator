// Self-checking testbench for the pin I/O instructions (step 2.2).
// Runs the CPU together with io_ports. Run from the test folder:
//   iverilog -g2012 -o io_sim ../src/cpu.v ../src/io_ports.v io_tb.v && vvp io_sim
`timescale 1ns/1ps

module io_tb;

    reg         clk = 0;
    reg         rst_n = 0;
    reg         we = 0;
    reg  [7:0]  waddr = 0;
    reg  [15:0] wdata = 0;

    reg  [7:0]  ui_in  = 8'hA6;    // 1010 0110
    reg  [7:0]  uio_in = 8'h0F;

    wire [7:0]  pc;
    wire        halted, flag_z, flag_c;
    wire [63:0] regs;

    wire [4:0]  io_addr;
    wire        io_we;
    wire [7:0]  io_wdata, io_rdata;
    wire [7:0]  uo_out, uio_out, uio_oe;

    cpu dut (
        .clk(clk), .rst_n(rst_n),
        .imem_we(we), .imem_waddr(waddr), .imem_wdata(wdata),
        .io_addr(io_addr), .io_we(io_we), .io_wdata(io_wdata), .io_rdata(io_rdata),
        .pc_o(pc), .halted_o(halted),
        .flag_z_o(flag_z), .flag_c_o(flag_c), .regs_o(regs)
    );

    io_ports ports (
        .clk(clk), .rst_n(rst_n),
        .addr(io_addr), .we(io_we), .wdata(io_wdata), .rdata(io_rdata),
        .ui_in(ui_in), .uio_in(uio_in),
        .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe)
    );

    always #5 clk = ~clk;

    integer errors = 0;
    integer n = 0;
    integer step = 0;

    // ---- instruction builders (encoding from the Encoding tab) ----
    function [15:0] LDI(input [2:0] rd, input [7:0] imm);
        LDI = {4'h1, rd, 1'b0, imm};
    endfunction

    function [15:0] IN_(input [2:0] rd, input [4:0] port);
        IN_ = {4'h4, rd, 4'b0000, port};
    endfunction

    function [15:0] OUT_(input [4:0] port, input [2:0] rs);
        OUT_ = {4'h5, rs, 4'b0000, port};
    endfunction

    function [15:0] SETB(input [4:0] port, input [2:0] bit_n);
        SETB = {4'h6, 1'b1, bit_n, 3'b000, port};
    endfunction

    function [15:0] CLRB(input [4:0] port, input [2:0] bit_n);
        CLRB = {4'h6, 1'b0, bit_n, 3'b000, port};
    endfunction

    function [15:0] SKIPB(input [4:0] port, input [2:0] bit_n, input level);
        SKIPB = {4'h7, level, bit_n, 3'b000, port};
    endfunction

    localparam [15:0] HALT = 16'h0002;

    task load(input [15:0] w);
        begin
            we = 1; waddr = n[7:0]; wdata = w;
            @(posedge clk); #1;
            we = 0;
            n = n + 1;
        end
    endtask

    // Execute one instruction, then check a register and the three output buses.
    task check(input [2:0] ri, input [7:0] val,
               input [7:0] uo, input [7:0] uio_o, input [7:0] oe);
        reg [7:0] got;
        begin
            @(posedge clk); #1;
            got = regs[8*ri +: 8];
            if (got !== val || uo_out !== uo || uio_out !== uio_o || uio_oe !== oe) begin
                $display("FAIL step %0d: R%0d=%h (want %h), uo=%h (want %h), uio_out=%h (want %h), oe=%h (want %h)",
                         step, ri, got, val, uo_out, uo, uio_out, uio_o, uio_oe, oe);
                errors = errors + 1;
            end
            step = step + 1;
        end
    endtask

    task check_pc(input [7:0] want);
        begin
            if (pc !== want) begin
                $display("FAIL step %0d: pc=%0d (want %0d)", step - 1, pc, want);
                errors = errors + 1;
            end
        end
    endtask

    initial begin
        #12;
        load(IN_(0, 0));          //  0: R0 = ui_in = A6
        load(IN_(1, 1));          //  1: R1 = uio_in = 0F
        load(OUT_(2, 0));         //  2: uo_out = R0 = A6
        load(SETB(2, 0));         //  3: uo_out bit 0 set: A7
        load(CLRB(2, 7));         //  4: uo_out bit 7 cleared: 27
        load(IN_(2, 2));          //  5: R2 = POUT readback = 27
        load(LDI(3, 8'hF0));      //  6
        load(OUT_(4, 3));         //  7: uio_oe = F0
        load(OUT_(3, 1));         //  8: uio_out = R1 = 0F
        load(IN_(4, 4));          //  9: R4 = UIO_DIR readback = F0
        load(SKIPB(0, 1, 1));     // 10: ui_in bit 1 is 1 = level: skip
        load(LDI(5, 8'hEE));      // 11: skipped, so R5 stays 0
        load(SKIPB(0, 0, 1));     // 12: ui_in bit 0 is 0, level 1: no skip
        load(LDI(6, 8'h55));      // 13: executed
        load(LDI(7, 8'hFF));      // 14
        load(IN_(7, 9));          // 15: unused port reads 0
        load(HALT);               // 16

        rst_n = 1;

        //     reg  value   uo_out  uio_out  uio_oe
        check(0, 8'hA6,   8'h00,  8'h00,   8'h00);   //  0
        check(1, 8'h0F,   8'h00,  8'h00,   8'h00);   //  1
        check(0, 8'hA6,   8'hA6,  8'h00,   8'h00);   //  2
        check(0, 8'hA6,   8'hA7,  8'h00,   8'h00);   //  3
        check(0, 8'hA6,   8'h27,  8'h00,   8'h00);   //  4
        check(2, 8'h27,   8'h27,  8'h00,   8'h00);   //  5
        check(3, 8'hF0,   8'h27,  8'h00,   8'h00);   //  6
        check(3, 8'hF0,   8'h27,  8'h00,   8'hF0);   //  7
        check(1, 8'h0F,   8'h27,  8'h0F,   8'hF0);   //  8
        check(4, 8'hF0,   8'h27,  8'h0F,   8'hF0);   //  9
        check(5, 8'h00,   8'h27,  8'h0F,   8'hF0);   // 10: SKIPB taken
        check_pc(8'd12);                              //     lands on word 12
        check(5, 8'h00,   8'h27,  8'h0F,   8'hF0);   // 12: SKIPB not taken
        check_pc(8'd13);
        check(6, 8'h55,   8'h27,  8'h0F,   8'hF0);   // 13
        check(7, 8'hFF,   8'h27,  8'h0F,   8'hF0);   // 14
        check(7, 8'h00,   8'h27,  8'h0F,   8'hF0);   // 15

        // HALT: the CPU stops and PC stays at 16.
        @(posedge clk); #1;
        if (!halted || pc !== 8'd16) begin
            $display("FAIL HALT: halted=%b pc=%0d", halted, pc);
            errors = errors + 1;
        end

        if (errors == 0) $display("PASS: all %0d I/O instruction checks", step);
        else             $display("FAILED: %0d error(s)", errors);
        $finish;
    end

endmodule
