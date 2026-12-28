# Per-corner STA guardbands layered over the common FIFO SDC.
# STAPrePNR runs one process per corner and exports _CURRENT_CORNER_NAME.
# Mid-PnR ODB STA has no _CURRENT_CORNER_NAME and uses the TT bounds.
if {[info exists ::env(_CURRENT_CORNER_NAME)]} {
    set edu14_corner $::env(_CURRENT_CORNER_NAME)
} else {
    set edu14_corner tt_025C_0v80
}

switch -- $edu14_corner {
    tt_025C_0v80 {
        set_max_transition 0.25 [current_design]
        set_clock_uncertainty -setup 0.06 [get_clocks {wclk rclk}]
        set_clock_uncertainty -hold 0.02 [get_clocks {wclk rclk}]
    }
    ss_125C_0v72 {
        set_max_transition 0.35 [current_design]
        set_clock_uncertainty -setup 0.09 [get_clocks {wclk rclk}]
        set_clock_uncertainty -hold 0.03 [get_clocks {wclk rclk}]
    }
    ff_m40C_0v88 {
        set_max_transition 0.20 [current_design]
        set_clock_uncertainty -setup 0.04 [get_clocks {wclk rclk}]
        set_clock_uncertainty -hold 0.015 [get_clocks {wclk rclk}]
    }
    default {
        error "Unsupported EDU14 timing corner: $edu14_corner"
    }
}
