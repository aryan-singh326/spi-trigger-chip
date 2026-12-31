/*
 * Copyright (c) 2024 Your Name
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

module tt_um_aryan_singh326_spi_trigger (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  wire       sclk_rise;
  wire       byte_valid;
  wire [7:0] byte_data;

  spi_rx rx (
      .clk       (clk),
      .rst_n     (rst_n),
      .sclk      (ui_in[0]),
      .data      (ui_in[1]),
      .cs_n      (ui_in[2]),
      .sclk_rise (sclk_rise),
      .byte_valid(byte_valid),
      .byte_data (byte_data)
  );

  // uo[7] and uo[6] are temporary, so the tests can see inside
  assign uo_out  = {byte_valid, sclk_rise, 6'b0};
  assign uio_out = byte_data;  // LAST_BYTE
  assign uio_oe  = 8'hFF;      // all uio pins are outputs

  wire _unused = &{ena, ui_in[7:3], uio_in, 1'b0};

endmodule
