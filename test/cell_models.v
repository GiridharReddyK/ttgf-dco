`timescale 1ns / 1ps
// Behavioural models of the library cells used by src/, for RTL simulation only (not in the synthesis list).
// Delays in ns are the mean rise/fall cell delays at tt 27 C 3.30 V from the cell-delay table of the project.
// buf_2 (0.15) and dffrnq_1 clock-to-Q (0.40) are ASSUMED values, not measured.
module gf180mcu_fd_sc_mcu7t5v0__inv_1 (input I, output ZN);
  assign #0.0705 ZN = ~I;
endmodule
module gf180mcu_fd_sc_mcu7t5v0__nand2_1 (input A1, input A2, output ZN);
  assign #0.0955 ZN = ~(A1 & A2);
endmodule
module gf180mcu_fd_sc_mcu7t5v0__buf_1 (input I, output Z);
  assign #0.1588 Z = I;
endmodule
module gf180mcu_fd_sc_mcu7t5v0__buf_2 (input I, output Z);
  assign #0.15 Z = I;
endmodule
module gf180mcu_fd_sc_mcu7t5v0__mux2_1 (input I0, input I1, input S, output Z);
  assign #0.302 Z = S ? I1 : I0;
endmodule
module gf180mcu_fd_sc_mcu7t5v0__mux4_1 (input I0, input I1, input I2, input I3, input S0, input S1, output Z);
  assign #0.3354 Z = S1 ? (S0 ? I3 : I2) : (S0 ? I1 : I0);
endmodule
module gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 (input CLK, input D, input RN, output reg Q);
  always @(posedge CLK or negedge RN)
    if (!RN) Q <= #0.40 1'b0;
    else Q <= #0.40 D;
endmodule
