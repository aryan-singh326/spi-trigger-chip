`default_nettype none
`timescale 1ns / 1ps

// The three blocks wired together, with the settings as inputs
// so the tests can try any pattern.
module tb_core (
    input  wire        clk, rst_n, sclk, data, cs_n, arm, block,
    input  wire [31:0] pattern, wild,
    input  wire [1:0]  last_byte,
    input  wire [7:0]  n_matches,
    input  wire        repeat_mode,
    output wire        match, trig, armed, seen
);
  initial begin
    $dumpfile("core.fst");
    $dumpvars(0, tb_core);
  end

  wire in_msg, sclk_rise, byte_valid;
  wire [7:0] byte_data;

  spi_rx rx (.clk(clk), .rst_n(rst_n), .sclk(sclk), .data(data), .cs_n(cs_n),
      .in_msg(in_msg), .sclk_rise(sclk_rise), .byte_valid(byte_valid), .byte_data(byte_data));

  matcher pm (.clk(clk), .rst_n(rst_n), .in_msg(in_msg), .byte_valid(byte_valid),
      .byte_data(byte_data), .pattern(pattern), .wild(wild), .last_byte(last_byte), .match(match));

  trigger tc (.clk(clk), .rst_n(rst_n), .arm(arm), .block(block), .in_msg(in_msg), .match(match),
      .n_matches(n_matches), .repeat_mode(repeat_mode), .trig(trig), .armed(armed), .seen(seen));
endmodule
