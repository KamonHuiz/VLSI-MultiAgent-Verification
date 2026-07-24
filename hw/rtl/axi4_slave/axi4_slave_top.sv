// -----------------------------------------------------------------------------
// axi4_slave_top.sv
//
// Top level of the AXI4 memory-mapped slave. Exposes a full AXI4 slave port
// (industry-style s_axi_* naming) and wires together:
//
//   * register slices (skid buffers) on the AW and AR address channels
//   * the write engine (AW/W/B)  and read engine (AR/R)
//   * a shared 1-write / 1-read behavioural memory
//
// Supports INCR / WRAP / FIXED bursts, AxSIZE narrow transfers, WSTRB
// byte-enables, ID reflection, and OKAY / SLVERR responses. Single outstanding
// transaction per direction (read and write may run concurrently).
//
// AxLOCK / AxCACHE / AxPROT are accepted but ignored (typical for a simple SRAM
// slave). QoS / REGION are not implemented — see the RTL context doc.
// -----------------------------------------------------------------------------
module axi4_slave_top
    import axi4_slave_pkg::*;
#(
    parameter int ADDR_WIDTH = 32,
    parameter int DATA_WIDTH = 32,
    parameter int ID_WIDTH   = 4,
    parameter int MEM_DEPTH  = 1024      // number of DATA_WIDTH-wide words
) (
    input  logic                    aclk,
    input  logic                    aresetn,   // active-low reset

    // ---- Write address channel (AW) ----
    input  logic [ID_WIDTH-1:0]     s_axi_awid,
    input  logic [ADDR_WIDTH-1:0]   s_axi_awaddr,
    input  logic [7:0]              s_axi_awlen,
    input  logic [2:0]              s_axi_awsize,
    input  logic [1:0]              s_axi_awburst,
    input  logic                    s_axi_awlock,
    input  logic [3:0]              s_axi_awcache,
    input  logic [2:0]              s_axi_awprot,
    input  logic                    s_axi_awvalid,
    output logic                    s_axi_awready,

    // ---- Write data channel (W) ----
    input  logic [DATA_WIDTH-1:0]   s_axi_wdata,
    input  logic [DATA_WIDTH/8-1:0] s_axi_wstrb,
    input  logic                    s_axi_wlast,
    input  logic                    s_axi_wvalid,
    output logic                    s_axi_wready,

    // ---- Write response channel (B) ----
    output logic [ID_WIDTH-1:0]     s_axi_bid,
    output logic [1:0]              s_axi_bresp,
    output logic                    s_axi_bvalid,
    input  logic                    s_axi_bready,

    // ---- Read address channel (AR) ----
    input  logic [ID_WIDTH-1:0]     s_axi_arid,
    input  logic [ADDR_WIDTH-1:0]   s_axi_araddr,
    input  logic [7:0]              s_axi_arlen,
    input  logic [2:0]              s_axi_arsize,
    input  logic [1:0]              s_axi_arburst,
    input  logic                    s_axi_arlock,
    input  logic [3:0]              s_axi_arcache,
    input  logic [2:0]              s_axi_arprot,
    input  logic                    s_axi_arvalid,
    output logic                    s_axi_arready,

    // ---- Read data channel (R) ----
    output logic [ID_WIDTH-1:0]     s_axi_rid,
    output logic [DATA_WIDTH-1:0]   s_axi_rdata,
    output logic [1:0]              s_axi_rresp,
    output logic                    s_axi_rlast,
    output logic                    s_axi_rvalid,
    input  logic                    s_axi_rready
);

    localparam int IDX_WIDTH = $clog2(MEM_DEPTH);
    // Packed payload widths for the address-channel skid buffers.
    localparam int AW_W = ID_WIDTH + ADDR_WIDTH + 8 + 3 + 2; // {id,addr,len,size,burst}

    // Note: s_axi_awlock/awcache/awprot and ar* equivalents are intentionally
    // accepted and not used by the engines (simple SRAM slave).

    // -------------------------------------------------------------------------
    // AW register slice
    // -------------------------------------------------------------------------
    logic [AW_W-1:0]       aw_m_data;
    logic                  aw_m_valid, aw_m_ready;
    logic [ID_WIDTH-1:0]   aw_id;
    logic [ADDR_WIDTH-1:0] aw_addr;
    logic [7:0]            aw_len;
    logic [2:0]            aw_size;
    logic [1:0]            aw_burst;

    axi_skid_buffer #(.WIDTH(AW_W)) u_aw_skid (
        .clk     (aclk),
        .rst_n   (aresetn),
        .s_valid (s_axi_awvalid),
        .s_ready (s_axi_awready),
        .s_data  ({s_axi_awid, s_axi_awaddr, s_axi_awlen, s_axi_awsize, s_axi_awburst}),
        .m_valid (aw_m_valid),
        .m_ready (aw_m_ready),
        .m_data  (aw_m_data)
    );
    assign {aw_id, aw_addr, aw_len, aw_size, aw_burst} = aw_m_data;

    // -------------------------------------------------------------------------
    // AR register slice
    // -------------------------------------------------------------------------
    logic [AW_W-1:0]       ar_m_data;
    logic                  ar_m_valid, ar_m_ready;
    logic [ID_WIDTH-1:0]   ar_id;
    logic [ADDR_WIDTH-1:0] ar_addr;
    logic [7:0]            ar_len;
    logic [2:0]            ar_size;
    logic [1:0]            ar_burst;

    axi_skid_buffer #(.WIDTH(AW_W)) u_ar_skid (
        .clk     (aclk),
        .rst_n   (aresetn),
        .s_valid (s_axi_arvalid),
        .s_ready (s_axi_arready),
        .s_data  ({s_axi_arid, s_axi_araddr, s_axi_arlen, s_axi_arsize, s_axi_arburst}),
        .m_valid (ar_m_valid),
        .m_ready (ar_m_ready),
        .m_data  (ar_m_data)
    );
    assign {ar_id, ar_addr, ar_len, ar_size, ar_burst} = ar_m_data;

    // -------------------------------------------------------------------------
    // Memory ports
    // -------------------------------------------------------------------------
    logic                    mem_we;
    logic [IDX_WIDTH-1:0]    mem_waddr;
    logic [DATA_WIDTH-1:0]   mem_wdata;
    logic [DATA_WIDTH/8-1:0] mem_wstrb;
    logic [IDX_WIDTH-1:0]    mem_raddr;
    logic [DATA_WIDTH-1:0]   mem_rdata;

    axi4_slave_mem #(
        .DATA_WIDTH (DATA_WIDTH),
        .DEPTH      (MEM_DEPTH)
    ) u_mem (
        .clk   (aclk),
        .we    (mem_we),
        .waddr (mem_waddr),
        .wdata (mem_wdata),
        .wstrb (mem_wstrb),
        .raddr (mem_raddr),
        .rdata (mem_rdata)
    );

    // -------------------------------------------------------------------------
    // Write engine (AW/W/B)
    // -------------------------------------------------------------------------
    axi4_slave_write #(
        .ADDR_WIDTH (ADDR_WIDTH),
        .DATA_WIDTH (DATA_WIDTH),
        .ID_WIDTH   (ID_WIDTH),
        .MEM_DEPTH  (MEM_DEPTH)
    ) u_write (
        .clk       (aclk),
        .rst_n     (aresetn),
        .awid      (aw_id),
        .awaddr    (aw_addr),
        .awlen     (aw_len),
        .awsize    (aw_size),
        .awburst   (aw_burst),
        .awvalid   (aw_m_valid),
        .awready   (aw_m_ready),
        .wdata     (s_axi_wdata),
        .wstrb     (s_axi_wstrb),
        .wlast     (s_axi_wlast),
        .wvalid    (s_axi_wvalid),
        .wready    (s_axi_wready),
        .bid       (s_axi_bid),
        .bresp     (s_axi_bresp),
        .bvalid    (s_axi_bvalid),
        .bready    (s_axi_bready),
        .mem_we    (mem_we),
        .mem_waddr (mem_waddr),
        .mem_wdata (mem_wdata),
        .mem_wstrb (mem_wstrb)
    );

    // -------------------------------------------------------------------------
    // Read engine (AR/R)
    // -------------------------------------------------------------------------
    axi4_slave_read #(
        .ADDR_WIDTH (ADDR_WIDTH),
        .DATA_WIDTH (DATA_WIDTH),
        .ID_WIDTH   (ID_WIDTH),
        .MEM_DEPTH  (MEM_DEPTH)
    ) u_read (
        .clk       (aclk),
        .rst_n     (aresetn),
        .arid      (ar_id),
        .araddr    (ar_addr),
        .arlen     (ar_len),
        .arsize    (ar_size),
        .arburst   (ar_burst),
        .arvalid   (ar_m_valid),
        .arready   (ar_m_ready),
        .rid       (s_axi_rid),
        .rdata     (s_axi_rdata),
        .rresp     (s_axi_rresp),
        .rlast     (s_axi_rlast),
        .rvalid    (s_axi_rvalid),
        .rready    (s_axi_rready),
        .mem_raddr (mem_raddr),
        .mem_rdata (mem_rdata)
    );

endmodule
