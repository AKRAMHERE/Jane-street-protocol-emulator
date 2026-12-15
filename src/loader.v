// Program loader (step 5.1)
//
// Loads the 128-word instruction memory through three input pins, so the chip
// can be reprogrammed after fabrication:
//
//   boot_en    high while a program is being loaded
//   boot_clk   one bit is taken on every rising edge
//   boot_data  the bit, most significant bit of each 16-bit word first
//
// Rules:
//   * Words go to addresses 0, 1, 2, ... in order. Every time boot_en goes high
//     the address starts again at 0.
//   * While loading, `loading` is high and the owner of this module holds the CPU
//     in reset. When boot_en falls, the CPU starts at address 0.
//   * A word that is not complete when boot_en falls (fewer than 16 bits) is dropped.
//   * Words after the 128th are ignored, so a long stream cannot overwrite word 0.
//   * Memory that was not written keeps its old contents. After power-up that is
//     undefined, so the host sends a full 128-word image (tools/boot.py pads it).
//   * The three pins are asynchronous. Each goes through a two-flop synchronizer.
//     Keep boot_clk low when idle, change boot_data while boot_clk is low, and keep
//     both phases of boot_clk at least 2 clk cycles long (boot_clk <= clk / 4).
//   * Keep boot_en high for at least 3 clk cycles after the last rising edge of
//     boot_clk, so the last word is written before the CPU starts.
//
// The CPU may still run for up to 3 clk cycles after boot_en rises (synchronizer plus the
// reset register); the reset then clears everything it did, so the host need not care.
//
// Timing: a word reaches the memory 3 clk cycles after the rising edge of boot_clk
// that carries its last bit (2 for the synchronizer, 1 for the output register).

`default_nettype none

module loader (
    input  wire        clk,
    input  wire        rst_n,

    input  wire        boot_clk,
    input  wire        boot_data,
    input  wire        boot_en,

    // Instruction memory write port (connects to cpu.v)
    output reg         imem_we,
    output reg  [6:0]  imem_waddr,
    output reg  [15:0] imem_wdata,

    output wire        loading      // 1 while the CPU must be held in reset
);

    reg [1:0]  en_s, clk_s, dat_s;  // synchronizers
    reg        clk_q;               // previous value of the synchronized boot_clk
    reg [14:0] shreg;               // the first 15 bits of the word being received
    reg [3:0]  bitcnt;              // bits of the current word received so far
    reg [7:0]  addr;                // words written so far; 128 means memory is full

    wire en   = en_s[1];
    wire rise = clk_s[1] && !clk_q;

    assign loading = en || imem_we;

    always @(posedge clk) begin
        if (!rst_n) begin
            en_s       <= 2'b00;
            clk_s      <= 2'b00;
            dat_s      <= 2'b00;
            clk_q      <= 1'b0;
            shreg      <= 15'd0;
            bitcnt     <= 4'd0;
            addr       <= 8'd0;
            imem_we    <= 1'b0;
            imem_waddr <= 7'd0;
            imem_wdata <= 16'd0;
        end else begin
            en_s   <= {en_s[0],  boot_en};
            clk_s  <= {clk_s[0], boot_clk};
            dat_s  <= {dat_s[0], boot_data};
            clk_q  <= clk_s[1];
            imem_we <= 1'b0;

            if (!en) begin
                bitcnt <= 4'd0;
                addr   <= 8'd0;
            end else if (rise) begin
                shreg <= {shreg[13:0], dat_s[1]};
                if (bitcnt == 4'd15) begin
                    bitcnt <= 4'd0;
                    if (!addr[7]) begin
                        imem_we    <= 1'b1;
                        imem_waddr <= addr[6:0];
                        imem_wdata <= {shreg, dat_s[1]};
                        addr       <= addr + 8'd1;
                    end
                end else begin
                    bitcnt <= bitcnt + 4'd1;
                end
            end
        end
    end

endmodule

`default_nettype wire
