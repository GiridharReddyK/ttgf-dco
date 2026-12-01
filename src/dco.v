// SPDX-License-Identifier: Apache-2.0
// DCO (tapped ring, K2b), divide-by-16 ripple chain and gated frequency counter.
// The ring cells are instantiated directly from the GF180 7-track library.
`default_nettype none

module ttgf_dco (
    input  wire       en,     // ring enable (nand2_1)
    input  wire [2:0] tap,    // 0..7: ring length 15 + 12*tap inverting stages
    input  wire [2:0] fine,   // 0..5 used: number of buf_1 added (bit j adds 1, 2, 4)
    output wire       out
);
  wire [98:0] s;  // s[0] = nand output (stage 1), s[k] = inverter k (stage k+1)
  wire        fb;

  gf180mcu_fd_sc_mcu7t5v0__nand2_1 u_nand (.A1(en), .A2(fb), .ZN(s[0]));

  genvar i;
  generate
    for (i = 1; i <= 98; i = i + 1) begin : g_inv
      gf180mcu_fd_sc_mcu7t5v0__inv_1 u_inv (.I(s[i-1]), .ZN(s[i]));
    end
  endgenerate

  // taps at total inverting-stage counts 15, 27, 39, 51, 63, 75, 87, 99 = nodes s[14], s[26], ..., s[98]
  wire ma, mb, mo;
  gf180mcu_fd_sc_mcu7t5v0__mux4_1 u_mux_a (.I0(s[14]), .I1(s[26]), .I2(s[38]), .I3(s[50]),
                                            .S0(tap[0]), .S1(tap[1]), .Z(ma));
  gf180mcu_fd_sc_mcu7t5v0__mux4_1 u_mux_b (.I0(s[62]), .I1(s[74]), .I2(s[86]), .I3(s[98]),
                                            .S0(tap[0]), .S1(tap[1]), .Z(mb));
  gf180mcu_fd_sc_mcu7t5v0__mux2_1 u_mux_c (.I0(ma), .I1(mb), .S(tap[2]), .Z(mo));

  // three fine stages: mux2_1 chooses the wire (I0) or a chain of 1, 2, 4 buf_1 (I1)
  wire [3:0] w;
  assign w[0] = mo;
  wire [0:0] c0;
  wire [1:0] c1;
  wire [3:0] c2;

  gf180mcu_fd_sc_mcu7t5v0__buf_1 u_f0_b0 (.I(w[0]), .Z(c0[0]));
  gf180mcu_fd_sc_mcu7t5v0__mux2_1 u_f0_m (.I0(w[0]), .I1(c0[0]), .S(fine[0]), .Z(w[1]));

  gf180mcu_fd_sc_mcu7t5v0__buf_1 u_f1_b0 (.I(w[1]), .Z(c1[0]));
  gf180mcu_fd_sc_mcu7t5v0__buf_1 u_f1_b1 (.I(c1[0]), .Z(c1[1]));
  gf180mcu_fd_sc_mcu7t5v0__mux2_1 u_f1_m (.I0(w[1]), .I1(c1[1]), .S(fine[1]), .Z(w[2]));

  gf180mcu_fd_sc_mcu7t5v0__buf_1 u_f2_b0 (.I(w[2]), .Z(c2[0]));
  gf180mcu_fd_sc_mcu7t5v0__buf_1 u_f2_b1 (.I(c2[0]), .Z(c2[1]));
  gf180mcu_fd_sc_mcu7t5v0__buf_1 u_f2_b2 (.I(c2[1]), .Z(c2[2]));
  gf180mcu_fd_sc_mcu7t5v0__buf_1 u_f2_b3 (.I(c2[2]), .Z(c2[3]));
  gf180mcu_fd_sc_mcu7t5v0__mux2_1 u_f2_m (.I0(w[2]), .I1(c2[3]), .S(fine[2]), .Z(w[3]));

  assign fb  = w[3];
  assign out = w[3];
endmodule

// DCO output -> buf_2 -> four ripple toggle flops (divide by 16). pre16 is the last stage.
module ttgf_div16 (
    input  wire in,
    input  wire rst_n,
    output wire pre16
);
  wire       b;
  wire [3:0] q;
  wire [3:0] d = ~q;

  gf180mcu_fd_sc_mcu7t5v0__buf_2 u_buf (.I(in), .Z(b));
  gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 u_q0 (.CLK(b),    .D(d[0]), .RN(rst_n), .Q(q[0]));
  gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 u_q1 (.CLK(q[0]), .D(d[1]), .RN(rst_n), .Q(q[1]));
  gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 u_q2 (.CLK(q[1]), .D(d[2]), .RN(rst_n), .Q(q[2]));
  gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 u_q3 (.CLK(q[2]), .D(d[3]), .RN(rst_n), .Q(q[3]));
  assign pre16 = q[3];
endmodule

// 16-bit counter on pre16. The gate comes from the clk domain through a 2-flop synchroniser
// clocked by pre16; g2 (active) is also returned to the clk domain, which waits for it to fall
// before it reads cnt. clr_n (from a clk-domain flop) clears synchroniser and counter.
module ttgf_fcount (
    input  wire        pre16,
    input  wire        clr_n,
    input  wire        gate,
    output reg  [15:0] cnt,
    output wire        active
);
  reg g1, g2;
  always @(posedge pre16 or negedge clr_n) begin
    if (!clr_n) begin
      g1  <= 1'b0;
      cnt <= 16'd0;
    end else begin
      g1 <= gate;
      if (g2) cnt <= cnt + 16'd1;
    end
  end
  // g2 (the count enable) is clocked on the FALLING edge of pre16, so it changes half a period
  // away from the counting edge. The flow puts delay cells on the pre16 net, so the counter
  // flops see the rising edge several ns after g2 would; with a rising-edge g2 that breaks hold
  // from g2 to the counter. Here the skew only has to be below half a pre16 period.
  always @(negedge pre16 or negedge clr_n) begin
    if (!clr_n) g2 <= 1'b0;
    else        g2 <= g1;
  end
  assign active = g2;
endmodule
