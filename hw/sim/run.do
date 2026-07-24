# -----------------------------------------------------------------------------
# run.do - QuestaSim batch do-script: compile + elaborate the AXI4 slave RTL.
#
# There is no testbench yet (that lands in the verification phase), so this is a
# compile/elaboration smoke test: it confirms every RTL file compiles and the
# top elaborates cleanly. Once a testbench exists, add it to the vlog list and
# change the vsim target + `run 0` to `run -all`.
#
# Usage (from hw/sim):
#     vsim -c -do run.do
# or via the wrapper:
#     ./run.ps1            (Windows PowerShell)
#     make lint            (Linux / WSL, see Makefile)
# -----------------------------------------------------------------------------

# Fresh work library each run
if {[file exists work]} { vdel -all }
vlib work

# Compile the RTL (package first, then leaf modules, then the top)
set RTL ../rtl/axi4_slave
vlog -sv \
    $RTL/axi4_slave_pkg.sv \
    $RTL/axi_skid_buffer.sv \
    $RTL/axi4_addr_gen.sv \
    $RTL/axi4_slave_mem.sv \
    $RTL/axi4_slave_write.sv \
    $RTL/axi4_slave_read.sv \
    $RTL/axi4_slave_top.sv

# Elaborate the top to catch elaboration errors (no stimulus to run yet)
vsim -voptargs=+acc work.axi4_slave_top
run 0

quit -f
