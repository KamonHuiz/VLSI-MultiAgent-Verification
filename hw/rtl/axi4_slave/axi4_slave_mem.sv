// -----------------------------------------------------------------------------
// axi4_slave_mem.sv
//
// Behavioural memory behind the AXI slave: a 1-write / 1-read port array of
// DATA_WIDTH-wide words. Writes are synchronous with per-byte write strobes;
// reads are asynchronous (combinational) so the read datapath stays simple.
//
// For synthesis this would map to a byte-enabled block RAM; here it is a plain
// model good enough to bring up and verify the AXI logic.
// -----------------------------------------------------------------------------
module axi4_slave_mem #(
    parameter int DATA_WIDTH = 32,
    parameter int DEPTH      = 1024,
    parameter int IDX_WIDTH  = $clog2(DEPTH)
) (
    input  logic                    clk,

    // Write port (synchronous, byte-strobed)
    input  logic                    we,
    input  logic [IDX_WIDTH-1:0]    waddr,
    input  logic [DATA_WIDTH-1:0]   wdata,
    input  logic [DATA_WIDTH/8-1:0] wstrb,

    // Read port (asynchronous)
    input  logic [IDX_WIDTH-1:0]    raddr,
    output logic [DATA_WIDTH-1:0]   rdata
);

    localparam int NBYTES = DATA_WIDTH/8;

    logic [DATA_WIDTH-1:0] mem [0:DEPTH-1];

    // Synchronous, per-byte write.
    always_ff @(posedge clk) begin
        if (we) begin
            for (int b = 0; b < NBYTES; b++) begin
                if (wstrb[b])
                    mem[waddr][b*8 +: 8] <= wdata[b*8 +: 8];
            end
        end
    end

    // Asynchronous read.
    assign rdata = mem[raddr];

endmodule
