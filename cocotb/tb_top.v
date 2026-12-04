`timescale 1ns/1ps
`default_nettype none

`include "slot_defines.svh"

module tb_top #(
    // Signal pads
    parameter NUM_INPUT_PADS = `NUM_INPUT_PADS,
    parameter NUM_BIDIR_PADS = `NUM_BIDIR_PADS
)(
    inout [3:0] qspi_data
);

    reg uart_rx;
    reg prog_n;
    reg prog_cs;
    reg prog_mosi;
    wire [NUM_INPUT_PADS-1:0] input_PAD;
    assign input_PAD = {prog_cs, prog_mosi, prog_n, uart_rx};
    wire uart_tx;
    wire uart_rts;
    wire debug_uart_tx;
    wire debug_led;

    reg [31:0] gpio_in;
    wire [7:0] uio;
    wire [31:0] gpio_out;

    wire [NUM_BIDIR_PADS-1:0] bidir_PAD;

    assign bidir_PAD[39:8] = gpio_in;
    assign uio[5:4] = qspi_data[3:2];
    assign uio[2:1] = qspi_data[1:0];
    assign bidir_PAD[7:0] = uio;
    assign gpio_out = bidir_PAD[39:8];
    assign uart_tx = bidir_PAD[40];
    assign uart_rts = bidir_PAD[41];
    assign debug_uart_tx = bidir_PAD[42];
    assign debug_led = bidir_PAD[NUM_BIDIR_PADS-1];

    // The USB host releases both lines between packets. Its pulldowns are
    // weaker than the device's D+ pullup and either side's active drivers.
    reg [1:0] usb_host_drive = 2'bzz;
    assign {bidir_PAD[43], bidir_PAD[44]} = usb_host_drive;
    pulldown (weak0) usb_dp_pulldown (bidir_PAD[43]);
    pulldown (weak0) usb_dn_pulldown (bidir_PAD[44]);
    wire [1:0] usb_bus = {bidir_PAD[43], bidir_PAD[44]};
    wire usb_dp = bidir_PAD[43];
    wire usb_dn = bidir_PAD[44];

    wire clk_PAD;
    wire rst_n_PAD;
    `ifndef SLOT_0P5X0P5
    wire prog_clk_PAD;
    wire prog_miso = bidir_PAD[45];
    `endif

`ifdef USE_POWER_PINS
  wire VPWR = 1'b1;
  wire VGND = 1'b0;
`endif

    chip_top uut (
`ifdef USE_POWER_PINS
        .VDD(VPWR),
        .VSS(VGND),
`endif

        .clk_PAD(clk_PAD),
        .rst_n_PAD(rst_n_PAD),
        `ifndef SLOT_0P5X0P5
        .prog_clk_PAD(prog_clk_PAD),
        `endif
        
        .input_PAD(input_PAD),
        .bidir_PAD(bidir_PAD)
    );

endmodule

// Digital simulation model for the custom D+ pad. The physical IP's Verilog
// view is a black box. The pullup models attachment to a full-speed host.
module gf180mcu_tnt_io__bi_24t_usb (
    input wire CS, SL, IE, OE, PU, PD, A,
    inout wire PAD,
    output wire Y,
    inout wire VDD, VSS, DVDD, DVSS
);
    bufif1 #1 (PAD, A, OE);
    assign (pull1, pull0) #1 PAD = OE ? 1'bz : PU ? 1'b1 : PD ? 1'b0 : 1'bz;
    and #1 (Y, PAD, IE);
endmodule

