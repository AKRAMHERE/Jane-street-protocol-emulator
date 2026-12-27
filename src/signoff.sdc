# Signoff constraints: identical to the Tiny Tapeout default (60 MHz, I/O delay 20 percent of the period).
# Generated from the constraints the flow used in the first 60 MHz run. Do not loosen.
###############################################################################
# Created by write_sdc
# Sat Dec 26 07:40:21 2026
###############################################################################
current_design tt_um_akramhere_protocol_emu
###############################################################################
# Timing Constraints
###############################################################################
create_clock -name clk -period 16.6000 [get_ports {clk}]
set_clock_transition 0.1500 [get_clocks {clk}]
set_clock_uncertainty 0.2500 clk
if { [info exists ::env(OPENLANE_SDC_IDEAL_CLOCKS)] && $::env(OPENLANE_SDC_IDEAL_CLOCKS) } {
    unset_propagated_clock [all_clocks]
} else {
    set_propagated_clock [all_clocks]
}
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ena}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {rst_n}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[0]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[1]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[2]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[3]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[4]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[5]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[6]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {ui_in[7]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[0]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[1]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[2]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[3]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[4]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[5]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[6]}]
set_input_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_in[7]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[0]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[1]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[2]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[3]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[4]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[5]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[6]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_oe[7]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[0]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[1]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[2]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[3]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[4]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[5]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[6]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uio_out[7]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[0]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[1]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[2]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[3]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[4]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[5]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[6]}]
set_output_delay 3.3200 -clock [get_clocks {clk}] -add_delay [get_ports {uo_out[7]}]
###############################################################################
# Environment
###############################################################################
set_load -pin_load 0.0060 [get_ports {uio_oe[7]}]
set_load -pin_load 0.0060 [get_ports {uio_oe[6]}]
set_load -pin_load 0.0060 [get_ports {uio_oe[5]}]
set_load -pin_load 0.0060 [get_ports {uio_oe[4]}]
set_load -pin_load 0.0060 [get_ports {uio_oe[3]}]
set_load -pin_load 0.0060 [get_ports {uio_oe[2]}]
set_load -pin_load 0.0060 [get_ports {uio_oe[1]}]
set_load -pin_load 0.0060 [get_ports {uio_oe[0]}]
set_load -pin_load 0.0060 [get_ports {uio_out[7]}]
set_load -pin_load 0.0060 [get_ports {uio_out[6]}]
set_load -pin_load 0.0060 [get_ports {uio_out[5]}]
set_load -pin_load 0.0060 [get_ports {uio_out[4]}]
set_load -pin_load 0.0060 [get_ports {uio_out[3]}]
set_load -pin_load 0.0060 [get_ports {uio_out[2]}]
set_load -pin_load 0.0060 [get_ports {uio_out[1]}]
set_load -pin_load 0.0060 [get_ports {uio_out[0]}]
set_load -pin_load 0.0060 [get_ports {uo_out[7]}]
set_load -pin_load 0.0060 [get_ports {uo_out[6]}]
set_load -pin_load 0.0060 [get_ports {uo_out[5]}]
set_load -pin_load 0.0060 [get_ports {uo_out[4]}]
set_load -pin_load 0.0060 [get_ports {uo_out[3]}]
set_load -pin_load 0.0060 [get_ports {uo_out[2]}]
set_load -pin_load 0.0060 [get_ports {uo_out[1]}]
set_load -pin_load 0.0060 [get_ports {uo_out[0]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {clk}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ena}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {rst_n}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[7]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[6]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[5]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[4]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[3]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[2]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[1]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {ui_in[0]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[7]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[6]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[5]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[4]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[3]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[2]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[1]}]
set_driving_cell -lib_cell sg13cmos5l_buf_4 -pin {X} -input_transition_rise 0.0000 -input_transition_fall 0.0000 [get_ports {uio_in[0]}]
set_timing_derate -early 0.9500
set_timing_derate -late 1.0500
###############################################################################
# Design Rules
###############################################################################
set_max_fanout 10.0000 [current_design]
