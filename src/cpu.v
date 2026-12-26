// Protocol emulator CPU core, steps 2.1 to 2.3
//
// Implemented: NOP, HALT, RET, LDI, ADD, SUB, AND, OR, XOR, CMP, MOV, SHL,
// SHR, IN, OUT, SETB, CLRB, SKIPB, WAIT, DJNZ, JMP, BZ, BNZ, BC, CALL.
// Opcodes 0xD to 0xF are reserved and act as NOP.
//
// Control flow details:
//   WAIT n   takes exactly n cycles in total; n = 0 behaves like n = 1.
//   DJNZ     decrements rd, then jumps if the new value is not zero.
//            rd = 0 on entry wraps to 255, so the loop runs 256 times.
//            The flags are not changed.
//   BZ/BNZ/BC  condition 3 is reserved and never jumps.
//   CALL/RET   4-entry return stack. There is no overflow or underflow
//            check: nesting deeper than 4 calls overwrites the oldest
//            return address.
//
// Encoding: see the Encoding tab of the pin map spreadsheet.
// Timing: one instruction per clock cycle.
//
// Port bus: the CPU talks to pins and helpers through one 5-bit port bus.
// Reads are combinational (io_rdata follows io_addr in the same cycle),
// writes land on the clock edge. Any module that implements the bus
// (io_ports.v now, helpers later) can be plugged in.

