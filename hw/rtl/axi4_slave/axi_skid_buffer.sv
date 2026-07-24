// -----------------------------------------------------------------------------
// axi_skid_buffer.sv
//
// A generic, fully-registered VALID/READY skid buffer (a.k.a. register slice).
// Registers both the forward (valid/data) and backward (ready) paths so it can
// be dropped onto any AXI channel to break combinational timing paths without
// losing throughput. Two storage slots (main + skid) sustain one transfer per
// cycle even when the downstream stalls for a cycle.
//
// This is a standard building block in real AXI designs — interconnects and IP
// insert register slices on channels to close timing.
// -----------------------------------------------------------------------------
module axi_skid_buffer #(
    parameter int WIDTH = 8
) (
    input  logic             clk,
    input  logic             rst_n,

    // Upstream (slave) side — data flows in here.
    input  logic             s_valid,
    output logic             s_ready,
    input  logic [WIDTH-1:0] s_data,

    // Downstream (master) side — data flows out here.
    output logic             m_valid,
    input  logic             m_ready,
    output logic [WIDTH-1:0] m_data
);

    logic [WIDTH-1:0] data_q;        // primary (output) register
    logic             valid_q;
    logic [WIDTH-1:0] skid_q;        // holding register used on stall
    logic             skid_valid_q;

    // Accept new data whenever the skid slot is empty.
    assign s_ready = ~skid_valid_q;
    assign m_valid = valid_q;
    assign m_data  = data_q;

    wire out_fire = m_valid & m_ready;   // output beat accepted downstream
    wire in_fire  = s_valid & s_ready;   // input beat accepted upstream

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            valid_q      <= 1'b0;
            skid_valid_q <= 1'b0;
            data_q       <= '0;
            skid_q       <= '0;
        end else begin
            if (!valid_q || out_fire) begin
                // Output register is free to (re)load this cycle.
                if (skid_valid_q) begin
                    data_q       <= skid_q;   // drain the skid slot first
                    valid_q      <= 1'b1;
                    skid_valid_q <= 1'b0;
                end else if (in_fire) begin
                    data_q  <= s_data;
                    valid_q <= 1'b1;
                end else begin
                    valid_q <= 1'b0;
                end
            end else if (in_fire) begin
                // Output register busy and stalled -> park the beat in the skid.
                skid_q       <= s_data;
                skid_valid_q <= 1'b1;
            end
        end
    end

endmodule
