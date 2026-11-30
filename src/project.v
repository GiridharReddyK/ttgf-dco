// SPDX-License-Identifier: Apache-2.0
// Digitally controlled oscillator with frequency-locked loop and built-in self-test.
`default_nettype none

module tt_um_ttgf_dco (
    input  wire [7:0] ui_in,    // FLL target / BIST byte select
    output wire [7:0] uo_out,   // S (FLL) or BIST result byte
    input  wire [7:0] uio_in,   // [0] mode, [1] run, [3:2] window select
    output wire [7:0] uio_out,  // [4] locked, [5] done, [6] pass, [7] pre16
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  wire        dco_en, dco_out, pre16, gate, cnt_clr_n, cnt_active;
  wire [2:0]  sel_tap, sel_fine;
  wire [15:0] cnt;
  wire        locked, done, pass;

  ttgf_dco u_dco (.en(dco_en), .tap(sel_tap), .fine(sel_fine), .out(dco_out));
  ttgf_div16 u_div (.in(dco_out), .rst_n(rst_n), .pre16(pre16));
  ttgf_fcount u_cnt (.pre16(pre16), .clr_n(cnt_clr_n), .gate(gate), .cnt(cnt), .active(cnt_active));

  ttgf_ctrl u_ctrl (
      .clk(clk), .rst_n(rst_n), .run_raw(uio_in[1]), .ena_raw(ena),
      .mode_in(uio_in[0]), .wsel_in(uio_in[3:2]), .ui_in(ui_in),
      .cnt(cnt), .cnt_active(cnt_active),
      .dco_en(dco_en), .sel_tap(sel_tap), .sel_fine(sel_fine), .gate(gate), .cnt_clr_n(cnt_clr_n),
      .uo_out(uo_out), .locked(locked), .done(done), .pass(pass)
  );

  assign uio_out = {pre16, pass, done, locked, 4'b0000};
  assign uio_oe  = 8'b11110000;

  wire _unused = &{uio_in[7:4], 1'b0};
endmodule
