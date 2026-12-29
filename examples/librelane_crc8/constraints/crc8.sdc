create_clock -name clk -period 8.0 [get_ports clk]

set_clock_uncertainty -setup 0.06 [get_clocks clk]
set_clock_uncertainty -hold 0.02 [get_clocks clk]
set_clock_transition 0.05 [get_clocks clk]
set_timing_derate -early 0.98
set_timing_derate -late 1.02

set_input_delay -clock [get_clocks clk] -max 1.0 \
    [get_ports {rst_n clear start valid last data*}]
set_input_delay -clock [get_clocks clk] -min 0.16 \
    [get_ports {rst_n clear start valid last data*}]
set_output_delay -clock [get_clocks clk] -max 1.0 \
    [get_ports {crc* byte_count* busy done}]
set_output_delay -clock [get_clocks clk] -min 0.16 \
    [get_ports {crc* byte_count* busy done}]

set_max_transition 0.25 [current_design]
set_max_capacitance 0.30 [current_design]
set_max_fanout 16 [current_design]

set_driving_cell -lib_cell BUF_X2 -pin Y \
    [get_ports {rst_n clear start valid last data*}]
set_driving_cell -lib_cell CLKBUF_X8 -pin Y [get_ports clk]
set_load 0.005 [all_outputs]
