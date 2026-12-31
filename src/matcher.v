
`default_nettype none

// Compares each message with the pattern, one byte at a time.
module matcher (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        in_msg,
    input  wire        byte_valid,
    input  wire [7:0]  byte_data,
    input  wire [31:0] pattern,
    input  wire [31:0] wild,
    input  wire [1:0]  last_byte,
    output reg         match
);

  reg [1:0] byte_num;
  reg       alive;

  // Pick the pattern byte and wildcard byte to compare against
  reg [7:0] want;
  reg [7:0] ignore_bits;

  always @(*) begin
    case (byte_num)
      2'd0: begin want = pattern[31:24]; ignore_bits = wild[31:24]; end
      2'd1: begin want = pattern[23:16]; ignore_bits = wild[23:16]; end
      2'd2: begin want = pattern[15:8];  ignore_bits = wild[15:8];  end
      2'd3: begin want = pattern[7:0];   ignore_bits = wild[7:0];   end
    endcase
  end

  // Gap 1: Check whether the received byte matches
  wire byte_ok = &((~(byte_data ^ want)) | ignore_bits);

  always @(posedge clk) begin
    if (!rst_n) begin
      byte_num <= 2'd0;
      alive    <= 1'b1;
      match    <= 1'b0;
    end else begin
      match <= 1'b0;

      // Gap 2: Matcher rules
      if (!in_msg) begin
        byte_num <= 2'd0;
        alive    <= 1'b1;
      end
      else if (byte_valid && alive) begin
        if (!byte_ok) begin
          alive <= 1'b0;
        end
        else if (byte_num == last_byte) begin
          match <= 1'b1;
          alive <= 1'b0;
        end
        else begin
          byte_num <= byte_num + 1'b1;
        end
      end
    end
  end

endmodule
