create_clock -name CLK -period 1.0 [get_ports clk]

set_clock_uncertainty -setup 0.03 [get_clocks CLK]

set_clock_uncertainty -hold 0.01 [get_clocks CLK]

set_clock_transition 0.05 [get_clocks CLK]

set data_inputs [all_inputs -no_clocks]

set_input_delay -clock CLK 0.1 $data_inputs

set_input_transition 0.05 $data_inputs

set_output_delay -clock CLK 0.1 [all_outputs]

set_load 0.005 [all_outputs]
