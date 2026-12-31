
`default_nettype none

// Decides when to fire: arming, counting matches, and the output pulse.
module trigger (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       arm,
    input  wire       block,
    input  wire       in_msg,
    input  wire       match,
    input  wire [7:0] n_matches,
    input  wire       repeat_mode,
    output reg        trig,
    output reg        armed,
    output reg        seen
);

  // ---- ARM synchronizer ----
  reg [2:0] arm_s;

  always @(posedge clk) begin
    if (!rst_n) arm_s <= 3'b000;
    else        arm_s <= {arm_s[1:0], arm};
  end

  wire arm_rise = arm_s[1] & ~arm_s[2];

  reg [7:0] count;
  reg       skip_msg;
  reg [2:0] pulse_cnt;

  always @(posedge clk) begin
    if (!rst_n) begin
      trig      <= 1'b0;
      armed     <= 1'b0;
      seen      <= 1'b0;
      count     <= 8'd0;
      skip_msg  <= 1'b0;
      pulse_cnt <= 3'd0;
    end else begin

      // Finish the TRIG pulse: 5 clocks in total
      if (pulse_cnt != 3'd0)
        pulse_cnt <= pulse_cnt - 3'd1;
      else
        trig <= 1'b0;

      // The message we were skipping has ended
      if (!in_msg)
        skip_msg <= 1'b0;

      // Gap 3: Trigger rules

      // Rule 1: BLOCK disarms everything
      if (block) begin
        armed <= 1'b0;
      end

      // Rule 2: ARM starts a new counting session
      else if (arm_rise) begin
        armed    <= 1'b1;
        seen     <= 1'b0;
        count    <= 8'd0;
        skip_msg <= in_msg;
      end

      // Rule 3: Count matches while armed and not skipping
      else if (match && armed && !skip_msg) begin
        seen <= 1'b1;

        // Is this the Nth match?
        if (count == n_matches - 1'b1) begin
          trig      <= 1'b1;
          pulse_cnt <= 3'd4;
          count     <= 8'd0;

          // One-shot mode: disarm after firing
          if (!repeat_mode)
            armed <= 1'b0;
        end
        else begin
          count <= count + 1'b1;
        end
      end

    end
  end

endmodule
