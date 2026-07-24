# -----------------------------------------------------------------------------
# run.do - QuestaSim batch do-script for the Johnson counter smoke test
#
# Usage (from hw/sim):
#     vsim -c -do run.do
# or via the wrapper:
#     ./run.ps1            (Windows PowerShell)
#     make sim             (Linux / WSL, see Makefile)
# -----------------------------------------------------------------------------

# Fresh work library each run
if {[file exists work]} { vdel -all }
vlib work

# Compile RTL + testbench as SystemVerilog
vlog -sv ../rtl/johnson_counter.sv ../tb/johnson_counter_tb.sv

# Elaborate with signal access and run to completion (assertions on by default)
vsim -voptargs=+acc work.johnson_counter_tb
run -all

quit -f
