// SPDX-License-Identifier: Apache-2.0
// Controller: FLL (mode 0) and BIST (mode 1) sequencer, clk domain. See docs/info.md.
`default_nettype none

module ttgf_ctrl (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        run_raw,
    input  wire        ena_raw,
    input  wire        mode_in,
    input  wire [1:0]  wsel_in,
    input  wire [7:0]  ui_in,
    input  wire [15:0] cnt,
    input  wire        cnt_active,
    output reg         dco_en,
    output reg  [2:0]  sel_tap,
    output reg  [2:0]  sel_fine,
    output reg         gate,
    output reg         cnt_clr_n,
    output wire [7:0]  uo_out,
    output wire        locked,
    output wire        done,
    output wire        pass
);
  localparam [3:0] ST_IDLE = 4'd0, ST_PRE = 4'd1, ST_CHG = 4'd2, ST_POST = 4'd3, ST_EN = 4'd4,
                   ST_ENW = 4'd5, ST_GATE = 4'd6, ST_CLOSE = 4'd7, ST_TAIL = 4'd8, ST_DEC = 4'd9,
                   ST_FIN = 4'd10;

  reg  [3:0]  st;
  reg  [1:0]  run_s, ena_s;
  reg         run_prev;
  reg  [7:0]  ui_s1, ui_s2;
  reg  [2:0]  cfg_s1, cfg_s2;
  reg  [1:0]  ack;
  reg         mode_l;
  reg  [1:0]  wsel_l;
  reg  [5:0]  S, s_pend, pc;
  reg  [13:0] wcnt;
  reg  [1:0]  prev_dir;          // 0 none, 1 raised S, 2 lowered S
  reg         locked_r, done_r, pass_r, osc_ok;
  reg  [15:0] bmin, bmax, prev_cnt;
  reg  [7:0]  viol;

  wire run_eff  = run_s[1] & ena_s[1];
  wire run_rise = run_eff & ~run_prev;

  // dco_en: cleared asynchronously by run = 0, ena = 0 or rst_n = 0; set only from state EN.
  wire en_rst_n = rst_n & run_raw & ena_raw;
  always @(posedge clk or negedge en_rst_n) begin
    if (!en_rst_n) dco_en <= 1'b0;
    else dco_en <= (st == ST_EN) |
                   (dco_en & ((st == ST_ENW) | (st == ST_GATE) | (st == ST_CLOSE) | (st == ST_TAIL)));
  end

  // speed code S -> tap and fine word: D = 47 - S, tap = D div 6, fine = D mod 6
  function [5:0] tapfine;
    input [5:0] s;
    reg [5:0] d;
    reg [2:0] t;
    reg [2:0] f;
    begin
      d = 6'd47 - s;
      t = (d >= 6'd42) ? 3'd7 : (d >= 6'd36) ? 3'd6 : (d >= 6'd30) ? 3'd5 : (d >= 6'd24) ? 3'd4 :
          (d >= 6'd18) ? 3'd3 : (d >= 6'd12) ? 3'd2 : (d >= 6'd6) ? 3'd1 : 3'd0;
      f = d - ({3'd0, t} * 6'd6);
      tapfine = {t, 3'd0} | {3'd0, f};
    end
  endfunction
  wire [5:0] tf_pend = tapfine(s_pend);

  // FLL comparison
  wire [16:0] cnt17 = {1'b0, cnt};
  wire [16:0] T17   = {5'b0, ui_s2, 4'b0} >> 2;           // 4 * ui_in
  wire        lt    = cnt17 < T17;
  wire        gt    = cnt17 > T17;
  wire [16:0] err   = lt ? (T17 - cnt17) : (cnt17 - T17);
  wire        in32  = err <= (T17 >> 5);
  wire        out16 = err > (T17 >> 4);
  wire [1:0]  dnow  = lt ? 2'd1 : gt ? 2'd2 : 2'd0;
  wire [5:0]  s_up  = (S == 6'd47) ? S : S + 6'd1;
  wire [5:0]  s_dn  = (S == 6'd0)  ? S : S - 6'd1;
  wire [5:0]  s_stp = lt ? s_up : gt ? s_dn : S;

  wire [18:0] max2  = {2'b0, bmax, 1'b0};
  wire [18:0] min5  = {1'b0, bmin, 2'b0} + {3'b0, bmin};

  function [13:0] wload;
    input [1:0] w;
    case (w)
      2'd0: wload = 14'd255;
      2'd1: wload = 14'd1023;
      2'd2: wload = 14'd4095;
      default: wload = 14'd16383;
    endcase
  endfunction

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st <= ST_IDLE; run_s <= 2'b00; ena_s <= 2'b00; run_prev <= 1'b0;
      ui_s1 <= 8'd0; ui_s2 <= 8'd0; cfg_s1 <= 3'd0; cfg_s2 <= 3'd0; ack <= 2'b00;
      mode_l <= 1'b0; wsel_l <= 2'd0; S <= 6'd0; s_pend <= 6'd0; pc <= 6'd0; wcnt <= 14'd0;
      sel_tap <= 3'd7; sel_fine <= 3'd5; gate <= 1'b0; cnt_clr_n <= 1'b0;
      prev_dir <= 2'd0; locked_r <= 1'b0; done_r <= 1'b0; pass_r <= 1'b0; osc_ok <= 1'b0;
      bmin <= 16'd0; bmax <= 16'd0; prev_cnt <= 16'd0; viol <= 8'd0;
    end else begin
      run_s    <= {run_s[0], run_raw};
      ena_s    <= {ena_s[0], ena_raw};
      run_prev <= run_eff;
      ui_s1    <= ui_in;
      ui_s2    <= ui_s1;
      cfg_s1   <= {wsel_in, mode_in};
      cfg_s2   <= cfg_s1;
      ack      <= {ack[0], cnt_active};

      if (st != ST_IDLE && !run_eff) begin
        // abort: DCO off (dco_en returns to 0 as st leaves the on states), S stays
        st <= ST_IDLE; gate <= 1'b0; cnt_clr_n <= 1'b0;
        if (mode_l) begin done_r <= 1'b0; pass_r <= 1'b0; end
        else locked_r <= 1'b0;
      end else begin
        case (st)
          ST_IDLE: begin
            cnt_clr_n <= 1'b0; gate <= 1'b0;
            if (run_rise) begin
              mode_l <= cfg_s2[0]; wsel_l <= cfg_s2[2:1];
              done_r <= 1'b0; pass_r <= 1'b0; locked_r <= 1'b0; prev_dir <= 2'd0;
              if (cfg_s2[0]) begin
                osc_ok <= 1'b1; bmin <= 16'hFFFF; bmax <= 16'd0; viol <= 8'd0; prev_cnt <= 16'd0;
                s_pend <= 6'd0;
              end else s_pend <= 6'd24;
              st <= ST_PRE; pc <= 6'd0;
            end
          end
          ST_PRE: begin
            cnt_clr_n <= 1'b0;
            if (pc == 6'd5) begin st <= ST_CHG; pc <= 6'd0; end else pc <= pc + 6'd1;
          end
          ST_CHG: begin
            S <= s_pend; sel_tap <= tf_pend[5:3]; sel_fine <= tf_pend[2:0];
            st <= ST_POST; pc <= 6'd0;
          end
          ST_POST: begin
            if (pc == 6'd5) begin st <= ST_EN; pc <= 6'd0; end else pc <= pc + 6'd1;
          end
          ST_EN: begin
            cnt_clr_n <= 1'b1; st <= ST_ENW; pc <= 6'd0;
          end
          ST_ENW: begin
            if (pc == 6'd1) begin gate <= 1'b1; wcnt <= wload(wsel_l); st <= ST_GATE; end
            else pc <= pc + 6'd1;
          end
          ST_GATE: begin
            if (wcnt == 14'd0) begin gate <= 1'b0; st <= ST_CLOSE; pc <= 6'd0; end
            else wcnt <= wcnt - 14'd1;
          end
          ST_CLOSE: begin
            if (!ack[1] || pc == 6'd63) begin st <= ST_TAIL; pc <= 6'd0; end
            else pc <= pc + 6'd1;
          end
          ST_TAIL: begin
            if (pc == 6'd2) st <= ST_DEC; else pc <= pc + 6'd1;
          end
          ST_DEC: begin
            cnt_clr_n <= 1'b0; pc <= 6'd0;
            if (!mode_l) begin
              // FLL
              prev_dir <= dnow;
              if (locked_r) begin
                if (out16) begin locked_r <= 1'b0; s_pend <= s_stp; end
                else s_pend <= S;
              end else if (in32) begin
                locked_r <= 1'b1; s_pend <= S;
              end else if (prev_dir != 2'd0 && dnow != 2'd0 && dnow != prev_dir) begin
                locked_r <= 1'b1; s_pend <= S;
              end else s_pend <= s_stp;
              st <= ST_PRE;
            end else begin
              // BIST
              if (cnt == 16'd0) osc_ok <= 1'b0;
              if (S == 6'd0 || cnt < bmin) bmin <= cnt;
              if (cnt > bmax) bmax <= cnt;
              if (S != 6'd0 && ({1'b0, cnt} + 17'd1) < {1'b0, prev_cnt} && viol != 8'd255)
                viol <= viol + 8'd1;
              prev_cnt <= cnt;
              if (S == 6'd47) st <= ST_FIN;
              else begin s_pend <= S + 6'd1; st <= ST_PRE; end
            end
          end
          ST_FIN: begin
            done_r <= 1'b1;
            pass_r <= osc_ok & (max2 >= min5) & (viol == 8'd0);
            st <= ST_IDLE;
          end
          default: st <= ST_IDLE;
        endcase
      end
    end
  end

  reg [7:0] bbyte;
  always @* begin
    case (ui_s2[2:0])
      3'd0: bbyte = {done_r, pass_r, osc_ok, 5'b00000};
      3'd1: bbyte = bmin[7:0];
      3'd2: bbyte = bmin[15:8];
      3'd3: bbyte = bmax[7:0];
      3'd4: bbyte = bmax[15:8];
      3'd5: bbyte = viol;
      default: bbyte = 8'd0;
    endcase
  end
  assign uo_out = mode_l ? bbyte : {2'b00, S};
  assign locked = locked_r;
  assign done   = done_r;
  assign pass   = pass_r;
endmodule
