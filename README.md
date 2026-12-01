# ttgf-dco: DCO with frequency-locked loop and built-in self-test

Team: Giridhar Reddy Karnati, Aditya Ubarhande

Tiny Tapeout GF180 tile `tt_um_ttgf_dco` (1x1, digital only). See `docs/info.md` for operation and the hardware test plan.

## Reproduction notes

- Local flow: IIC-OSIC-TOOLS image 2026.09 (tag from its `IIC_OSIC_TOOLS_VERSION`), LibreLane 3.1.0.dev3, PDK gf180mcuD revision 1689ac3f, no container engine, with a small local patch for the image's OpenSTA scene API. The patch and wrapper scripts are not part of this folder.
- CI toolchain (from the template workflows): `TinyTapeout/tt-gds-action@ttgf26c`, LibreLane 3.0.14 and PDK e8daeda7, cocotb 2.1.0, pytest 8.4.2.
- Local numbers (area, utilisation, timing) are indicative and are not CI numbers.
- RTL tests: `cd test && make` (Icarus, cocotb 2.1.0). `test/cell_models.v` holds behavioural models with ps delays for simulation only; it is not in the synthesis file list. The delays of `buf_2` and `dffrnq_1` are assumptions.

## Tests

- RTL (`cd test && make`, Icarus + cocotb 2.1.0, 13 checks): T1 reset, T2 FLL lock at three targets, T3 pause rule, T4 BIST, T5 stop on run = 0 and ena = 0, T6 window select, T7 boundaries, T8a to T8e invalid input and aborts.
- Gate-level (`GATES=yes`, CI): four tests that never start the ring, G1 reset state, G2 ena = 0 and run = 0 keeps pre16 constant, G3 BIST idle byte select 6 and 7, G4 rst_n behaviour. The functional tests are skipped in gate-level mode.

## Known limitations

- No gate-level simulation of the oscillating DCO. The CI gate-level run is zero-delay (no SDF), so a combinational ring does not oscillate there; FLL and BIST are verified at RTL only.
- The local flow differs from CI (LibreLane and PDK versions, local patch); area, utilisation and timing numbers here are indicative.
- Timing was checked locally at a 10 MHz clk only; at 50 MHz it fails at the slow corner by 4.9 ns (indicative). Intended clk is 10 MHz or below.
- The frequency figures are estimates from cap-only simulation with routed capacitance; they are not measured silicon. Tuning range of one chip roughly 3.5 to 4.5 times (estimate); the estimated common window over three conditions is 58.7 to 79.3 MHz. Absolute frequency varies much more over process, voltage and temperature than the tuning range of one chip.
- The 22 flops clocked by `pre16` or the divider chain are not timed by the flow's static timing analysis.
- KLayout LVS was not done; the flow's Netgen LVS shows 0 errors.
- 11 max-slew violations (3.14 ns against 3.0 ns) on the reset net of the counter.
- In the estimate the largest adjacent speed-code step inside the common window is 6.16 percent against a 6 percent criterion (NOT MET, accepted and documented; a few tap-boundary steps are above 6 percent).
