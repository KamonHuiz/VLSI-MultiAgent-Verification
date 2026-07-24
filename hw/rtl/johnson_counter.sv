// -----------------------------------------------------------------------------
// johnson_counter.sv
//
// A parameterizable N-bit Johnson (twisted-ring) counter.
//
// Behaviour:
//   - Synchronous, active-low reset (rst_n) clears the counter to all-zeros.
//   - On every rising clock edge (when enabled) the register shifts left and the
//     INVERTED most-significant bit is fed back into the least-significant bit:
//         q <= { q[WIDTH-2:0], ~q[WIDTH-1] }
//   - This produces a 2*WIDTH state sequence in which exactly one bit toggles
//     per cycle, e.g. for WIDTH=4:
//         0000 -> 0001 -> 0011 -> 0111 -> 1111 -> 1110 -> 1100 -> 1000 -> 0000 ...
//
// This module is intentionally simple: it is the DUT used to smoke-test the
// QuestaSim flow and the SystemVerilog/SVA verification setup for the repo.
// -----------------------------------------------------------------------------
module johnson_counter #(
    parameter int WIDTH = 4
) (
    input  logic             clk,
    input  logic             rst_n,   // active-low synchronous reset
    input  logic             en,      // count enable
    output logic [WIDTH-1:0] q
);

    always_ff @(posedge clk) begin
        if (!rst_n)
            q <= '0;
        else if (en)
            q <= {q[WIDTH-2:0], ~q[WIDTH-1]};
    end

endmodule
