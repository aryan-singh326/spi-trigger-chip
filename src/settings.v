`default_nettype none

// Loads all 80 settings bits through its own SPI port.
module settings (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        set_clk,      // straight from the pins
    input  wire        set_data,
    input  wire        set_cs_n,
    output wire        set_out,      // old settings shift out here
    output wire        loading,      // high while a load is in progress
    output reg         loaded,       // high if the last load was exactly 80 bits
    output wire [31:0] pattern,
    output wire [31:0] wild,
    output wire [7:0]  n_matches,
    output wire [1:0]  last_byte,    // pattern length minus 1
    output wire [1:0]  mode,         // for learning mode, used later
    output wire        repeat_mode,
    output wire        clear_mem     // for learning mode, used later
);

  // ---- Synchronizer, same as the receiver ----
  reg [2:0] clk_s;
  reg [1:0] data_s;
  reg [1:0] cs_s;
  always @(posedge clk) begin
    if (!rst_n) begin
      clk_s  <= 3'b000;
      data_s <= 2'b00;
      cs_s   <= 2'b11;
    end else begin
      clk_s  <= {clk_s[1:0], set_clk};
      data_s <= {data_s[0], set_data};
      cs_s   <= {cs_s[0], set_cs_n};
    end
  end
  wire rise = clk_s[1] & ~clk_s[2];
  assign loading = ~cs_s[1];

  // ---- The settings ----
  reg [79:0] cfg;      // all 80 bits. The first bit sent ends up in cfg[79]
  reg [6:0]  bit_cnt;  // bits received in this load

  always @(posedge clk) begin
    if (!rst_n) begin
      cfg     <= 80'd0;
      bit_cnt <= 7'd0;
      loaded  <= 1'b0;
    end else begin
      if (loading) begin
        loaded <= 1'b0;

        if (rise && bit_cnt < 7'd81) begin
            cfg     <= {cfg[78:0], data_s[1]};
            bit_cnt <= bit_cnt + 1'b1;
        end
    end else begin
        if (bit_cnt == 7'd80)
            loaded <= 1'b1;

        bit_cnt <= 7'd0;
    end
    end
  end

  // TODO Gap 2: split cfg into the settings, in the order from rule C1
  wire [1:0] unused_bits;

  assign {
    pattern,
    wild,
    n_matches,
    last_byte,
    mode,
    repeat_mode,
    clear_mem,
    unused_bits
  } = cfg;

  wire _unused = &{unused_bits, 1'b0};

  assign set_out = cfg[79];

endmodule
