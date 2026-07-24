// -----------------------------------------------------------------------------
// axi4_slave_pkg.sv
//
// Shared constants for the AXI4 memory-mapped slave. Encodings follow the
// AMBA AXI protocol spec (ARM IHI0022C): burst types in Table 4-3, response
// codes in Table 7-1.
// -----------------------------------------------------------------------------
package axi4_slave_pkg;

    // AxBURST[1:0] burst type encoding (Table 4-3)
    localparam logic [1:0] BURST_FIXED = 2'b00;
    localparam logic [1:0] BURST_INCR  = 2'b01;
    localparam logic [1:0] BURST_WRAP  = 2'b10;
    // 2'b11 is reserved.

    // xRESP[1:0] response encoding (Table 7-1)
    localparam logic [1:0] RESP_OKAY   = 2'b00;
    localparam logic [1:0] RESP_EXOKAY = 2'b01;  // exclusive ok (not used here)
    localparam logic [1:0] RESP_SLVERR = 2'b10;
    localparam logic [1:0] RESP_DECERR = 2'b11;

endpackage