`default_nettype none

module cpu #(
    // Number of PC copies used only for the instruction fetch. Must be 1, 2,
    // 4, 8 or 16. Each copy drives 16/PC_COPIES instruction bits, so each PC
    // flop sees a smaller load and the tool needs a shallower buffer tree.
    parameter PC_COPIES = 16
) (
    input  wire        clk,
    input  wire        rst_n,

    // Instruction memory write port (the program loader drives this later)
    input  wire        imem_we,
    input  wire [7:0]  imem_waddr,
    input  wire [15:0] imem_wdata,

    // Port bus
    output wire [4:0]  io_addr,
    output wire        io_we,
    output reg  [7:0]  io_wdata,
    input  wire [7:0]  io_rdata,

    // Debug and test outputs
    output wire [7:0]  pc_o,
    output wire        halted_o,
    output wire        flag_z_o,
    output wire        flag_c_o,
    output wire [63:0] regs_o        // R7 in [63:56] down to R0 in [7:0]
);

    // ---------------------------------------------------------------
    // State
    // ---------------------------------------------------------------
    reg [7:0]  pc;
    reg [7:0]  regs [0:7];
    reg        flag_z;
    reg        flag_c;
    reg        halted;
    // Program memory as one flat vector (word a = imem[16*a +: 16]). A flat vector, not an array,
    // so synthesis builds the read mux itself and adds no extra address-register flops.
    reg [4095:0] imem;
    reg [7:0]  wait_left;         // cycles still to wait inside a WAIT
    reg [7:0]  stack [0:3];       // return addresses
    reg [1:0]  sp;                // next free stack entry (wraps)

    // PC copies for fetch. pc stays the architectural PC (stack, debug, SKIPB);
    // pcf[8*k +: 8] is copy k and only drives the read mux of its instruction
    // bits. Each copy computes its own next value from its own state, so
    // synthesis cannot merge the copies back into one.
    reg [8*PC_COPIES-1:0] pcf;

    // ---------------------------------------------------------------
    // Fetch and decode
    // ---------------------------------------------------------------
    localparam SLICE = 16 / PC_COPIES;
    wire [15:0] instr;
    genvar g;
    generate
        for (g = 0; g < PC_COPIES; g = g + 1) begin : g_fetch
            assign instr[SLICE*g +: SLICE] = imem[{pcf[8*g +: 8], 4'b0000} + SLICE*g +: SLICE];
        end
    endgenerate

    wire [3:0]  op   = instr[15:12];
    wire [2:0]  rd   = instr[11:9];
    wire [2:0]  rs   = instr[8:6];
    wire [2:0]  func = instr[5:3];
    wire [7:0]  imm8 = instr[7:0];
    wire        shr  = instr[0];
    wire [3:0]  misc = instr[3:0];

    wire [7:0] a = regs[rd];
    wire [7:0] b = regs[rs];

    localparam OP_SYS   = 4'h0;
    localparam OP_LDI   = 4'h1;
    localparam OP_ALU   = 4'h2;
    localparam OP_SHIFT = 4'h3;
    localparam OP_IN    = 4'h4;
    localparam OP_OUT   = 4'h5;
    localparam OP_BIT   = 4'h6;   // SETB, CLRB
    localparam OP_SKIPB = 4'h7;
    localparam OP_WAIT  = 4'h8;
    localparam OP_DJNZ  = 4'h9;
    localparam OP_JMP   = 4'hA;
    localparam OP_BR    = 4'hB;   // BZ, BNZ, BC
    localparam OP_CALL  = 4'hC;

    // ---------------------------------------------------------------
    // Port bus
    // ---------------------------------------------------------------
    wire running = rst_n && !halted;

    // OUT, SETB and CLRB write a port. IN and SKIPB only read it.
    assign io_addr = instr[4:0];
    assign io_we   = running && (op == OP_OUT || op == OP_BIT);

    wire [2:0] bit_n    = instr[10:8];
    wire [7:0] bit_mask = 8'd1 << bit_n;

    always @* begin
        if (op == OP_BIT)
            io_wdata = instr[11] ? (io_rdata |  bit_mask)    // SETB
                                 : (io_rdata & ~bit_mask);   // CLRB
        else
            io_wdata = a;                                    // OUT: rs is in [11:9]
    end

    // SKIPB: skip the next instruction if the tested bit equals level
    wire skip_taken = (op == OP_SKIPB) && (io_rdata[bit_n] == instr[11]);

    // ---------------------------------------------------------------
    // Jumps and branches
    // ---------------------------------------------------------------
    wire [7:0] target = instr[7:0];

    reg br_taken;
    always @* begin
        case (instr[11:10])
            2'd0:    br_taken = flag_z;      // BZ
            2'd1:    br_taken = !flag_z;     // BNZ
            2'd2:    br_taken = flag_c;      // BC
            default: br_taken = 1'b0;        // reserved
        endcase
    end

    wire [7:0] djnz_new = a - 8'd1;

    // What happens to the PC this cycle. Chosen once, applied to every copy.
    localparam [2:0] PC_HOLD = 3'd0;
    localparam [2:0] PC_INC1 = 3'd1;
    localparam [2:0] PC_INC2 = 3'd2;
    localparam [2:0] PC_TGT  = 3'd3;
    localparam [2:0] PC_RET  = 3'd4;
    localparam [2:0] PC_ZERO = 3'd5;

    wire [7:0] ret_addr = stack[sp - 2'd1];

    function [7:0] pc_next;
        input [2:0] sel;
        input [7:0] cur;
        input [7:0] tgt;
        input [7:0] ret;
        begin
            case (sel)
                PC_INC1: pc_next = cur + 8'd1;
                PC_INC2: pc_next = cur + 8'd2;
                PC_TGT:  pc_next = tgt;
                PC_RET:  pc_next = ret;
                PC_ZERO: pc_next = 8'd0;
                default: pc_next = cur;          // PC_HOLD
            endcase
        end
    endfunction

    // ---------------------------------------------------------------
    // ALU (opcode 0x2)
    // ---------------------------------------------------------------
    localparam F_ADD = 3'd0;
    localparam F_SUB = 3'd1;
    localparam F_AND = 3'd2;
    localparam F_OR  = 3'd3;
    localparam F_XOR = 3'd4;
    localparam F_CMP = 3'd5;
    localparam F_MOV = 3'd6;

    reg [8:0] alu_out;        // bit 8 is carry (ADD) or borrow (SUB, CMP)
    reg       alu_writes_reg; // result goes back into rd
    reg       alu_sets_z;
    reg       alu_sets_c;

    always @* begin
        alu_out        = 9'd0;
        alu_writes_reg = 1'b1;
        alu_sets_z     = 1'b1;
        alu_sets_c     = 1'b0;
        case (func)
            F_ADD: begin
                alu_out    = {1'b0, a} + {1'b0, b};
                alu_sets_c = 1'b1;
            end
            F_SUB: begin
                alu_out    = {1'b0, a} - {1'b0, b};
                alu_sets_c = 1'b1;
            end
            F_AND: alu_out = {1'b0, a & b};
            F_OR:  alu_out = {1'b0, a | b};
            F_XOR: alu_out = {1'b0, a ^ b};
            F_CMP: begin
                alu_out        = {1'b0, a} - {1'b0, b};
                alu_sets_c     = 1'b1;
                alu_writes_reg = 1'b0;
            end
            F_MOV: begin
                alu_out    = {1'b0, b};
                alu_sets_z = 1'b0;      // MOV leaves the flags alone
            end
            default: begin              // func 7 is reserved: acts as NOP
                alu_writes_reg = 1'b0;
                alu_sets_z     = 1'b0;
            end
        endcase
    end

    // ---------------------------------------------------------------
    // Sequential logic
    // ---------------------------------------------------------------
    integer i;
    integer k;
    reg [2:0] pc_sel;     // temporary inside the clocked block, not a register

    always @(posedge clk) begin
        if (imem_we)
            imem[{imem_waddr, 4'b0000} +: 16] <= imem_wdata;
    end

    always @(posedge clk) begin
        pc_sel = PC_HOLD;
        if (!rst_n) begin
            pc_sel = PC_ZERO;
            flag_z <= 1'b0;
            flag_c <= 1'b0;
            halted <= 1'b0;
            wait_left <= 8'd0;
            sp     <= 2'd0;
            for (i = 0; i < 8; i = i + 1)
                regs[i] <= 8'd0;
        end else if (!halted && wait_left != 8'd0) begin
            // Inside a WAIT: count down and advance on the last cycle.
            wait_left <= wait_left - 8'd1;
            if (wait_left == 8'd1) pc_sel = PC_INC1;
        end else if (!halted) begin
            pc_sel = PC_INC1;           // default: next instruction

            case (op)
                OP_SYS: begin
                    if (misc == 4'd1) begin   // RET
                        pc_sel = PC_RET;
                        sp <= sp - 2'd1;
                    end else if (misc == 4'd2) begin   // HALT
                        halted <= 1'b1;
                        pc_sel = PC_HOLD;
                    end
                    // anything else is NOP
                end

                OP_LDI: regs[rd] <= imm8;

                OP_ALU: begin
                    if (alu_writes_reg) regs[rd] <= alu_out[7:0];
                    if (alu_sets_z)     flag_z   <= (alu_out[7:0] == 8'd0);
                    if (alu_sets_c)     flag_c   <= alu_out[8];
                end

                OP_SHIFT: begin
                    if (shr) begin
                        regs[rd] <= {1'b0, a[7:1]};
                        flag_c   <= a[0];
                    end else begin
                        regs[rd] <= {a[6:0], 1'b0};
                        flag_c   <= a[7];
                    end
                end

                OP_IN: regs[rd] <= io_rdata;

                // OUT, SETB and CLRB write through the port bus (io_we).
                OP_OUT, OP_BIT: ;

                OP_SKIPB: begin
                    if (skip_taken) pc_sel = PC_INC2;
                end

                OP_WAIT: begin
                    if (imm8 > 8'd1) begin    // n <= 1 behaves like NOP
                        wait_left <= imm8 - 8'd1;
                        pc_sel = PC_HOLD;     // stay on the WAIT
                    end
                end

                OP_DJNZ: begin
                    regs[rd] <= djnz_new;
                    if (djnz_new != 8'd0) pc_sel = PC_TGT;
                end

                OP_JMP: pc_sel = PC_TGT;

                OP_BR: begin
                    if (br_taken) pc_sel = PC_TGT;
                end

                OP_CALL: begin
                    stack[sp] <= pc + 8'd1;
                    sp        <= sp + 2'd1;
                    pc_sel    = PC_TGT;
                end

                default: ;                    // 0xD to 0xF: reserved, NOP
            endcase
        end

        pc <= pc_next(pc_sel, pc, target, ret_addr);
        for (k = 0; k < PC_COPIES; k = k + 1)
            pcf[8*k +: 8] <= pc_next(pc_sel, pcf[8*k +: 8], target, ret_addr);
    end

    // ---------------------------------------------------------------
    // Debug outputs
    // ---------------------------------------------------------------
    assign pc_o     = pc;
    assign halted_o = halted;
    assign flag_z_o = flag_z;
    assign flag_c_o = flag_c;
    assign regs_o   = {regs[7], regs[6], regs[5], regs[4],
                       regs[3], regs[2], regs[1], regs[0]};

endmodule

`default_nettype wire
