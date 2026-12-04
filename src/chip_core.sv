// SPDX-FileCopyrightText: © 2025 XXX Authors
// SPDX-License-Identifier: Apache-2.0

`default_nettype none

module chip_core #(
    parameter NUM_INPUT_PADS,
    parameter NUM_BIDIR_PADS
    )(
    inout  wire VDD,
    inout  wire VSS,
    
    input  wire clk,       // clock
    input  wire rst_n,     // reset (active low)
    input  wire prog_clk,  // flash programming SCK
    
    input  wire [NUM_INPUT_PADS-1:0] input_in,   // Input value
    output wire [NUM_INPUT_PADS-1:0] input_pu,   // Pull-up
    output wire [NUM_INPUT_PADS-1:0] input_pd,   // Pull-down

    input  wire [NUM_BIDIR_PADS-1:0] bidir_in,   // Input value
    output wire [NUM_BIDIR_PADS-1:0] bidir_out,  // Output value
    output wire [NUM_BIDIR_PADS-1:0] bidir_oe,   // Output enable
    output wire [NUM_BIDIR_PADS-1:0] bidir_cs,   // Input type (0=CMOS Buffer, 1=Schmitt Trigger)
    output wire [NUM_BIDIR_PADS-1:0] bidir_sl,   // Slew rate (0=fast, 1=slow)
    output wire [NUM_BIDIR_PADS-1:0] bidir_ie,   // Input enable
    output wire [NUM_BIDIR_PADS-1:0] bidir_pu,   // Pull-up
    output wire [NUM_BIDIR_PADS-1:0] bidir_pd
);

    // See here for usage: https://gf180mcu-pdk.readthedocs.io/en/latest/IPs/IO/gf180mcu_fd_io/digital.html
    
    assign input_pd = '0;

    assign bidir_cs = '0;
    assign bidir_sl = '0;

    wire [7:0] qspi_out;
    wire [7:0] qspi_oe;
    wire [7:0] qspi_pu;
    wire [7:0] qspi_pd;
    wire usb_tx_en;
    wire audio_l;
    wire audio_r;
    wire led;

    assign bidir_ie[44:0] = '1;

    if (NUM_INPUT_PADS >= 4 && NUM_BIDIR_PADS >= 46) begin : flash_programming
        wire prog_n = input_in[1];
        wire prog_mosi = input_in[2];
        wire prog_cs_n = input_in[3];

        // Pull up programming mode select and chip select.
        assign input_pu = 4'b1010;

        // In programming mode, drive flash SCK, MOSI and CS from the programmer.
        // Release flash MISO, WP# and HOLD#, and deselect both PSRAMs.
        assign bidir_out[7:0] = prog_n ? qspi_out : {2'b11, 2'b00, prog_clk, 1'b0, prog_mosi, prog_cs_n};
        assign bidir_oe[7:0] = prog_n ? qspi_oe : 8'b00001011;
        assign bidir_pu[7:0] = prog_n ? qspi_pu : qspi_pu | 8'b00110000;
        assign bidir_pd[7:0] = prog_n ? qspi_pd : qspi_pd & 8'b11001111;

        assign bidir_out[45] = prog_n ? 1'b0 : bidir_in[2];
        assign bidir_oe[45] = ~prog_n;
        assign bidir_ie[45] = 1'b0;
    end else begin : direct_qspi
        assign input_pu = '0;
        assign bidir_out[7:0] = qspi_out;
        assign bidir_oe[7:0] = qspi_oe;
        assign bidir_pu[7:0] = qspi_pu;
        assign bidir_pd[7:0] = qspi_pd;
    end

    if (NUM_BIDIR_PADS >= 48) begin : audio_bidir
        assign bidir_out[46] = audio_l;
        assign bidir_out[47] = audio_r;
        assign bidir_oe[47:46] = '1;
        assign bidir_ie[47:46] = '0;
    end

    if (NUM_BIDIR_PADS >= 49) begin : led_bidir
        assign bidir_out[NUM_BIDIR_PADS-1:48] = {(NUM_BIDIR_PADS-48){led}};
        assign bidir_oe[NUM_BIDIR_PADS-1:48] = '1;
        assign bidir_ie[NUM_BIDIR_PADS-1:48] = '0;
    end
    
    tinyQV_top tt(
        `ifdef USE_POWER_PINS_FOR_RAM
        .VDD  (VDD),
        .VSS  (VSS),
        `endif

        .gpio_in(bidir_in[39:8]),
        .gpio_out(bidir_out[39:8]),
        .gpio_oe(bidir_oe[39:8]),
        .gpio_pu(bidir_pu[39:8]),
        .gpio_pd(bidir_pd[39:8]),
        .qspi_in(bidir_in[7:0]),
        .qspi_out(qspi_out),
        .qspi_oe(qspi_oe),
        .qspi_pu(qspi_pu),
        .qspi_pd(qspi_pd),
        .uart_rx(input_in[0]),
        .uart_tx(bidir_out[40]),
        .uart_rts(bidir_out[41]),
        .debug_uart_txd(bidir_out[42]),
        .usb_dp_in(bidir_in[43]),
        .usb_dn_in(bidir_in[44]),
        .usb_dp_out(bidir_out[43]),
        .usb_dn_out(bidir_out[44]),
        .usb_pu_out(bidir_pu[43]),
        .usb_tx_en(usb_tx_en),
        .audio_l(audio_l),
        .audio_r(audio_r),
        .led(led),
        .clk(clk),
        .rst_n(rst_n)
    );

    assign bidir_oe[42:40] = '1;
    assign bidir_oe[44:43] = {2{usb_tx_en}};
    assign bidir_pu[42:40] = '0;
    assign bidir_pu[NUM_BIDIR_PADS-1:44] = '0;
    assign bidir_pd[NUM_BIDIR_PADS-1:40] = '0;

endmodule

`default_nettype wire
