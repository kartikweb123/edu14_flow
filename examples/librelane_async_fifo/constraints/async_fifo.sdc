# Two unrelated clocks for the asynchronous FIFO.
create_clock -name wclk -period 8.0 [get_ports wclk]
create_clock -name rclk -period 13.0 [get_ports rclk]

# The FIFO crosses clocks only through registered Gray codes and the
# two-flop-synchronized request/acknowledge transfer.
set_clock_groups -asynchronous \
    -group [get_clocks wclk] \
    -group [get_clocks rclk]

set_clock_uncertainty -setup 0.06 [get_clocks {wclk rclk}]
set_clock_uncertainty -hold 0.02 [get_clocks {wclk rclk}]
set_clock_transition 0.05 [get_clocks {wclk rclk}]

set_timing_derate -early 0.98
set_timing_derate -late 1.02

# Write-domain interface bounds.
set_input_delay -clock [get_clocks wclk] -max 1.20 \
    [get_ports {wr_en wdata* wrst_n}]
set_input_delay -clock [get_clocks wclk] -min 0.16 \
    [get_ports {wr_en wdata* wrst_n}]
set_output_delay -clock [get_clocks wclk] -max 1.20 [get_ports wfull]
set_output_delay -clock [get_clocks wclk] -min 0.16 [get_ports wfull]

# Read-domain interface bounds.
set_input_delay -clock [get_clocks rclk] -max 1.95 \
    [get_ports {rd_en rrst_n}]
set_input_delay -clock [get_clocks rclk] -min 0.26 \
    [get_ports {rd_en rrst_n}]
set_output_delay -clock [get_clocks rclk] -max 1.95 \
    [get_ports {rdata* rempty}]
set_output_delay -clock [get_clocks rclk] -min 0.26 \
    [get_ports {rdata* rempty}]

# Explicit in-domain path bounds and implementation design-rule bounds.
set_max_delay -ignore_clock_latency 7.0 \
    -from [get_clocks wclk] -to [get_clocks wclk]
set_max_delay -ignore_clock_latency 11.5 \
    -from [get_clocks rclk] -to [get_clocks rclk]
set_max_transition 0.25 [current_design]
set_max_capacitance 0.30 [current_design]
set_max_fanout 16 [current_design]

set_driving_cell -lib_cell BUF_X2 -pin Y \
    [get_ports {wr_en wdata* wrst_n}]
set_driving_cell -lib_cell BUF_X2 -pin Y \
    [get_ports {rd_en rrst_n}]
set_driving_cell -lib_cell CLKBUF_X8 -pin Y \
    [get_ports {wclk rclk}]
set_load 0.005 [all_outputs]
