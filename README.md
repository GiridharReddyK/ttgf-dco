# ttgf-dco: DCO with frequency-locked loop and built-in self-test

Team: Giridhar Reddy Karnati, Aditya Ubarhande

Tiny Tapeout GF180 tile `tt_um_ttgf_dco` (1x1, digital only). See `docs/info.md` for operation and the hardware test plan.

## Reproduction notes

- Local flow: IIC-OSIC-TOOLS image 2026.09 (tag from its `IIC_OSIC_TOOLS_VERSION`), LibreLane 3.1.0.dev3, PDK gf180mcuD revision 1689ac3f, no container engine, with a small local patch for the image's OpenSTA scene API. The patch and wrapper scripts are not part of this folder.
- CI toolchain (from the template workflows): `TinyTapeout/tt-gds-action@ttgf26c`, LibreLane 3.0.14 and PDK version 54435919abffb937387ec956209f9cf5fd2dfbee (as printed in the CI `pdk.json`), cocotb 2.1.0, pytest 8.4.2.
- Local numbers (area, utilisation, timing) are indicative and are not CI numbers.
- RTL tests: `cd test && make` (Icarus, cocotb 2.1.0). `test/cell_models.v` holds behavioural models with ps delays for simulation only; it is not in the synthesis file list. The delays of `buf_2` and `dffrnq_1` are assumptions.

## Tests

- RTL (`cd test && make`, Icarus + cocotb 2.1.0): 7 tests: `test_all` (T1 reset, T2 FLL lock at three targets, T3 pause rule, T4 BIST, T5 stop on run = 0 and ena = 0, T6 window select, T7 boundaries, T8a to T8e), `test_bist_inject`, `test_window_gate`, `n16_t3_pause_every_turn_on`, `n16_t8b_abort_mid_bist`, `n16_t8d_abort_after_lock`, `n16_g3_byte_mux_latched_mode`. Last full local run (not CI): 7 PASS, 0 FAIL, 48 PASS checks, 2 gate-level tests skipped.
- Gate-level (`GATES=yes`, CI): 2 tests that never start the ring. `test_gl_notice` only logs. `test_gl_safe` has G1 reset state, G2 ena = 0 and run = 0 keeps pre16 constant, G3 gate-level idle (`uo` = {00,S} = 0 for `ui_in` 6 and 7; the byte mux is checked by `n16_g3_byte_mux_latched_mode` in RTL) and G4 rst_n behaviour. The 7 RTL tests are skipped in gate-level mode. CI test counts are not stated here.

## Known limitations

- No gate-level simulation of the oscillating DCO. The CI gate-level run is zero-delay (no SDF), so a combinational ring does not oscillate there; FLL and BIST are verified at RTL only.
- The CI gate-level test is zero-delay and runs only the gate-level safe checks. A separate zero-delay co-simulation of the RTL against the routed netlist (the ring replaced by a model, inputs driven on the falling clock edge) gave 0 output differences in 4,331,875 cycles, and two deliberate netlist mutants were detected (label: cross-check). It is not a formal equivalence check and it does not cover the ring, the divider, timing or metastability.
- The local flow differs from CI (LibreLane and PDK versions, local patch); area, utilisation and timing numbers here are indicative.
- Timing was checked in CI at a 100 ns clk period (nine corners: worst setup +50.06 ns at max ss, worst hold +0.164 ns at min ff, met, thin). At 50 MHz a local check fails at the slow corner by 4.9 ns (indicative). Intended clk is 10 MHz or below.
- The frequency figures are estimates from cap-only simulation with routed capacitance; they are not measured silicon. Tuning range of one chip about 4.4 to 4.6 times in the post-layout estimate (about 3.3 to 3.4 in the earlier local-layout estimate); the estimated common window over three conditions (tt, ss, ff) is 53.9 to 74.7 MHz (tt 30.9 to 138.7, ss 16.4 to 74.7, ff 53.9 to 239.4 MHz). Recommended example: W = 1024, ui_in = 96, 60 MHz (estimate: S about 23 at tt). Absolute frequency varies much more over process, voltage and temperature than the tuning range of one chip.
- The 22 flops clocked by `pre16` or the divider chain are not timed by the flow's static timing analysis. The count-enable flop g2 is clocked on the falling edge of `pre16` so that the delay cells the flow adds to the `pre16` net cannot cause a hold race; a separate STA with `pre16` defined as a clock on the CI netlist shows hold at least +0.31 ns in every group at tt, ss and ff with a 0.9 / 1.1 derate (met, thin; estimate, not silicon).
- The counter wraps at 65535; the count is valid only if f_pre16_max x W / f_clk is below 65535 (W = 16384 needs f_clk above about 3.8 MHz at 15 MHz `pre16`). The `pre16` maximum is about 15 MHz at most (estimate: cap-only extraction, fast corner; the design was checked with a 10 MHz clk and below).
- A glitch on `run` too short for the two-flop synchroniser can stop the DCO for one measurement. FLL lock accuracy is within one speed-code step (the RTL test accepts 4 percent); `locked` can flicker next to a coarse step.
- KLayout LVS was not done; the flow's Netgen LVS shows 0 errors.
- Max-slew violations in CI (limit 3.0 ns): 11 at nom tt and max tt, 298 nom ss, 251 min ss, 349 max ss (worst 6.21 ns, counter reset net; 17 `pre16`-domain CLK pins at 3.3 to 4.8 ns at the ss corners), none at the ff corners and min tt. One max-cap and one max-fanout violation on `clkbuf_0_clk/Z` at all nine corners.
- In the estimate the largest adjacent speed-code step inside the common window is 10.52 percent (ff, S = 11 to 12) against a 6 percent criterion (NOT MET, accepted and documented). A step is (f_fast - f_slow) / f_slow, relative to the slower code, because the FLL lock error is relative to the target; relative to the faster code the same step is 9.52 percent (the figure in older notes). The two coarse tap boundaries are S = 11 to 12 (10.5 to 12.2 percent) and S = 17 to 18 (17.7 to 21.1 percent), so for some chips and targets the FLL result can be one coarse step from the target. Estimate, cap-only, not measured.
