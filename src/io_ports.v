// Pin ports for the protocol emulator CPU (step 2.2)
//
// Port map (5-bit port numbers):
//   0  PIN_IN    read   ui_in[7:0]
//   1  UIO_IN    read   uio_in[7:0]
//   2  POUT      r/w    drives uo_out[7:0]
//   3  UIO_OUT   r/w    drives uio_out[7:0] where the pin is an output
//   4  UIO_DIR   r/w    uio_oe[7:0], 1 = pin is an output
//   5 to 31             reserved for helpers; reads return 0, writes ignored
//
// All registers reset to 0, so every pin starts as an input and every
// output starts low.

`default_nettype none

module io_ports (
    input  wire       clk,
    input  wire       rst_n,

    // Port bus from the CPU
    input  wire [4:0] addr,
    input  wire       we,
    input  wire [7:0] wdata,
    output reg  [7:0] rdata,

    // Tiny Tapeout pins
    input  wire [7:0] ui_in,
    input  wire [7:0] uio_in,
    output wire [7:0] uo_out,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe
);

    localparam P_PIN_IN   = 5'd0;
    localparam P_UIO_IN   = 5'd1;
    localparam P_POUT     = 5'd2;
    localparam P_UIO_OUT  = 5'd3;
    localparam P_UIO_DIR  = 5'd4;

    // Input synchronizers. The pins can change at any moment, and a raw pin that
    // reaches SKIPB would decide the next value of every copy of the PC at once: near
    // a clock edge some copies could see the old level and some the new one. Two
    // flip-flops per pin make every reader see the same, settled value. A read in
    // cycle k returns the pins as they were in cycle k-2. No reset is needed: the CPU
    // is held in reset for many cycles while a program loads.
    (* keep = "true" *) reg [7:0] ui_s1, ui_s2;
    (* keep = "true" *) reg [7:0] uio_s1, uio_s2;
    always @(posedge clk) begin
        ui_s1  <= ui_in;
        ui_s2  <= ui_s1;
        uio_s1 <= uio_in;
        uio_s2 <= uio_s1;
    end

    reg [7:0] pout;
    reg [7:0] uout;
    reg [7:0] udir;

    always @* begin
        case (addr)
            P_PIN_IN:  rdata = ui_s2;
            P_UIO_IN:  rdata = uio_s2;
            P_POUT:    rdata = pout;
            P_UIO_OUT: rdata = uout;
            P_UIO_DIR: rdata = udir;
            default:   rdata = 8'd0;
        endcase
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            pout <= 8'd0;
            uout <= 8'd0;
            udir <= 8'd0;
        end else if (we) begin
            case (addr)
                P_POUT:    pout <= wdata;
                P_UIO_OUT: uout <= wdata;
                P_UIO_DIR: udir <= wdata;
                default: ;
            endcase
        end
    end

    assign uo_out  = pout;
    assign uio_out = uout;
    assign uio_oe  = udir;

endmodule

`default_nettype wire
