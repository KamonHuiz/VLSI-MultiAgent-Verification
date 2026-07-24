// -----------------------------------------------------------------------------
// axi4_addr_gen.sv
//
// Per-beat burst address generator for one AXI transaction. Implements the
// address arithmetic from the AMBA AXI spec (IHI0022C) section 4.5:
//
//   Number_Bytes   = 2^SIZE
//   Aligned_Address = INT(Start_Address / Number_Bytes) * Number_Bytes
//   INCR : Address_N = Aligned_Address + (N-1) * Number_Bytes
//   WRAP : as INCR, but wraps at Wrap_Boundary
//          Wrap_Boundary = INT(Start / (Number_Bytes*Len)) * (Number_Bytes*Len)
//   FIXED: address is constant for every beat
//
// `load` captures a new transaction (SIZE/LEN/BURST + start address); `step`
// advances to the next beat. `beat_addr` is the aligned address of the current
// beat — the memory word index is derived from it upstream.
// -----------------------------------------------------------------------------
module axi4_addr_gen
    import axi4_slave_pkg::*;
#(
    parameter int ADDR_WIDTH = 32
) (
    input  logic                  clk,
    input  logic                  rst_n,

    input  logic                  load,        // capture a new transaction
    input  logic [ADDR_WIDTH-1:0] start_addr,
    input  logic [2:0]            size,        // AxSIZE
    input  logic [7:0]            len,         // AxLEN (beats-1)
    input  logic [1:0]            burst,       // AxBURST

    input  logic                  step,        // advance to next beat
    output logic [ADDR_WIDTH-1:0] beat_addr
);

    logic [ADDR_WIDTH-1:0] cur_q;
    logic [1:0]            burst_q;
    logic [ADDR_WIDTH-1:0] nbytes_q;     // Number_Bytes = 2^SIZE
    logic [ADDR_WIDTH-1:0] wrap_mask_q;  // (Number_Bytes * Burst_Length) - 1

    assign beat_addr = cur_q;

    // Combinational helpers for the load cycle.
    logic [ADDR_WIDTH-1:0] nbytes_c;
    logic [ADDR_WIDTH-1:0] total_bytes_c;
    logic [ADDR_WIDTH-1:0] aligned_c;

    always_comb begin
        nbytes_c      = ({{(ADDR_WIDTH-1){1'b0}}, 1'b1} << size);           // 2^SIZE
        total_bytes_c = (({{(ADDR_WIDTH-8){1'b0}}, len} + 1'b1) << size);   // Nbytes * (len+1)
        aligned_c     = start_addr & ~(nbytes_c - 1'b1);
    end

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            cur_q       <= '0;
            burst_q     <= BURST_INCR;
            nbytes_q    <= '0;
            wrap_mask_q <= '0;
        end else if (load) begin
            cur_q       <= aligned_c;
            burst_q     <= burst;
            nbytes_q    <= nbytes_c;
            wrap_mask_q <= total_bytes_c - 1'b1;
        end else if (step) begin
            unique case (burst_q)
                BURST_INCR:
                    cur_q <= cur_q + nbytes_q;
                BURST_WRAP:
                    // keep the high bits, wrap the low (total_bytes) window
                    cur_q <= (cur_q & ~wrap_mask_q) |
                             ((cur_q + nbytes_q) & wrap_mask_q);
                default: // BURST_FIXED (and reserved) -> address unchanged
                    cur_q <= cur_q;
            endcase
        end
    end

endmodule
