# -----------------------------------------------------------------------------
# Makefile - QuestaSim/ModelSim flow for the Johnson counter smoke test.
# For Linux / WSL users with `vsim` on PATH.  Windows users: use run.ps1.
# -----------------------------------------------------------------------------
RTL := ../rtl/johnson_counter.sv
TB  := ../tb/johnson_counter_tb.sv
TOP := johnson_counter_tb

.PHONY: sim clean

sim:
	vlib work
	vlog -sv $(RTL) $(TB)
	vsim -c -voptargs=+acc work.$(TOP) -do "run -all; quit -f"

clean:
	rm -rf work transcript vsim.wlf *.vcd *.log modelsim.ini
