// -----------------------------------------------------------------------------
// johnson_counter_tb.sv
//
// Self-checking SystemVerilog testbench for johnson_counter, combining:
//   1. A golden reference model (independent copy of the recurrence) compared
//      against the DUT on every clock -> scoreboard with an error counter.
//   2. Concurrent SystemVerilog Assertions (SVA) capturing the intended
//      protocol/timing properties of the counter.
//
// It is deliberately small: the point is to prove the QuestaSim + SVA flow
// works end-to-end (compile -> elaborate -> run -> assertions active).
//
// Run (from hw/sim):  vsim -c -do run.do
// -----------------------------------------------------------------------------
`timescale 1ns/1ps

module johnson_counter_tb;

    localparam int WIDTH = 4;
    localparam int PERIOD = 2 * WIDTH;   // full Johnson cycle length

    logic             clk;
    logic             rst_n;
    logic             en;
    logic [WIDTH-1:0] q;

    int unsigned error_count = 0;
    int unsigned check_count = 0;

    // ------------------------------------------------------------------
    // DUT
    // ------------------------------------------------------------------
    johnson_counter #(.WIDTH(WIDTH)) dut (
        .clk   (clk),
        .rst_n (rst_n),
        .en    (en),
        .q     (q)
    );

    // ------------------------------------------------------------------
    // Golden reference model (independent from the DUT)
    // ------------------------------------------------------------------
    logic [WIDTH-1:0] q_gold;
    always_ff @(posedge clk) begin
        if (!rst_n)
            q_gold <= '0;
        else if (en)
            q_gold <= {q_gold[WIDTH-2:0], ~q_gold[WIDTH-1]};
    end

    // ------------------------------------------------------------------
    // Clock generation: 100 MHz (10 ns period)
    // ------------------------------------------------------------------
    initial clk = 1'b0;
    always #5 clk = ~clk;

    // ------------------------------------------------------------------
    // Scoreboard: compare DUT vs golden model at a stable time (negedge)
    // ------------------------------------------------------------------
    always @(negedge clk) begin
        if (rst_n) begin
            check_count++;
            if (q !== q_gold) begin
                error_count++;
                $error("[%0t] MISMATCH: dut q=%b expected=%b", $time, q, q_gold);
            end
        end
    end

    // ------------------------------------------------------------------
    // SVA properties
    // ------------------------------------------------------------------
    default clocking cb @(posedge clk); endclocking

    // After an active reset, the counter must be zero on the next cycle.
    property p_reset_clears;
        (!rst_n) |=> (q == '0);
    endproperty
    a_reset_clears : assert property (p_reset_clears)
        else $error("[%0t] reset did not clear counter (q=%b)", $time, q);

    // When enabled, exactly one bit toggles between consecutive states
    // (the defining property of a Johnson counter).
    property p_one_bit_change;
        disable iff (!rst_n)
        en |=> ($countones(q ^ $past(q)) == 1);
    endproperty
    a_one_bit_change : assert property (p_one_bit_change)
        else $error("[%0t] more than one bit changed: q=%b past=%b",
                    $time, q, $past(q));

    // When disabled (and out of reset), the counter must hold its value.
    property p_hold_when_disabled;
        disable iff (!rst_n)
        (!en) |=> $stable(q);
    endproperty
    a_hold_when_disabled : assert property (p_hold_when_disabled)
        else $error("[%0t] counter changed while disabled: q=%b past=%b",
                    $time, q, $past(q));

    // The counter must return to all-zeros exactly every PERIOD enabled cycles.
    property p_period;
        disable iff (!rst_n)
        (en && (q == '0)) |-> ##PERIOD (q == '0);
    endproperty
    a_period : assert property (p_period)
        else $error("[%0t] counter did not complete a full period", $time);

    // ------------------------------------------------------------------
    // Stimulus
    // ------------------------------------------------------------------
    initial begin
        // Reset sequence
        rst_n = 1'b0;
        en    = 1'b0;
        repeat (3) @(posedge clk);
        @(negedge clk);
        rst_n = 1'b1;

        // Count for two full periods
        en = 1'b1;
        repeat (2 * PERIOD) @(posedge clk);

        // Exercise the enable: hold for a few cycles
        @(negedge clk) en = 1'b0;
        repeat (4) @(posedge clk);
        @(negedge clk) en = 1'b1;

        // Mid-run reset, then count again for one full period
        repeat (3) @(posedge clk);
        @(negedge clk) rst_n = 1'b0;
        repeat (2) @(posedge clk);
        @(negedge clk) rst_n = 1'b1;
        repeat (PERIOD) @(posedge clk);

        // ----------------------------------------------------------------
        // Final report
        // ----------------------------------------------------------------
        $display("--------------------------------------------------");
        $display("Johnson counter TB finished: %0d checks, %0d errors",
                 check_count, error_count);
        if (error_count == 0)
            $display("RESULT: PASS");
        else
            $display("RESULT: FAIL (%0d mismatches)", error_count);
        $display("--------------------------------------------------");
        $finish;
    end

    // Safety timeout so the sim can never hang the CI flow.
    initial begin
        #10000;
        $error("TIMEOUT: testbench did not finish in time");
        $finish;
    end

endmodule
