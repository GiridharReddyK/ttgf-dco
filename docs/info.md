## How it works

A ring oscillator built from instantiated GF180 library cells is the digitally controlled oscillator (DCO). It is a `nand2_1` enable gate followed by 98 `inv_1`. Eight feedback taps (at 15, 27, 39, 51, 63, 75, 87 and 99 inverting stages) feed two `mux4_1` and one `mux2_1` (coarse selection). Three fine stages follow, each a `mux2_1` that picks a wire or a chain of 1, 2 or 4 `buf_1` (fine word 0 to 5 is used). The speed code S (0 to 47, 47 fastest) maps to D = 47 - S, tap = D div 6, fine = D mod 6.

The DCO output goes through a `buf_2` and four toggle flip-flops (ripple divide by 16); the last stage is `pre16`. A 16-bit counter runs on `pre16`. The `clk` domain opens a gate for a window of W `clk` cycles, waits at least 3 `clk` cycles after the gate closes (the counter has then stopped), and only then reads the count. The gate is passed into the `pre16` domain through two flops, and the counter's running flag is passed back through two `clk` flops, so the count is never read while it can change.

Count = f_dco / 16 x W / f_clk. Window W = 256, 1024, 4096 or 16384 clk cycles for `uio_in[3:2]` = 0 to 3.

`uio_in[0]` (mode) and `uio_in[3:2]` (window) are latched on each rising edge of `uio_in[1]` (run) and are 0 after reset. Changes while running are ignored until the next run rising edge.

Pause rule: the DCO enable is 0 whenever run = 0, rst_n = 0 or ena = 0. Any change of S, and any turn-on, follows: enable low at least 4 clk cycles, S changes, enable low at least 4 more clk cycles, enable high, the counter gate opens 2 clk cycles later.

**FLL (mode 0).** On the run edge S = 24. Each step: measure the count over W, target T = 4 x `ui_in` (read live). count < T raises S by 1, count > T lowers S by 1 (clipped to 0 and 47). `locked` = 1 when the direction reverses between two consecutive measurements, or when |count - T| <= T/32. While locked, S is held and measurement continues; if |count - T| > T/16 the loop unlocks and resumes. `uo_out` = {2'b00, S}. When run goes low the loop aborts, the DCO is off, `locked` = 0 and S stays on `uo_out` until the next run or reset.

**BIST (mode 1).** On the run edge S sweeps 0 to 47, each with the pause rule and window W. The loop records the smallest and largest 16-bit count and the number of violations (count at S+1 below count at S minus 1). `osc_ok` = 1 if every count >= 1. `done` = 1 at the end. `pass` = 1 if `osc_ok`, max >= 2.5 x min (limit assumed; about 3.5 expected) and violations = 0. If run goes low before the end, `done` = 0 and `pass` = 0. Results persist after run goes low until the next run rising edge or reset. `ui_in[2:0]` (live) selects the byte on `uo_out`:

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

RTL tests (cocotb, Icarus, behavioural cell models with ps delays in `test/cell_models.v`): `cd test && make`. They cover reset, FLL lock at three targets, the pause rule, BIST, run/ena stop, window select, boundaries and invalid input. The RTL timing uses assumed cell delays (tt, 27 C, 3.3 V); it shows function, not silicon frequency.

## Hardware test plan

### Setup

Power 3.3 V as for any Tiny Tapeout board. Clock `clk` at 10 MHz (the value in `info.yaml`). Hold `rst_n` low, then high. `ena` is driven by the board. Connect a logic analyser or counter to `uio[7]` (`pre16`) if wanted.

### Pin map

| pin | function |
|---|---|
| ui_in[7:0] | FLL target / 4; in BIST mode bits [2:0] select the readout byte |
| uo_out[7:0] | FLL: {00, S[5:0]}; BIST: selected byte |
| uio[0] | mode (0 FLL, 1 BIST), latched on the run edge |
| uio[1] | run |
| uio[3:2] | window select (W = 256, 1024, 4096, 16384 clk cycles) |
| uio[4] | locked (out) |
| uio[5] | done (out) |
| uio[6] | pass (out) |
| uio[7] | pre16 (out), at most about 19 MHz |

### Procedure

1. Reset. Set `uio[3:0]` = mode and window, `ui_in` = target, then raise `uio[1]` (run).
2. FLL: wait until `uio[4]` (locked) is 1, then read S on `uo[5:0]`. Change `ui_in` and watch S follow.
3. BIST: set `uio[0]` = 1, raise run, wait for `uio[5]` (done), then step `ui_in[2:0]` from 0 to 5 and read `uo_out`.
4. Drop run to stop.

Choosing the target: ui_in = f_dco x W / (16 x f_clk x 4). Example: f_dco = 90 MHz, W = 256, f_clk = 10 MHz gives ui_in = 90e6 x 256 / (16 x 10e6 x 4) = 36 (count 144).

### Expected results

FLL locks with the count within about 3 percent of 4 x ui_in. At 3.3 V, 27 C the pre-layout estimate is f_dco from 52 MHz (S = 0) to 181 MHz (S = 47), so ui_in from about 20 to 70 can lock at W = 256 and 10 MHz; targets outside the range drive S to 0 or 47 with `locked` = 0. BIST: done = 1, pass = 1, max/min about 3.5, violations 0, byte 0 = 0xE0 on a pass. These are pre-layout estimates; measured values will differ.

### RF and analog limits

The design has no analog pins. The only fast signal leaving the chip is `pre16` (the DCO frequency divided by 16, at most about 19 MHz); the DCO itself (up to about 300 MHz) never leaves the chip.

## External hardware

None.
