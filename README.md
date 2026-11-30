# ttgf-dco: DCO with frequency-locked loop and built-in self-test

Tiny Tapeout GF180 tile `tt_um_ttgf_dco` (1x1, digital only). See `docs/info.md` for operation and the hardware test plan.

## Reproduction notes

- Local flow: IIC-OSIC-TOOLS image 2026.09 (tag from its `IIC_OSIC_TOOLS_VERSION`), LibreLane 3.1.0.dev3, PDK gf180mcuD revision 1689ac3f, no container engine, with a small local patch for the image's OpenSTA scene API. The patch and wrapper scripts are not part of this folder.
- CI toolchain (from the template workflows): `TinyTapeout/tt-gds-action@ttgf26c`, LibreLane 3.0.14 and PDK e8daeda7, cocotb 2.1.0, pytest 8.4.2.
- Local numbers (area, utilisation, timing) are indicative and are not CI numbers.
- RTL tests: `cd test && make` (Icarus, cocotb 2.1.0). `test/cell_models.v` holds behavioural models with ps delays for simulation only; it is not in the synthesis file list. The delays of `buf_2` and `dffrnq_1` are assumptions.
