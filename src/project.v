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

  wire        loading;
  wire        loaded;
  wire        set_out;
  wire [31:0] pattern;
  wire [31:0] wild;
  wire [7:0]  n_matches;
  wire [1:0]  last_byte;
  wire [1:0]  mode;
  wire        repeat_mode;
  wire        clear_mem;

  settings st (
      .clk        (clk),
      .rst_n      (rst_n),
      .set_clk    (ui_in[3]),
      .set_data   (ui_in[4]),
      .set_cs_n   (ui_in[5]),
      .set_out    (set_out),
      .loading    (loading),
      .loaded     (loaded),
      .pattern    (pattern),
      .wild       (wild),
      .n_matches  (n_matches),
      .last_byte  (last_byte),
      .mode       (mode),
      .repeat_mode(repeat_mode),
      .clear_mem  (clear_mem)
  );

    wire block = loading | ~loaded;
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
      .block      (block),
      .in_msg     (in_msg),
      .match      (match),
      .n_matches  (n_matches),
      .repeat_mode(repeat_mode),
      .trig       (trig),
      .armed      (armed),
      .seen       (seen)
  );

  // uo[7] and uo[6] are temporary, so the tests can see inside
  assign uo_out  = {byte_valid, sclk_rise, 1'b0, set_out, 1'b0, seen, armed, trig};
  assign uio_out = byte_data;  // LAST_BYTE
  assign uio_oe  = 8'hFF;      // all uio pins are outputs

  wire _unused = &{ena, ui_in[7], uio_in, mode, clear_mem, 1'b0};

endmodule
