
`default_nettype none

// Remembers which commands it has seen, and spots new ones.
module learn (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       learn_pin,
    input  wire       in_msg,
    input  wire       byte_valid,
    input  wire [7:0] byte_data,
    input  wire       loaded,
    input  wire       clear_mem,
    output wire       learning,
    output reg        unseen
);

  // ---- LEARN synchronizer ----
  reg [2:0] learn_s;

  always @(posedge clk) begin
    if (!rst_n) learn_s <= 3'b000;
    else        learn_s <= {learn_s[1:0], learn_pin};
  end

  assign learning = learn_s[2];
  wire learn_rise = learn_s[1] & ~learn_s[2];

  reg [255:0] mem;
  reg         first;
  reg         skip_msg;
  reg         loaded_was;

  // The first byte of a message is its command
  wire is_command = byte_valid & first;

  // Gap 1: Detect the completion of a valid settings load
  wire clear_now = loaded & ~loaded_was & clear_mem;

  always @(posedge clk) begin
    if (!rst_n) begin
      mem        <= 256'd0;
      first      <= 1'b1;
      skip_msg   <= 1'b0;
      loaded_was <= 1'b0;
      unseen     <= 1'b0;
    end else begin
      loaded_was <= loaded;

      if (!in_msg)
        first <= 1'b1;
      else if (byte_valid)
        first <= 1'b0;

      if (learn_rise)
        skip_msg <= in_msg;
      else if (!in_msg)
        skip_msg <= 1'b0;

      // Gap 2: Update memory
      if (clear_now) begin
        mem <= 256'd0;
      end
      else if (is_command && learning && !skip_msg) begin
        mem[byte_data] <= 1'b1;
      end

      // Detect an unseen command
      unseen <= is_command && !learning && !mem[byte_data];
    end
  end

endmodule
