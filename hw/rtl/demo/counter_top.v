// =============================================================================
// NanoChip v1.2 Demo DUT — 8-bit Counter with Enable and Overflow
// =============================================================================
// Pure Verilog-2001 — guaranteed 100% iverilog compatible.
//
// Signals:
//   clk       (input)  — System clock
//   rst_n     (input)  — Active-low synchronous reset
//   en        (input)  — Count enable
//   count     (output) — 8-bit counter value [7:0]
//   overflow  (output) — Asserts when counter wraps from 0xFF → 0x00
// =============================================================================

module counter_top (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       en,
    output reg  [7:0] count,
    output reg        overflow
);

    always @(posedge clk) begin
        if (!rst_n) begin
            count    <= 8'd0;
            overflow <= 1'b0;
        end else if (en) begin
            if (count == 8'hFF) begin
                count    <= 8'd0;
                overflow <= 1'b1;
            end else begin
                count    <= count + 8'd1;
                overflow <= 1'b0;
            end
        end else begin
            overflow <= 1'b0;
        end
    end

endmodule
