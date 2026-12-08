// Rocket88 - A New 8-Bit Architecture
// Module: r88_alu
// Description: Arithmetic-Logic Unit
// See https://github.com/SlithyMatt/rocket88 for current code and documentation
//
// Timing: the result is combinational from the current inputs, so it can be
// put on intD (aluResult) in the same microcode step it is computed.
// At the end of every step without loadResult, the result is also latched.
// With loadResult set, the latched result is output instead of computing,
// so a result can be computed in one step and written back in a later one
// (e.g. SP +/- 1 while SP itself is the left operand). Holding loadResult
// with aluResult clear keeps the latched value for later steps.
//
// Never set rightSel and aluResult together without loadResult: the ALU would
// then be driving the same bus it is reading from.
//
// Carry convention (per the ISA sheet): for addition, carry out = carry; for
// subtraction, carry in and carry out are a borrow (SBC computes L - R - C).
// In 16-bit mode, the 8-bit right operand is sign-extended so it can be used
// as a relative offset.
//
// Overflow (V): set by an 8-bit binary add or subtract when the result's sign
// is wrong for two's complement: adding two values of the same sign gives the
// other sign, or subtracting a value of the other sign from L changes L's
// sign. It is cleared in decimal mode and by every other operation.

module r88_alu(
 	input sysClock,
	input clkEn,					// clock enable: a step ends only on a sysClock edge with clkEn high
	input [7:0] busIn,			// intD as driven by the other units (the right operand with rightSel)
	output [7:0] aluOut,			// the result, put on intD by the top level with aluResult
	output [7:0] highOut,
	input [7:0] regRight,
	input [15:0] regLeft,
	input regLeft16,
	input [2:0] aluOp,
	input carryIn,
	output carryOut,
	output overflowOut,		// two's complement overflow of an 8-bit add/subtract
	output signOut,			// sign of (possibly latched) 8-bit result
	output zeroOut,			// zero of (possibly latched) 8-bit result
	output zero16Out,			// zero of (possibly latched) 16-bit result
	input invOut,
	input decMode,
	input carryInEn,
	input rightSel,
	input aluResult,
	input loadResult
);

localparam ALU_PASS = 3'd0;
localparam ALU_SHL  = 3'd1;
localparam ALU_SHR  = 3'd2;
localparam ALU_ADD  = 3'd3;
localparam ALU_SUB  = 3'd4;
localparam ALU_OR   = 3'd5;
localparam ALU_AND  = 3'd6;
localparam ALU_XOR  = 3'd7;

wire [7:0] w_right = rightSel ? busIn : regRight;
wire [15:0] w_right16 = {{8{w_right[7]}}, w_right};
wire w_cin = carryInEn & carryIn;

// Combinational result
reg [7:0] c_low;
reg [7:0] c_high;
reg c_carry;
reg c_overflow;

// Scratch for arithmetic
reg [16:0] t_sum16;
reg [8:0] t_sum8;
reg [4:0] t_lo;
reg [4:0] t_hi;
reg t_borrowLo;
reg t_borrowHi;

always @(*) begin
	c_low = 8'h00;
	c_high = 8'h00;
	c_carry = carryIn;		// unchanged unless operation produces a carry
	c_overflow = 1'b0;
	t_sum16 = 17'h0;
	t_sum8 = 9'h0;
	t_lo = 5'h0;
	t_hi = 5'h0;
	t_borrowLo = 1'b0;
	t_borrowHi = 1'b0;

	case (aluOp)
		ALU_PASS: c_low = w_right;
		ALU_SHL: begin
			c_low = {w_right[6:0], w_cin};
			c_carry = w_right[7];
		end
		ALU_SHR: begin
			c_low = {w_cin, w_right[7:1]};
			c_carry = w_right[0];
		end
		ALU_ADD: begin
			if (regLeft16) begin
				t_sum16 = {1'b0, regLeft} + {1'b0, w_right16} + {16'h0000, w_cin};
				{c_high, c_low} = t_sum16[15:0];
				c_carry = t_sum16[16];
			end
			else if (decMode) begin
				t_lo = {1'b0, regLeft[3:0]} + {1'b0, w_right[3:0]} + {4'h0, w_cin};
				if (t_lo > 5'd9) t_lo = t_lo + 5'd6;
				t_hi = {1'b0, regLeft[7:4]} + {1'b0, w_right[7:4]} + {4'h0, t_lo[4]};
				if (t_hi > 5'd9) t_hi = t_hi + 5'd6;
				c_low = {t_hi[3:0], t_lo[3:0]};
				c_carry = t_hi[4];
			end
			else begin
				t_sum8 = {1'b0, regLeft[7:0]} + {1'b0, w_right} + {8'h00, w_cin};
				c_low = t_sum8[7:0];
				c_carry = t_sum8[8];
				c_overflow = (regLeft[7] == w_right[7]) && (c_low[7] != regLeft[7]);
			end
		end
		ALU_SUB: begin
			// w_cin is a borrow in; c_carry is a borrow out
			if (regLeft16) begin
				t_sum16 = {1'b0, regLeft} - {1'b0, w_right16} - {16'h0000, w_cin};
				{c_high, c_low} = t_sum16[15:0];
				c_carry = t_sum16[16];
			end
			else if (decMode) begin
				t_lo = {1'b0, regLeft[3:0]} - {1'b0, w_right[3:0]} - {4'h0, w_cin};
				t_borrowLo = t_lo[4];
				if (t_borrowLo) t_lo = t_lo - 5'd6;
				t_hi = {1'b0, regLeft[7:4]} - {1'b0, w_right[7:4]} - {4'h0, t_borrowLo};
				t_borrowHi = t_hi[4];
				if (t_borrowHi) t_hi = t_hi - 5'd6;
				c_low = {t_hi[3:0], t_lo[3:0]};
				c_carry = t_borrowHi;
			end
			else begin
				t_sum8 = {1'b0, regLeft[7:0]} - {1'b0, w_right} - {8'h00, w_cin};
				c_low = t_sum8[7:0];
				c_carry = t_sum8[8];
				c_overflow = (regLeft[7] != w_right[7]) && (c_low[7] != regLeft[7]);
			end
		end
		ALU_OR:  c_low = regLeft[7:0] | w_right;
		ALU_AND: c_low = regLeft[7:0] & w_right;
		ALU_XOR: c_low = regLeft[7:0] ^ w_right;
	endcase
end

wire [7:0] w_result = invOut ? ~c_low : c_low;

// Latched result
reg [7:0] r_low = 8'h00;
reg [7:0] r_high = 8'h00;
reg r_carry = 1'b0;
reg r_overflow = 1'b0;

always @(posedge sysClock) begin
	if (clkEn) begin
		if (!loadResult) begin
			r_low <= w_result;
			r_high <= c_high;
			r_carry <= c_carry;
			r_overflow <= c_overflow;
		end
	end
end

wire [7:0] w_out = loadResult ? r_low : w_result;

assign aluOut = w_out;
assign highOut = loadResult ? r_high : c_high;
assign carryOut = loadResult ? r_carry : c_carry;
assign overflowOut = loadResult ? r_overflow : c_overflow;
assign signOut = w_out[7];
assign zeroOut = (w_out == 8'h00);
assign zero16Out = (w_out == 8'h00) && (highOut == 8'h00);

endmodule
