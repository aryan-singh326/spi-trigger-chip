
`default_nettype none

/*
 * Copyright (c) 2024 Your Name
 * SPDX-License-Identifier: Apache-2.0
 */

module tt_um_aryan_singh326_spi_trigger (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  wire       in_msg;
  wire       sclk_rise;
  wire       byte_valid;
  wire [7:0] byte_data;
  wire       match;
  wire       unseen;
  wire       hit;
  wire       learning;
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

  // Settings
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

  // Refuse to arm if settings are loading, invalid,
  // or the chip is currently learning.
  wire block = loading | ~loaded | learning;

  // SPI receiver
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

  // Pattern matcher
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

  // Learning module
  learn lr (
      .clk       (clk),
      .rst_n     (rst_n),
      .learn_pin (ui_in[7]),
      .in_msg    (in_msg),
      .byte_valid(byte_valid),
      .byte_data (byte_data),
      .loaded    (loaded),
      .clear_mem (clear_mem),
      .learning  (learning),
      .unseen    (unseen)
  );

  // Combine pattern matches and unseen commands
  hit ht (
      .clk   (clk),
      .rst_n (rst_n),
      .in_msg(in_msg),
      .match (match),
      .unseen(unseen),
      .mode  (mode),
      .hit   (hit)
  );

  // Trigger controller
  trigger tc (
      .clk        (clk),
      .rst_n      (rst_n),
      .arm        (ui_in[6]),
      .block      (block),
      .in_msg     (in_msg),
      .match      (hit),
      .n_matches  (n_matches),
      .repeat_mode(repeat_mode),
      .trig       (trig),
      .armed      (armed),
      .seen       (seen)
  );

  // uo[7] and uo[6] are debug outputs, for checking the receiver on the real chip
  assign uo_out = {
      byte_valid,
      sclk_rise,
      1'b0,
      set_out,
      learning,
      seen,
      armed,
      trig
  };

  assign uio_out = byte_data;
  assign uio_oe  = 8'hFF;

  wire _unused = &{ena, uio_in, 1'b0};

endmodule
