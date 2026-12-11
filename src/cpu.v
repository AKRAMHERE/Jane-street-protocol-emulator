// Protocol emulator CPU core, step 2.1
//
// Implemented here: program counter, instruction memory, register file,
// ALU, flags, and the instructions NOP, HALT, LDI, ADD, SUB, AND, OR, XOR,
// CMP, MOV, SHL, SHR.
// Opcodes 0x4 to 0xD (I/O, WAIT, branches, CALL, RET) are decoded as NOP
// until steps 2.2 and 2.3.
//
// Encoding: see the Encoding tab of the pin map spreadsheet.
// Timing: one instruction per clock cycle.

`default_nettype none

module cpu (
    input  wire        clk,
    input  wire        rst_n,

    // Instruction memory write port (the program loader drives this later)
    input  wire        imem_we,
    input  wire [6:0]  imem_waddr,
    input  wire [15:0] imem_wdata,

    // Debug and test outputs
    output wire [6:0]  pc_o,
    output wire        halted_o,
    output wire        flag_z_o,
    output wire        flag_c_o,
    output wire [63:0] regs_o        // R7 in [63:56] down to R0 in [7:0]
);

    // ---------------------------------------------------------------
    // State
    // ---------------------------------------------------------------
    reg [6:0]  pc;
    reg [7:0]  regs [0:7];
    reg        flag_z;
    reg        flag_c;
    reg        halted;
    reg [15:0] imem [0:127];

    // ---------------------------------------------------------------
    // Fetch and decode
    // ---------------------------------------------------------------
    wire [15:0] instr = imem[pc];

    wire [3:0]  op   = instr[15:12];
    wire [2:0]  rd   = instr[11:9];
    wire [2:0]  rs   = instr[8:6];
    wire [2:0]  func = instr[5:3];
    wire [7:0]  imm8 = instr[7:0];
    wire        shr  = instr[0];
    wire [3:0]  misc = instr[3:0];

    wire [7:0] a = regs[rd];
    wire [7:0] b = regs[rs];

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

    always @(posedge clk) begin
        if (imem_we)
            imem[imem_waddr] <= imem_wdata;
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            pc     <= 7'd0;
            flag_z <= 1'b0;
            flag_c <= 1'b0;
            halted <= 1'b0;
            for (i = 0; i < 8; i = i + 1)
                regs[i] <= 8'd0;
        end else if (!halted) begin
            pc <= pc + 7'd1;            // default: next instruction

            case (op)
                4'h0: begin
                    if (misc == 4'd2) begin   // HALT
                        halted <= 1'b1;
                        pc     <= pc;
                    end
                    // NOP (and RET until step 2.3) fall through
                end

                4'h1: regs[rd] <= imm8;       // LDI

                4'h2: begin                   // ALU register to register
                    if (alu_writes_reg) regs[rd] <= alu_out[7:0];
                    if (alu_sets_z)     flag_z   <= (alu_out[7:0] == 8'd0);
                    if (alu_sets_c)     flag_c   <= alu_out[8];
                end

                4'h3: begin                   // SHL, SHR
                    if (shr) begin
                        regs[rd] <= {1'b0, a[7:1]};
                        flag_c   <= a[0];
                    end else begin
                        regs[rd] <= {a[6:0], 1'b0};
                        flag_c   <= a[7];
                    end
                end

                default: ;                    // 0x4 to 0xF: NOP for now
            endcase
        end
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
