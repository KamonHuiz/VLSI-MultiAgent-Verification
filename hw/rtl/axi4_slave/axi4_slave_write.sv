// -----------------------------------------------------------------------------
// axi4_slave_write.sv
//
// Write engine: handles the AW (write address), W (write data) and B (write
// response) channels for one outstanding write at a time.
//
//   AW accepted -> stream W beats (byte-strobed into memory, address stepped
//   per beat by axi4_addr_gen) -> after the last beat, issue a single B
//   response reflecting AWID, with OKAY, or SLVERR if any beat addressed
//   outside the memory.
//
// Simplifications (documented, not bugs): single outstanding write; AxLOCK /
// AxCACHE / AxPROT accepted and ignored; termination is driven by the beat
// counter (WLAST is not separately checked here).
// -----------------------------------------------------------------------------
module axi4_slave_write
    import axi4_slave_pkg::*;
#(
    parameter int ADDR_WIDTH = 32,
    parameter int DATA_WIDTH = 32,
    parameter int ID_WIDTH   = 4,
    parameter int MEM_DEPTH   = 1024
) (
    input  logic                    clk,
    input  logic                    rst_n,

    // Write address channel (AW)
    input  logic [ID_WIDTH-1:0]     awid,
    input  logic [ADDR_WIDTH-1:0]   awaddr,
    input  logic [7:0]              awlen,
    input  logic [2:0]              awsize,
    input  logic [1:0]              awburst,
    input  logic                    awvalid,
    output logic                    awready,

    // Write data channel (W)
    input  logic [DATA_WIDTH-1:0]   wdata,
    input  logic [DATA_WIDTH/8-1:0] wstrb,
    input  logic                    wlast,
    input  logic                    wvalid,
    output logic                    wready,

    // Write response channel (B)
    output logic [ID_WIDTH-1:0]     bid,
    output logic [1:0]              bresp,
    output logic                    bvalid,
    input  logic                    bready,

    // Memory write port
    output logic                    mem_we,
    output logic [$clog2(MEM_DEPTH)-1:0] mem_waddr,
    output logic [DATA_WIDTH-1:0]   mem_wdata,
    output logic [DATA_WIDTH/8-1:0] mem_wstrb
);

    localparam int OFFSET    = $clog2(DATA_WIDTH/8);   // byte-offset bits
    localparam int IDX_WIDTH = $clog2(MEM_DEPTH);
    localparam logic [ADDR_WIDTH-1:0] DEPTH_V = MEM_DEPTH;   // depth as a vector

    typedef enum logic [1:0] { W_IDLE, W_DATA, W_RESP } wstate_e;
    wstate_e state_q;

    logic [ID_WIDTH-1:0] awid_q;
    logic [7:0]          beat_cnt_q;   // remaining beats after the current one
    logic                err_q;        // sticky SLVERR flag

    // Address generator for this transaction.
    logic                  ag_load, ag_step;
    logic [ADDR_WIDTH-1:0] beat_addr;

    axi4_addr_gen #(.ADDR_WIDTH(ADDR_WIDTH)) u_addr_gen (
        .clk        (clk),
        .rst_n      (rst_n),
        .load       (ag_load),
        .start_addr (awaddr),
        .size       (awsize),
        .len        (awlen),
        .burst      (awburst),
        .step       (ag_step),
        .beat_addr  (beat_addr)
    );

    // Word index + range check.
    logic [ADDR_WIDTH-1:0] word_index;
    logic                  out_of_range;
    assign word_index   = beat_addr >> OFFSET;
    assign out_of_range = (word_index >= DEPTH_V);

    // Handshakes.
    wire aw_hs = awvalid & awready;
    wire w_hs  = wvalid  & wready;

    // Channel outputs.
    assign awready = (state_q == W_IDLE);
    assign wready  = (state_q == W_DATA);
    assign bvalid  = (state_q == W_RESP);
    assign bid     = awid_q;
    assign bresp   = err_q ? RESP_SLVERR : RESP_OKAY;

    // Memory write port.
    assign mem_we    = (state_q == W_DATA) & w_hs & ~out_of_range;
    assign mem_waddr = word_index[IDX_WIDTH-1:0];
    assign mem_wdata = wdata;
    assign mem_wstrb = wstrb;

    // Address-generator control.
    assign ag_load = aw_hs;
    assign ag_step = (state_q == W_DATA) & w_hs;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state_q    <= W_IDLE;
            awid_q     <= '0;
            beat_cnt_q <= '0;
            err_q      <= 1'b0;
        end else begin
            unique case (state_q)
                W_IDLE: begin
                    if (aw_hs) begin
                        awid_q     <= awid;
                        beat_cnt_q <= awlen;
                        err_q      <= 1'b0;
                        state_q    <= W_DATA;
                    end
                end
                W_DATA: begin
                    if (w_hs) begin
                        err_q <= err_q | out_of_range;
                        if (beat_cnt_q == 8'd0) begin
                            state_q <= W_RESP;      // last beat just accepted
                        end else begin
                            beat_cnt_q <= beat_cnt_q - 8'd1;
                        end
                    end
                end
                W_RESP: begin
                    if (bready) state_q <= W_IDLE;
                end
                default: state_q <= W_IDLE;
            endcase
        end
    end

endmodule
