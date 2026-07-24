# -----------------------------------------------------------------------------
# Makefile - QuestaSim/ModelSim flow for the AXI4 slave RTL.
# For Linux / WSL users with `vsim` on PATH.  Windows users: use run.ps1.
#
# No testbench yet (verification phase); `lint` compiles + elaborates the RTL.
# -----------------------------------------------------------------------------
RTL := ../rtl/axi4_slave
TOP := axi4_slave_top

SRCS := \
	$(RTL)/axi4_slave_pkg.sv \
	$(RTL)/axi_skid_buffer.sv \
	$(RTL)/axi4_addr_gen.sv \
	$(RTL)/axi4_slave_mem.sv \
	$(RTL)/axi4_slave_write.sv \
	$(RTL)/axi4_slave_read.sv \
	$(RTL)/axi4_slave_top.sv

.PHONY: lint clean

# Compile + elaborate (compile/elaboration smoke test).
lint:
	vlib work
	vlog -sv $(SRCS)
	vsim -c -voptargs=+acc work.$(TOP) -do "run 0; quit -f"

clean:
	rm -rf work transcript vsim.wlf *.vcd *.log modelsim.ini
