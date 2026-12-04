Team: Giridhar Reddy Karnati, Aditya Ubarhande

## How it works

A ring oscillator built from instantiated GF180 library cells is the digitally controlled oscillator (DCO). It is a `nand2_1` enable gate followed by 98 `inv_1`. Eight feedback taps (at 15, 27, 39, 51, 63, 75, 87 and 99 inverting stages) feed two `mux4_1` and one `mux2_1` (coarse selection). Three fine stages follow, each a `mux2_1` that picks a wire or a chain of 1, 2 or 4 `buf_1` (fine word 0 to 5 is used). The speed code S (0 to 47, 47 fastest) maps to D = 47 - S, tap = D div 6, fine = D mod 6.

The DCO output goes through a `buf_2` and four toggle flip-flops (ripple divide by 16); the last stage is `pre16`. A 16-bit counter runs on `pre16`. The `clk` domain opens a gate for a window of W `clk` cycles, waits at least 3 `clk` cycles after the gate closes (the counter has then stopped), and only then reads the count. The gate is passed into the `pre16` domain through two flops, and the counter's running flag is passed back through two `clk` flops, so the count is never read while it can change.

Count = f_dco / 16 x W / f_clk. Window W = 256, 1024, 4096 or 16384 clk cycles for `uio_in[3:2]` = 0 to 3. The counter wraps at 65535 (it does not saturate), so the count is only valid if f_pre16_max x W / f_clk is below 65535, with f_pre16 = f_dco / 16. Worked example, W = 16384: at f_clk = 10 MHz and f_pre16 = 15 MHz (the estimated maximum; cap-only extraction, fast corner) the count is 15e6 x 16384 / 10e6 = 24 576, fine; at f_clk = 3 MHz it would be 81 920 and wrap. The limit is f_clk above about 3.8 MHz at 15 MHz `pre16`. A wrapped count looks small to the FLL and to BIST.

The count-enable flop of the counter is clocked on the falling edge of `pre16`, so that the delay cells the flow adds to the `pre16` net cannot cause a hold race. The `pre16` domain was checked by static timing analysis with `pre16` defined as a clock on the CI netlist and SPEF (pre-silicon, not measured): hold slack at least +0.31 ns in every group (g1 to g2, g2 to counter, counter to counter) at tt, ss and ff with a 0.9 early / 1.1 late derate on all paths (met, thin; without derate at least +0.65 ns).

`uio_in[0]` (mode) and `uio_in[3:2]` (window) are latched on each rising edge of `uio_in[1]` (run) and are 0 after reset. Changes while running are ignored until the next run rising edge.

Pause rule: the DCO enable is 0 whenever run = 0, rst_n = 0 or ena = 0. Any change of S, and any turn-on, follows: enable low at least 4 clk cycles, S changes, enable low at least 4 more clk cycles, enable high, the counter gate opens 2 clk cycles later.

