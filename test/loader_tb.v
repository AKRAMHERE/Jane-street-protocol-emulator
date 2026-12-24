// Self-checking testbench for the program loader (step 5.1).
// Run from the test folder:
//   iverilog -g2012 -o /tmp/loader_sim ../src/loader.v loader_tb.v && vvp /tmp/loader_sim
`timescale 1ns/1ps

module loader_tb;

    reg  clk = 0;
    reg  rst_n = 0;
    reg  boot_clk = 0, boot_data = 0, boot_en = 0;

    wire        imem_we;
    wire [7:0]  imem_waddr;
    wire [15:0] imem_wdata;
    wire        loading;

    loader dut (
        .clk(clk), .rst_n(rst_n),
        .boot_clk(boot_clk), .boot_data(boot_data), .boot_en(boot_en),
        .imem_we(imem_we), .imem_waddr(imem_waddr), .imem_wdata(imem_wdata),
        .loading(loading)
    );

    always #5 clk = ~clk;

    // Memory model: the same write port as the CPU's instruction memory.
    reg [15:0] mem [0:255];
    integer writes = 0;
    integer k;
    always @(posedge clk) begin
        if (imem_we) begin
            mem[imem_waddr] <= imem_wdata;
            writes <= writes + 1;
        end
    end

    integer errors = 0;
    integer checks = 0;

    task expect_eq(input [255:0] what, input integer got, input integer want);
        begin
            checks = checks + 1;
            if (got !== want) begin
                $display("FAIL %0s: got %0h, want %0h", what, got, want);
                errors = errors + 1;
            end
        end
    endtask

    // loading must be high whenever a word is being written
    always @(posedge clk)
        if (imem_we && !loading) begin
            $display("FAIL: write while loading is low");
            errors = errors + 1;
        end

    // ---- host side: drive the three pins like a slow microcontroller ----
    // half = clk cycles in each phase of boot_clk. Data changes while boot_clk is low.
    task send_bit(input b, input integer half);
        begin
            boot_data = b;                       // changes while boot_clk is low
            repeat (half) @(posedge clk);
            #1 boot_clk = 1;
            repeat (half) @(posedge clk);
            #1 boot_clk = 0;
        end
    endtask

    task send_word(input [15:0] w, input integer half);
        integer i;
        begin
            for (i = 15; i >= 0; i = i - 1) send_bit(w[i], half);
        end
    endtask

    task start_load;
        begin
            @(posedge clk); #3 boot_en = 1;     // 3 ns after the clock edge: asynchronous
            repeat (4) @(posedge clk);
        end
    endtask

    task end_load;
        begin
            repeat (6) @(posedge clk);
            #3 boot_en = 0;
            repeat (6) @(posedge clk);
        end
    endtask

    initial begin
        for (k = 0; k < 256; k = k + 1) mem[k] = 16'hDEAD;
        #22 rst_n = 1;
        repeat (4) @(posedge clk);
        expect_eq("idle: loading low", loading, 0);
        expect_eq("idle: no write", imem_we, 0);

        // ---- 1. three words, fastest legal boot_clk (half = 2) ----
        start_load;
        expect_eq("loading high during load", loading, 1);
        send_word(16'hA5C3, 2);
        send_word(16'h0001, 2);
        send_word(16'hFFFF, 2);
        end_load;
        expect_eq("word 0 (bit order, MSB first)", mem[0], 16'hA5C3);
        expect_eq("word 1", mem[1], 16'h0001);
        expect_eq("word 2", mem[2], 16'hFFFF);
        expect_eq("word 3 untouched", mem[3], 16'hDEAD);
        expect_eq("write count", writes, 3);
        expect_eq("loading low after load", loading, 0);

        // ---- 2. a new load starts again at address 0 ----
        start_load;
        send_word(16'h1234, 3);
        end_load;
        expect_eq("restart: word 0 replaced", mem[0], 16'h1234);
        expect_eq("restart: word 1 kept", mem[1], 16'h0001);
        expect_eq("restart: write count", writes, 4);

        // ---- 3. an incomplete word is dropped ----
        start_load;
        send_word(16'h5555, 2);
        for (k = 0; k < 9; k = k + 1) send_bit(1'b1, 2);
        end_load;
        expect_eq("partial: word 0", mem[0], 16'h5555);
        expect_eq("partial: word 1 kept", mem[1], 16'h0001);
        expect_eq("partial: write count", writes, 5);

        // ---- 4. nothing happens while boot_en is low ----
        for (k = 0; k < 40; k = k + 1) send_bit(k[0], 2);
        repeat (10) @(posedge clk);
        expect_eq("en low: no writes", writes, 5);
        expect_eq("en low: word 0 kept", mem[0], 16'h5555);

        // ---- 5. 258 words: the last two are ignored ----
        start_load;
        for (k = 0; k < 258; k = k + 1) send_word(16'h1000 + k, 2);
        end_load;
        expect_eq("overlong: word 0 not overwritten", mem[0], 16'h1000);
        expect_eq("overlong: word 1 not overwritten", mem[1], 16'h1001);
        expect_eq("overlong: word 255", mem[255], 16'h10FF);
        expect_eq("overlong: write count", writes, 5 + 256);

        // ---- 6. full image, slow clock (half = 9), every word checked ----
        start_load;
        for (k = 0; k < 256; k = k + 1) send_word((k * 16'h0101) ^ 16'h9C35, 9);
        end_load;
        begin : check_all
            integer bad;
            bad = 0;
            for (k = 0; k < 256; k = k + 1)
                if (mem[k] !== ((k * 16'h0101) ^ 16'h9C35)) bad = bad + 1;
            expect_eq("full image: wrong words", bad, 0);
        end

        // ---- 7. reset in the middle of a load, then a clean load ----
        start_load;
        send_word(16'hBEEF, 2);
        for (k = 0; k < 5; k = k + 1) send_bit(1'b1, 2);
        rst_n = 0; repeat (3) @(posedge clk); #1 rst_n = 1;
        boot_en = 0;
        repeat (6) @(posedge clk);
        expect_eq("reset: loading low", loading, 0);
        start_load;
        send_word(16'hC0DE, 2);
        end_load;
        expect_eq("after reset: word 0", mem[0], 16'hC0DE);

        // ---- 8. boot_en drops only 1 clk cycle after the last rising edge of boot_clk ----
        // (the documented minimum is 3; this shows there is margin and the last word is kept)
        start_load;
        send_word(16'h7777, 2);
        for (k = 15; k > 0; k = k - 1) send_bit(16'h7778 >> k & 1, 2);
        boot_data = 1'b0;                        // last bit of 0x7778
        repeat (2) @(posedge clk);
        #1 boot_clk = 1;
        @(posedge clk); @(posedge clk);
        #3 boot_en = 0;                          // 1 cycle after the edge has been seen
        repeat (2) @(posedge clk);
        #1 boot_clk = 0;
        repeat (8) @(posedge clk);
        expect_eq("short tail: word 0 written", mem[0], 16'h7777);
        expect_eq("short tail: word 1 written", mem[1], 16'h7778);
        expect_eq("short tail: loading low at the end", loading, 0);

        if (errors == 0) $display("PASS: all %0d loader checks", checks);
        else             $display("FAILED: %0d error(s)", errors);
        $finish;
    end

endmodule
