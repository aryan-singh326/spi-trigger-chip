
`default_nettype none

module spi_rx (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       sclk,
    input  wire       data,
    input  wire       cs_n,
    output wire       in_msg,
    output wire       sclk_rise,
    output reg        byte_valid,
    output reg  [7:0] byte_data
);

  // ---- Part 1: synchronizer ----
  reg [2:0] sclk_s;
  reg [1:0] data_s;
  reg [1:0] cs_s;

  always @(posedge clk) begin
    if (!rst_n) begin
      sclk_s <= 3'b000;
      data_s <= 2'b00;
      cs_s   <= 2'b11;
    end else begin
      sclk_s <= {sclk_s[1:0], sclk};
      data_s <= {data_s[0], data};
      cs_s   <= {cs_s[0], cs_n};
    end
  end

  assign sclk_rise = sclk_s[1] & ~sclk_s[2];
  assign in_msg = ~cs_s[1];

  // ---- Part 2: receiver ----
  reg [6:0] shift;
  reg [2:0] bit_cnt;

  always @(posedge clk) begin
    if (!rst_n) begin
      shift      <= 7'd0;
      bit_cnt    <= 3'd0;
      byte_valid <= 1'b0;
      byte_data  <= 8'd0;
    end else begin
      byte_valid <= 1'b0;

      // Rule 1: Reset bit counter when chip select is high
      if (cs_s[1]) begin
        bit_cnt <= 3'd0;
      end

      // Rule 2: Capture data on rising SCLK
      else if (sclk_rise) begin
        shift   <= {shift[5:0], data_s[1]};
        bit_cnt <= bit_cnt + 1'b1;

        // Rule 3: The 8th bit completes the byte
        if (bit_cnt == 3'd7) begin
          byte_data  <= {shift, data_s[1]};
          byte_valid <= 1'b1;
        end
      end
    end
  end

endmodule