**FLL (mode 0).** On the run edge S = 24. Each step: measure the count over W, target T = 4 x `ui_in` (read live). count < T raises S by 1, count > T lowers S by 1 (clipped to 0 and 47). `locked` = 1 when the direction reverses between two consecutive measurements, or when |count - T| <= T/32. While locked, S is held and measurement continues; if |count - T| > T/16 the loop unlocks and resumes. `uo_out` = {2'b00, S}. When run goes low the loop aborts, the DCO is off, `locked` = 0 and S stays on `uo_out` until the next run or reset.

**BIST (mode 1).** On the run edge S sweeps 0 to 47, each with the pause rule and window W. The loop records the smallest and largest 16-bit count and the number of violations (count at S+1 below count at S minus 1). `osc_ok` = 1 if every count >= 1. `done` = 1 at the end. `pass` = 1 if `osc_ok`, max >= 2.5 x min (limit assumed; about 4.4 to 4.6 expected from the post-layout estimate, pre-silicon estimate, cap-only, not measured) and violations = 0. If run goes low before the end, `done` = 0 and `pass` = 0. Results persist after run goes low until the next run rising edge or reset. `ui_in[2:0]` (live) selects the byte on `uo_out`:

| ui_in[2:0] | byte |
|---|---|
| 0 | {done, pass, osc_ok, 5'b0} |
| 1 | min, low byte |
| 2 | min, high byte |
| 3 | max, low byte |
| 4 | max, high byte |
| 5 | violations (8 bit, saturating) |
| 6, 7 | 0 |

## How to test

RTL tests (cocotb 2.1.0, Icarus, behavioural cell models with ps delays in `test/cell_models.v`): `cd test && make`. There are 7 RTL tests: `test_all` (T1 reset, T2 FLL lock at three targets, T3 pause rule, T4 BIST, T5 stop on run = 0 and ena = 0, T6 window select, T7 boundaries, T8a to T8e persistence, aborts, latching, reset mid-run), `test_bist_inject` (injected counts: threshold, violations, zero count, extremes, flat counts), `test_window_gate` (gate length for all four windows), `n16_t3_pause_every_turn_on`, `n16_t8b_abort_mid_bist`, `n16_t8d_abort_after_lock` and `n16_g3_byte_mux_latched_mode`. The last full local run (not CI) had 9 tests defined: 7 PASS, 0 FAIL, 2 skipped (the gate-level tests), 48 PASS checks; it takes about 30 minutes. At gate level (`GATES=yes`, CI) the 7 RTL tests are skipped and 2 tests run: `test_gl_notice` (log only, cannot fail) and `test_gl_safe` (G1 reset state, G2 `ena` = 0 and run = 0 keeps pre16 constant, G3 gate-level idle: `uo` = {00,S} = 0 for `ui_in` 6 and 7 (the byte mux itself is checked by `n16_g3_byte_mux_latched_mode` in RTL), G4 `rst_n` behaviour). CI test counts are not stated here. The RTL timing uses assumed cell delays (tt, 27 C, 3.3 V); it shows function, not silicon frequency.

## Hardware test plan

### Setup

Power 3.3 V as for any Tiny Tapeout board. Clock `clk` at 10 MHz (the value in `info.yaml`). Hold `rst_n` low, then high: `rst_n` low resets everything and the DCO is off. `ena` is driven by the board. Connect a logic analyser or counter to `uio[7]` (`pre16`) if wanted.

### Pin map

| pin | function |
|---|---|
| ui_in[7:0] | FLL target / 4; in BIST mode bits [2:0] select the readout byte |
| uo_out[7:0] | FLL: {00, S[5:0]}; BIST: selected byte |
| uio[0] | mode (0 FLL, 1 BIST), input, latched on the run edge; the latched mode selects what `uo_out` shows |
| uio[1] | run (input): rising edge starts, low aborts |
| uio[3:2] | window select, inputs, latched on the run edge (W = 256, 1024, 4096, 16384 clk cycles) |
| uio[4] | locked (out) |
| uio[5] | done (out) |
| uio[6] | pass (out) |
| uio[7] | pre16 (out), about 15 MHz at most (estimate: cap-only extraction, fast corner; the design was checked with a 10 MHz clk and below) |

`uio_oe` = 8'b11110000: `uio[3:0]` are inputs and `uio_out[3:0]` = 0; `uio[7:4]` are outputs.

### Procedure

1. Reset. With run low (`uio[1]` = 0), set `uio[0]` = mode and `uio[3:2]` = window select, and `ui_in` = target; then raise `uio[1]` (run). Example, FLL with W = 1024 and ui_in = 96: set `uio_in` = 0x04 (mode 0, run 0, window select 1), `ui_in` = 96, then `uio_in` = 0x06 (run 1). For BIST with W = 1024 use 0x05, then 0x07.
2. FLL: wait until `uio[4]` (locked) is 1, then read S on `uo[5:0]` (`uo[7:6]` = 0). Estimate, not measured: with the example above (60 MHz target, count 384) S is about 23 at tt, 27 C, 3.30 V (estimate: S = 23 gives 60.03 MHz, S = 22 gives 58.62 MHz), about 42 to 43 at ss, 85 C, 2.97 V and about 5 to 6 at ff, -40 C, 3.63 V. Change `ui_in` and watch S follow.
3. BIST: set `uio[0]` = 1, raise run, wait for `uio[5]` (done), then step `ui_in[2:0]` from 0 to 5 and read `uo_out` (byte table above; expected byte 0 = 0xE0 on a pass, byte 5 = 0).
4. Drop run to stop.

### Measured characterisation plan (to be done on silicon; nothing here is measured yet)

1. Connect a frequency counter to `uio[7]` (`pre16`). The DCO frequency is 16 times the reading.
2. With W = 1024 (`uio_in[3:2]` = 1) and a 10 MHz clk, run the FLL (mode 0) at several `ui_in` values (for example 40, 60, 80, 96, 110, 120, 140), wait for `locked`, record S from `uo_out` and the `pre16` frequency.
3. Plot DCO frequency (16 x `pre16`) against S, and locate the coarse steps (expected near S = 11 to 12 and 17 to 18, about 10.5 to 12 percent and 18 to 21 percent relative to the slower code; estimate).
4. Run BIST (mode 1) and read the bytes as in the table: expect `pass` = 1, max/min about 4.4 to 4.6 (estimate), violations 0, byte 0 = 0xE0.
5. Compare with the estimates in this document (for example S about 23 at 60 MHz at tt; 53.9 to 74.7 MHz common window) and note the differences. All expected values here are pre-silicon estimates and silicon may differ.

Choosing the target: ui_in = f_dco x W / (16 x f_clk x 4). Example: f_dco = 90 MHz, W = 256, f_clk = 10 MHz gives ui_in = 90e6 x 256 / (16 x 10e6 x 4) = 36 (count 144).

### Expected results

FLL lock accuracy: a lock by direction reversal can leave the count off the target by up to one speed-code step (typically 1 to 3 percent inside a tap, up to about 5.7 percent in the fastest steps, and 10.5 to 12.2 percent (S = 11 to 12) and 17.7 to 21.1 percent (S = 17 to 18) across the two coarse boundaries, up to about 21 percent at ss; steps are relative to the slower code, see Step size); a lock by |count - T| <= T/32 is within 3.1 percent. The RTL test accepts 4 percent. At 3.3 V, 27 C the estimate (routed capacitance, cap-only, not measured, CI layout) is f_dco from about 31 MHz (S = 0) to about 139 MHz (S = 47), so ui_in from about 13 to 55 can lock at W = 256 and 10 MHz; targets outside the range drive S to 0 or 47 with `locked` = 0. BIST: done = 1, pass = 1, max/min about 4.4 to 4.6, violations 0, byte 0 = 0xE0 on a pass. These are pre-silicon estimates (cap-only, not measured); silicon will differ.

### Choosing W and ui_in

Rule: 4 x ui_in (the target count) should land between 100 and 1000 counts. Below 100 the count step of 1 is more than 1 percent of the target; above 1000 the window is longer than needed.

ui_in = f x W / (16 x f_clk x 4), with f_clk = 10 MHz:

| target f_dco | ui_in at W = 256 | ui_in at W = 1024 |
|---|---|---|
| 60 MHz | 24 (count 96, just below 100) | 96 (count 384) |
| 75 MHz | 30 (count 120) | 120 (count 480) (above the estimated common window, see below) |
| 90 MHz | 36 (count 144) | 144 (count 576) |

Default W = 1024 (`uio_in[3:2]` = 1). Recommended example: W = 1024 and ui_in = 96 at a 10 MHz clk give a target count of 384 (inside the 100 to 1000 rule), which is f = 384 x 16 x 10 MHz / 1024 = 60.0 MHz. Estimate (routed capacitance, cap-only, CI layout, not measured): the common window of frequencies that all three conditions (tt 27 C 3.30 V, ss 85 C 2.97 V, ff -40 C 3.63 V) can reach is 53.9 to 74.7 MHz, and 60 MHz lies inside it and outside the coarse steps listed under Step size. Per-condition ranges: tt 30.9 to 138.7 MHz, ss 16.4 to 74.7 MHz, ff 53.9 to 239.4 MHz. Silicon may differ.

W = 4096 at a 10 MHz clk reaches at most ui_in = 255, which is 255 x 16 x 10 x 4 / 4096 = 39.8 MHz; it is meant for slower clocks. W = 16384 is for slower clocks still.

Tuning range: one chip at one condition covers about 4.4 to 4.6 times between S = 0 and S = 47 in the post-layout estimate (4.48, 4.55 and 4.44 at tt, ss, ff; the earlier local-layout estimate was about 3.3 to 3.4 times; all pre-silicon estimates, cap-only, not measured, silicon may differ), so the BIST max/min count ratio is expected to be in that range (pass limit 2.5). Across process, voltage and temperature the absolute frequency moves by much more than this.

Step size (estimate, CI layout, cap-only, not measured): A step is defined as (f_fast - f_slow) / f_slow, relative to the slower code, because the FLL lock error is relative to the target. Adjacent speed codes differ by about 1 to 3 percent inside a tap (median about 2.4 percent, up to about 5.4 to 5.7 percent in the fastest steps, S = 46 to 47). Of the seven tap boundaries, two are small (1.1 to 1.4 percent), three are 4.6 to 5.7 percent, and two coarse boundaries are large: S = 11 to 12 is 10.5 to 12.2 percent and S = 17 to 18 is 17.7 to 21.1 percent, depending on the condition (tt, ss, ff). For ff the S = 11 to 12 step is 64.8 to 71.6 MHz, which is inside the common window; the other coarse steps lie outside it. Where the coarse steps fall depends on the chip's speed, so for some chips and targets the FLL result can be one coarse step away from the target. The in-window step criterion of at most 6 percent is NOT MET (largest in-window step 10.52 percent, ff, S = 11 to 12; relative to the faster code the same step is 9.52 percent, which is the figure older notes give). The FLL locks when the count is within plus or minus T/32 of the target, or when the direction reverses between two measurements, so a boundary step can leave the final count several percent from the target. Because the hold band is T/16 = 6.25 percent, `locked` can flicker (lock and unlock on alternate measurements) in a narrow target band next to a coarse step.

A glitch on the `run` pin that is too short for the two-flop synchroniser to see can still clear the DCO enable (it is cleared asynchronously) and stop the DCO for the rest of one measurement; that count is then far too low and the FLL takes one wrong step, or BIST shows a violation or `osc_ok` = 0. Keep `run` free of glitches.

Clock: timing was checked in CI at a 100 ns clk period (10 MHz; nine corners; worst setup slack +50.06 ns at max ss, worst hold +0.164 ns at min ff (met, thin); the `pre16` domain is not timed by the flow, see Known limitations). At 50 MHz a local check fails at the slow corner by 4.9 ns (indicative, not a CI number). The intended clk is therefore 10 MHz or below.

### RF and analog limits

The design has no analog pins. The only fast signal leaving the chip is `pre16` (the DCO frequency divided by 16, about 15 MHz at most (estimate: cap-only extraction, fast corner; the design was checked with a 10 MHz clk and below)); the DCO itself (up to about 240 MHz in the estimate) never leaves the chip.

## Known limitations

- The 22 flops clocked by `pre16` or by the divider chain (the 16 counter flops, the two gate-synchroniser flops, the 4 divider flops) are not timed by the flow's static timing analysis. A separate STA with `pre16` defined as a clock (see How it works) covers g1, g2 and the counter; the divider chain is not covered.
- All frequency numbers are cap-only estimates; none is measured silicon.
- KLayout LVS was not done. The flow's own Netgen LVS shows 0 errors.
- The gate-level test covers only the safe cases (reset, idle, `ena` = 0), because the ring needs delays to oscillate and the gate-level run has none.
- The CI gate-level test is zero-delay and runs only the gate-level safe checks. A separate zero-delay co-simulation of the RTL against the routed netlist (the ring replaced by a model, inputs driven on the falling clock edge) gave 0 output differences in 4,331,875 cycles, and two deliberate netlist mutants were detected (label: cross-check). It is not a formal equivalence check and it does not cover the ring, the divider, timing or metastability.
- Max-slew violations (limit 3.0 ns) in the CI run, by corner: 11 at nom tt (3.14 ns) and max tt (3.34 ns), 298 at nom ss (5.84 ns), 251 at min ss (5.53 ns), 349 at max ss (6.21 ns), none at the ff corners and min tt. They are on the counter reset net (`RN` pins, 6.21 ns at max ss), on 17 `CLK` pins of the `pre16` domain (3.3 to 4.8 ns at the ss corners) and on many gate inputs in the `clk` domain. One max-cap (0.244 to 0.262 pF against 0.200) and one max-fanout violation (16 against 10) on `clkbuf_0_clk/Z` occur at all nine corners.

## External hardware

None.
