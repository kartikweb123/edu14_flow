create_clock -name src_clk -period 10.0 [get_ports src_clk]
create_clock -name dst_clk -period 14.0 [get_ports dst_clk]

set_clock_groups -asynchronous \
    -group [get_clocks src_clk] \
    -group [get_clocks dst_clk]

set_clock_uncertainty -setup 0.06 [get_clocks {src_clk dst_clk}]
set_clock_uncertainty -hold 0.02 [get_clocks {src_clk dst_clk}]
set_clock_transition 0.05 [get_clocks {src_clk dst_clk}]
set_timing_derate -early 0.98
set_timing_derate -late 1.02

set_input_delay -clock [get_clocks src_clk] -max 1.20 \
    [get_ports {src_rst_n go src_start* length* src_load_en src_load_addr* src_load_data*}]
set_input_delay -clock [get_clocks src_clk] -min 0.16 \
    [get_ports {src_rst_n go src_start* length* src_load_en src_load_addr* src_load_data*}]
set_output_delay -clock [get_clocks src_clk] -max 1.20 \
    [get_ports {src_busy done}]
set_output_delay -clock [get_clocks src_clk] -min 0.16 \
    [get_ports {src_busy done}]

set_input_delay -clock [get_clocks dst_clk] -max 1.80 \
    [get_ports {dst_rst_n dst_read_en dst_read_addr*}]
set_input_delay -clock [get_clocks dst_clk] -min 0.24 \
    [get_ports {dst_rst_n dst_read_en dst_read_addr*}]
set_output_delay -clock [get_clocks dst_clk] -max 1.80 \
    [get_ports {dst_read_data* dst_busy}]
set_output_delay -clock [get_clocks dst_clk] -min 0.24 \
    [get_ports {dst_read_data* dst_busy}]

set_max_delay -ignore_clock_latency 8.5 \
    -from [get_clocks src_clk] -to [get_clocks src_clk]
set_max_delay -ignore_clock_latency 12.0 \
    -from [get_clocks dst_clk] -to [get_clocks dst_clk]
set_max_transition 0.25 [current_design]
set_max_capacitance 0.30 [current_design]
set_max_fanout 16 [current_design]

set_driving_cell -lib_cell BUF_X2 -pin Y \
    [get_ports {src_rst_n go src_start* length* src_load_en src_load_addr* src_load_data*}]
set_driving_cell -lib_cell BUF_X2 -pin Y \
    [get_ports {dst_rst_n dst_read_en dst_read_addr*}]
set_driving_cell -lib_cell CLKBUF_X8 -pin Y \
    [get_ports {src_clk dst_clk}]
set_load 0.005 [all_outputs]
