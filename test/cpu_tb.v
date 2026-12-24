// Self-checking testbench for the CPU core (step 2.1).
// Plain Verilog, no cocotb needed. Run from the test folder:
//   iverilog -g2012 -o cpu_sim ../src/cpu.v cpu_tb.v && vvp cpu_sim
`timescale 1ns/1ps

module cpu_tb;

    reg         clk = 0;
    reg         rst_n = 0;
    reg         we = 0;
    reg  [7:0]  waddr = 0;
    reg  [15:0] wdata = 0;
    wire [7:0]  pc;
    wire        halted, flag_z, flag_c;
    wire [63:0] regs;

    // The port bus is not used by this test: reads return 0.
    wire [4:0] io_addr;
    wire       io_we;
    wire [7:0] io_wdata;

    cpu dut (
        .clk(clk), .rst_n(rst_n),
        .imem_we(we), .imem_waddr(waddr), .imem_wdata(wdata),
        .io_addr(io_addr), .io_we(io_we), .io_wdata(io_wdata), .io_rdata(8'd0),
        .pc_o(pc), .halted_o(halted),
        .flag_z_o(flag_z), .flag_c_o(flag_c), .regs_o(regs)
    );

    always #5 clk = ~clk;

    integer errors = 0;
    integer n = 0;     // next free instruction word
    integer step = 0;  // instruction number being checked

    // ---- instruction builders (encoding from the Encoding tab) ----
    function [15:0] LDI(input [2:0] rd, input [7:0] imm);
        LDI = {4'h1, rd, 1'b0, imm};
    endfunction

    function [15:0] ALU(input [2:0] rd, input [2:0] rs, input [2:0] fn);
        ALU = {4'h2, rd, rs, fn, 3'b000};
    endfunction

    function [15:0] SHIFT(input [2:0] rd, input dir);
        SHIFT = {4'h3, rd, 8'b0, dir};
    endfunction

    localparam [2:0] ADD = 0, SUB = 1, AND_ = 2, OR_ = 3, XOR_ = 4, CMP = 5, MOV = 6;
    localparam [15:0] HALT = 16'h0002;

    // ---- helpers ----
    task load(input [15:0] w);
        begin
            we = 1; waddr = n[7:0]; wdata = w;
            @(posedge clk); #1;
            we = 0;
            n = n + 1;
        end
    endtask

    // Execute one instruction, then check register ri, Z and C.
    task check(input [2:0] ri, input [7:0] val, input ez, input ec);
        reg [7:0] got;
        begin
            @(posedge clk); #1;
            got = regs[8*ri +: 8];
            if (got !== val || flag_z !== ez || flag_c !== ec) begin
                $display("FAIL step %0d: R%0d=%0d (want %0d), Z=%b (want %b), C=%b (want %b)",
                         step, ri, got, val, flag_z, ez, flag_c, ec);
                errors = errors + 1;
            end
            step = step + 1;
        end
    endtask

    initial begin
        // Load the program while in reset.
        #12;
        load(LDI(0, 200));        //  0: R0 = 200
        load(LDI(1, 100));        //  1: R1 = 100
        load(ALU(0, 1, ADD));     //  2: R0 = 300 mod 256 = 44, carry
        load(ALU(0, 1, SUB));     //  3: R0 = 44 - 100 = 200, borrow
        load(ALU(0, 0, SUB));     //  4: R0 = 0, Z
        load(LDI(2, 7));          //  5
        load(LDI(3, 7));          //  6
        load(ALU(2, 3, CMP));     //  7: 7 - 7: Z, R2 unchanged
        load(LDI(4, 3));          //  8
        load(ALU(2, 4, CMP));     //  9: 7 - 3: no Z, no borrow
        load(ALU(4, 2, CMP));     // 10: 3 - 7: borrow
        load(LDI(5, 8'hF0));      // 11
        load(LDI(6, 8'h3C));      // 12
        load(ALU(7, 5, MOV));     // 13: R7 = F0, flags unchanged
        load(ALU(7, 6, AND_));    // 14: R7 = 30
        load(ALU(7, 5, MOV));     // 15
        load(ALU(7, 6, OR_));     // 16: R7 = FC
        load(ALU(7, 5, MOV));     // 17
        load(ALU(7, 6, XOR_));    // 18: R7 = CC
        load(ALU(7, 7, XOR_));    // 19: R7 = 0, Z
        load(LDI(1, 8'h81));      // 20
        load(SHIFT(1, 0));        // 21: SHL: 02, C = 1, Z not touched
        load(SHIFT(1, 1));        // 22: SHR: 01, C = 0
        load(SHIFT(1, 1));        // 23: SHR: 00, C = 1
        load(HALT);               // 24

        // Release reset: the next clock edge executes instruction 0.
        rst_n = 1;

        //     reg  value  Z  C
        check(0, 200,  0, 0);     //  0
        check(1, 100,  0, 0);     //  1
        check(0,  44,  0, 1);     //  2
        check(0, 200,  0, 1);     //  3
        check(0,   0,  1, 0);     //  4
        check(2,   7,  1, 0);     //  5
        check(3,   7,  1, 0);     //  6
        check(2,   7,  1, 0);     //  7
        check(4,   3,  1, 0);     //  8
        check(2,   7,  0, 0);     //  9
        check(4,   3,  0, 1);     // 10
        check(5, 8'hF0, 0, 1);    // 11
        check(6, 8'h3C, 0, 1);    // 12
        check(7, 8'hF0, 0, 1);    // 13
        check(7, 8'h30, 0, 1);    // 14
        check(7, 8'hF0, 0, 1);    // 15
        check(7, 8'hFC, 0, 1);    // 16
        check(7, 8'hF0, 0, 1);    // 17
        check(7, 8'hCC, 0, 1);    // 18
        check(7,   0,  1, 1);     // 19
        check(1, 8'h81, 1, 1);    // 20
        check(1, 8'h02, 1, 1);    // 21
        check(1, 8'h01, 1, 0);    // 22
        check(1, 8'h00, 1, 1);    // 23

        // HALT: the CPU stops and PC stays at 24.
        @(posedge clk); #1;
        if (!halted || pc !== 8'd24) begin
            $display("FAIL HALT: halted=%b pc=%0d (want 1, 24)", halted, pc);
            errors = errors + 1;
        end
        repeat (5) @(posedge clk);
        #1;
        if (!halted || pc !== 8'd24 || regs[15:8] !== 8'h00) begin
            $display("FAIL after HALT: state changed (pc=%0d)", pc);
            errors = errors + 1;
        end

        if (errors == 0) $display("PASS: all %0d instruction checks", step);
        else             $display("FAILED: %0d error(s)", errors);
        $finish;
    end

endmodule
