// -----------------------------------------------------------------------------
// axi4_slave_read.sv
//
// Read engine: handles the AR (read address) and R (read data) channels for one
// outstanding read at a time.
//
//   AR accepted -> stream R beats (data fetched from memory, address stepped
//   per beat by axi4_addr_gen), asserting RLAST on the final beat and setting
//   RID = ARID. RRESP is OKAY per beat, or SLVERR for any beat that addresses
//   outside the memory.
//
// Simplifications (documented, not bugs): single outstanding read; asynchronous
// memory read (data available the same cycle); AxLOCK / AxCACHE / AxPROT
// accepted and ignored.
// -----------------------------------------------------------------------------
module axi4_slave_read
    import axi4_slave_pkg::*;
#(
    parameter int ADDR_WIDTH = 32,
    parameter int DATA_WIDTH = 32,
    parameter int ID_WIDTH   = 4,
    parameter int MEM_DEPTH   = 1024
) (
    input  logic                    clk,
    input  logic                    rst_n,

    // Read address channel (AR)
    input  logic [ID_WIDTH-1:0]     arid,
    input  logic [ADDR_WIDTH-1:0]   araddr,
    input  logic [7:0]              arlen,
    input  logic [2:0]              arsize,
    input  logic [1:0]              arburst,
    input  logic                    arvalid,
    output logic                    arready,

    // Read data channel (R)
    output logic [ID_WIDTH-1:0]     rid,
    output logic [DATA_WIDTH-1:0]   rdata,
    output logic [1:0]              rresp,
    output logic                    rlast,
    output logic                    rvalid,
    input  logic                    rready,

    // Memory read port
    output logic [$clog2(MEM_DEPTH)-1:0] mem_raddr,
    input  logic [DATA_WIDTH-1:0]   mem_rdata
);

    localparam int OFFSET    = $clog2(DATA_WIDTH/8);
    localparam int IDX_WIDTH = $clog2(MEM_DEPTH);
    localparam logic [ADDR_WIDTH-1:0] DEPTH_V = MEM_DEPTH;   // depth as a vector

    typedef enum logic { R_IDLE, R_DATA } rstate_e;
    rstate_e state_q;

    logic [ID_WIDTH-1:0] arid_q;
    logic [7:0]          beat_cnt_q;   // remaining beats after the current one

    // Address generator for this transaction.
    logic                  ag_load, ag_step;
    logic [ADDR_WIDTH-1:0] beat_addr;

    axi4_addr_gen #(.ADDR_WIDTH(ADDR_WIDTH)) u_addr_gen (
        .clk        (clk),
        .rst_n      (rst_n),
        .load       (ag_load),
        .start_addr (araddr),
        .size       (arsize),
        .len        (arlen),
        .burst      (arburst),
        .step       (ag_step),
        .beat_addr  (beat_addr)
    );

    // Word index + range check.
    logic [ADDR_WIDTH-1:0] word_index;
    logic                  out_of_range;
    assign word_index   = beat_addr >> OFFSET;
    assign out_of_range = (word_index >= DEPTH_V);

    // Handshakes.
    wire ar_hs = arvalid & arready;
    wire r_hs  = rvalid  & rready;

    // Channel outputs.
    assign arready = (state_q == R_IDLE);
    assign rvalid  = (state_q == R_DATA);
    assign rid     = arid_q;
    assign rdata   = mem_rdata;
    assign rresp   = out_of_range ? RESP_SLVERR : RESP_OKAY;
    assign rlast   = (state_q == R_DATA) & (beat_cnt_q == 8'd0);

    // Memory read port.
    assign mem_raddr = word_index[IDX_WIDTH-1:0];

    // Address-generator control.
    assign ag_load = ar_hs;
    assign ag_step = (state_q == R_DATA) & r_hs;

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            state_q    <= R_IDLE;
            arid_q     <= '0;
            beat_cnt_q <= '0;
        end else begin
            unique case (state_q)
                R_IDLE: begin
                    if (ar_hs) begin
                        arid_q     <= arid;
                        beat_cnt_q <= arlen;
                        state_q    <= R_DATA;
                    end
                end
                R_DATA: begin
                    if (r_hs) begin
                        if (beat_cnt_q == 8'd0) begin
                            state_q <= R_IDLE;      // last beat just accepted
                        end else begin
                            beat_cnt_q <= beat_cnt_q - 8'd1;
                        end
                    end
                end
                default: state_q <= R_IDLE;
            endcase
        end
    end

endmodule
