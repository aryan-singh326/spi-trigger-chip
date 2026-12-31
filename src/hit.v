
`default_nettype none

// Turns pattern matches and unseen commands into one "hit" for the trigger.
module hit (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       in_msg,
    input  wire       match,
    input  wire       unseen,
    input  wire [1:0] mode,
    output wire       hit
);

  reg counted;  // 1 = this message has already given a hit

  assign hit = !counted &&
               ((mode == 2'd0 && match) ||
                (mode == 2'd1 && unseen) ||
                ((mode == 2'd2 || mode == 2'd3) && (match || unseen)));

  always @(posedge clk) begin
    if (!rst_n)
      counted <= 1'b0;
    else if (!in_msg)
      counted <= 1'b0;
    else if (hit)
      counted <= 1'b1;
  end

endmodule
