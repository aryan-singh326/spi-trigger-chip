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

  wire       in_msg;
  wire       sclk_rise;
  wire       byte_valid;
  wire [7:0] byte_data;
  wire       match;
  wire       trig;
  wire       armed;
  wire       seen;

  // Temporary fixed settings, until the settings port is built.
  // Pattern: 03 00 10 ??   (a 1 in "wild" means "ignore this bit")
  wire [31:0] pattern     = 32'h03_00_10_00;
  wire [31:0] wild        = 32'h00_00_00_FF;
  wire [1:0]  last_byte   = 2'd3;  // pattern length minus 1
  wire [7:0]  n_matches   = 8'd1;
  wire        repeat_mode = 1'b0;

  spi_rx rx (
      .clk       (clk),
      .rst_n     (rst_n),
      .sclk      (ui_in[0]),
      .data      (ui_in[1]),
      .cs_n      (ui_in[2]),
      .in_msg    (in_msg),
      .sclk_rise (sclk_rise),
      .byte_valid(byte_valid),
      .byte_data (byte_data)
  );

  matcher pm (
      .clk       (clk),
      .rst_n     (rst_n),
      .in_msg    (in_msg),
      .byte_valid(byte_valid),
      .byte_data (byte_data),
      .pattern   (pattern),
      .wild      (wild),
      .last_byte (last_byte),
      .match     (match)
  );

  trigger tc (
      .clk        (clk),
      .rst_n      (rst_n),
      .arm        (ui_in[6]),
      .block      (1'b0),  // later: learning or loading settings
      .in_msg     (in_msg),
      .match      (match),
      .n_matches  (n_matches),
      .repeat_mode(repeat_mode),
      .trig       (trig),
      .armed      (armed),
      .seen       (seen)
  );

  // uo[7] and uo[6] are temporary, so the tests can see inside
  assign uo_out  = {byte_valid, sclk_rise, 3'b000, seen, armed, trig};
  assign uio_out = byte_data;  // LAST_BYTE
  assign uio_oe  = 8'hFF;      // all uio pins are outputs

  wire _unused = &{ena, ui_in[7], ui_in[5:3], uio_in, 1'b0};

endmodule
