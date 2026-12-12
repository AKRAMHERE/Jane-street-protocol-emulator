// Self-checking testbench for WAIT, DJNZ, JMP, branches, CALL and RET (step 2.3).
// Run from the test folder:
//   iverilog -g2012 -o /tmp/ctl_sim ../src/cpu.v ctl_tb.v && vvp /tmp/ctl_sim
`timescale 1ns/1ps

module ctl_tb;

    reg         clk = 0;
    reg         rst_n = 0;
    reg         we = 0;
    reg  [6:0]  waddr = 0;
    reg  [15:0] wdata = 0;

    wire [6:0]  pc;
    wire        halted, flag_z, flag_c;
    wire [63:0] regs;
    wire [4:0]  io_addr;
    wire        io_we;
    wire [7:0]  io_wdata;

    cpu dut (
        .clk(clk), .rst_n(rst_n),
        .imem_we(we), .imem_waddr(waddr), .imem_wdata(wdata),
        .io_addr(io_addr), .io_we(io_we), .io_wdata(io_wdata), .io_rdata(8'd0),
        .pc_o(pc), .halted_o(halted),
        .flag_z_o(flag_z), .flag_c_o(flag_c), .regs_o(regs)
    );

    always #5 clk = ~clk;

    integer errors = 0;
    integer checks = 0;
    integer n = 0;

    // ---- instruction builders (encoding from the Encoding tab) ----
    function [15:0] LDI(input [2:0] rd, input [7:0] imm);
        LDI = {4'h1, rd, 1'b0, imm};
    endfunction

    function [15:0] ALU(input [2:0] rd, input [2:0] rs, input [2:0] fn);
        ALU = {4'h2, rd, rs, fn, 3'b000};
    endfunction

    function [15:0] WAIT(input [7:0] cycles);
        WAIT = {4'h8, 4'h0, cycles};
    endfunction

    function [15:0] DJNZ(input [2:0] rd, input [6:0] addr);
        DJNZ = {4'h9, rd, 2'b00, addr};
    endfunction

    function [15:0] JMP(input [6:0] addr);
        JMP = {4'hA, 5'b00000, addr};
    endfunction

    // cond: 0 = BZ, 1 = BNZ, 2 = BC, 3 = reserved
    function [15:0] BR(input [1:0] cond, input [6:0] addr);
        BR = {4'hB, cond, 3'b000, addr};
    endfunction

    function [15:0] CALL(input [6:0] addr);
        CALL = {4'hC, 5'b00000, addr};
    endfunction

    localparam [15:0] RET  = 16'h0001;
    localparam [15:0] HALT = 16'h0002;
    localparam [15:0] NOP  = 16'h0000;

    localparam [2:0] ADD = 0, SUB = 1, CMP = 5;
    localparam [1:0] BZ = 0, BNZ = 1, BC = 2, BRESERVED = 3;

    // ---- helpers ----
    task load(input [15:0] w);
        begin
            we = 1; waddr = n[6:0]; wdata = w;
            @(posedge clk); #1;
            we = 0;
            n = n + 1;
        end
    endtask

    task at(input integer addr);
        n = addr;
    endtask

    // Hold the CPU in reset so a new program can be loaded.
    task new_test;
        begin
            rst_n = 0;
            repeat (2) @(posedge clk);
            #1;
            n = 0;
        end
    endtask

    task go;
        begin
            rst_n = 1;
        end
    endtask

    // Run n clock cycles, then check the program counter.
    task run_pc(input integer cycles, input [6:0] want, input [255:0] what);
        begin
            repeat (cycles) @(posedge clk);
            #1;
            checks = checks + 1;
            if (pc !== want) begin
                $display("FAIL %0s: after %0d cycles pc=%0d (want %0d)", what, cycles, pc, want);
                errors = errors + 1;
            end
        end
    endtask

    // Run until HALT, return the number of cycles it took (HALT included).
    task run_to_halt(output integer cycles);
        begin
            cycles = 0;
            while (!halted && cycles < 2000) begin
                @(posedge clk); #1;
                cycles = cycles + 1;
            end
        end
    endtask

    task expect_reg(input [2:0] ri, input [7:0] want, input [255:0] what);
        reg [7:0] got;
        begin
            got = regs[8*ri +: 8];
            checks = checks + 1;
            if (got !== want) begin
                $display("FAIL %0s: R%0d=%0d (want %0d)", what, ri, got, want);
                errors = errors + 1;
            end
        end
    endtask

    task expect_int(input integer got, input integer want, input [255:0] what);
        begin
            checks = checks + 1;
            if (got !== want) begin
                $display("FAIL %0s: got %0d (want %0d)", what, got, want);
                errors = errors + 1;
            end
        end
    endtask

    integer cyc;

    initial begin
        #12;

        // ---------------------------------------------------------
        // Test 1: WAIT timing
        // ---------------------------------------------------------
        new_test;
        load(WAIT(1));            // 0: one cycle, like NOP
        load(WAIT(0));            // 1: behaves like WAIT 1
        load(WAIT(3));            // 2: three cycles
        load(HALT);               // 3
        go;
        run_pc(1, 7'd1, "WAIT 1");
        run_pc(1, 7'd2, "WAIT 0");
        run_pc(2, 7'd2, "WAIT 3 still waiting");   // cycles 3 and 4
        run_pc(1, 7'd3, "WAIT 3 done");            // cycle 5

        new_test;
        load(WAIT(255));          // 0
        load(HALT);               // 1
        go;
        run_pc(254, 7'd0, "WAIT 255 still waiting");
        run_pc(1,   7'd1, "WAIT 255 done");

        // ---------------------------------------------------------
        // Test 2: DJNZ counted loop
        // ---------------------------------------------------------
        new_test;
        load(LDI(0, 4));          // 0: counter
        load(LDI(1, 0));          // 1: sum
        load(LDI(2, 1));          // 2: step
        load(ALU(1, 2, ADD));     // 3: sum = sum + 1
        load(DJNZ(0, 3));         // 4: loop back to 3 while R0 != 0
        load(HALT);               // 5
        go;
        run_to_halt(cyc);
        expect_int(cyc, 12, "DJNZ loop cycle count");
        expect_reg(0, 0, "DJNZ counter");
        expect_reg(1, 4, "DJNZ sum");

        // DJNZ with a counter of 0 wraps and runs 256 times.
        new_test;
        load(LDI(0, 0));          // 0
        load(DJNZ(0, 1));         // 1: jumps to itself until R0 reaches 0
        load(HALT);               // 2
        go;
        run_to_halt(cyc);
        expect_int(cyc, 258, "DJNZ from 0 runs 256 times");

        // ---------------------------------------------------------
        // Test 3: JMP and conditional branches
        // ---------------------------------------------------------
        new_test;
        load(LDI(0, 5));          //  0
        load(LDI(1, 5));          //  1
        load(ALU(0, 1, CMP));     //  2: 5 - 5: Z set
        load(BR(BZ, 5));          //  3: taken
        load(LDI(7, 8'hEE));      //  4: skipped
        load(BR(BNZ, 7));         //  5: not taken (Z is set)
        load(LDI(2, 1));          //  6: executed
        load(LDI(3, 1));          //  7
        load(LDI(4, 3));          //  8
        load(ALU(4, 0, CMP));     //  9: 3 - 5: borrow, Z clear
        load(BR(BC, 12));         // 10: taken
        load(LDI(7, 8'hEE));      // 11: skipped
        load(BR(BNZ, 14));        // 12: taken (Z clear)
        load(LDI(7, 8'hEE));      // 13: skipped
        load(JMP(16));            // 14
        load(LDI(7, 8'hEE));      // 15: skipped
        load(ALU(0, 4, CMP));     // 16: 5 - 3: no borrow, Z clear
        load(BR(BC, 19));         // 17: not taken
        load(LDI(5, 9));          // 18: executed
        load(BR(BRESERVED, 21));  // 19: reserved condition never jumps
        load(LDI(6, 7));          // 20: executed
        load(HALT);               // 21
        go;
        run_to_halt(cyc);
        expect_reg(7, 0, "skipped instructions did not run");
        expect_reg(2, 1, "BNZ not taken");
        expect_reg(3, 1, "after BZ");
        expect_reg(5, 9, "BC not taken");
        expect_reg(6, 7, "reserved condition not taken");
        expect_int(pc, 21, "branch test ends at HALT");

        // ---------------------------------------------------------
        // Test 4: CALL and RET, including 4 levels of nesting
        // ---------------------------------------------------------
        new_test;
        load(LDI(1, 1));          //  0: step
        load(LDI(0, 0));          //  1: accumulator
        load(CALL(8));            //  2: R0 = 1
        load(CALL(8));            //  3: R0 = 2
        load(CALL(10));           //  4: calls 8 twice: R0 = 4
        load(CALL(20));           //  5: four levels deep: R0 = 5
        load(HALT);               //  6
        at(8);
        load(ALU(0, 1, ADD));     //  8: R0 = R0 + 1
        load(RET);                //  9
        at(10);
        load(CALL(8));            // 10
        load(CALL(8));            // 11
        load(RET);                // 12
        at(20);
        load(CALL(24));           // 20
        load(RET);                // 21
        at(24);
        load(CALL(28));           // 24
        load(RET);                // 25
        at(28);
        load(CALL(32));           // 28
        load(RET);                // 29
        at(32);
        load(ALU(0, 1, ADD));     // 32
        load(RET);                // 33
        go;
        run_to_halt(cyc);
        expect_reg(0, 5, "CALL and RET result");
        expect_int(pc, 6, "returned to the main program");

        // ---------------------------------------------------------
        // Test 5: WAIT inside a loop (exact cycle count)
        // ---------------------------------------------------------
        new_test;
        load(LDI(0, 3));          // 0
        load(WAIT(4));            // 1
        load(DJNZ(0, 1));         // 2
        load(HALT);               // 3
        go;
        run_to_halt(cyc);
        expect_int(cyc, 17, "WAIT in a loop: 1 + 3 * (4 + 1) + HALT");

        if (errors == 0) $display("PASS: all %0d control-flow checks", checks);
        else             $display("FAILED: %0d error(s)", errors);
        $finish;
    end

endmodule
