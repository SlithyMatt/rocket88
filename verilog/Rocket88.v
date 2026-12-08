// Rocket88 - A New 8-Bit Architecture
// Module: Rocket88
// Description: Top-Level of Core
// See https://github.com/SlithyMatt/rocket88 for current code and documentation
//
// Each rising edge of sysClock with clkEn high is one microcode step (one row
// of the Microcode sheet in Rocket88.ods), so the enabled step rate is twice
// the rate of a full n/p cycle. resetReq, nmiReq and irq are active low.
//
// Clock enable: the core does nothing on a sysClock edge with clkEn low, and
// extA, readMem and writeMem hold. irq and resetReq are sampled, and an nmiReq
// edge is detected, only on enabled edges. A system can run the core from a fast
// clock at a lower step rate, or stretch a step until memory is ready (a wait
// state), by holding clkEn low. Tie clkEn high to run one step per clock.
//
// Data bus: dIn is read on the step's closing edge while readMem is high.
// dOut carries the data to write while writeMem is high, and is undefined
// otherwise. To connect a single bidirectional bus, drive it with dOut
// while writeMem is high and feed it back into dIn.
module Rocket88 (
	input		[7:0] dIn,		// external data in
	output	[7:0] dOut,		// external data out
	output	readMem,			// read memory request
	output 	writeMem,		// write memory request
	input		resetReq,		// reset request (active low)
	input		nmiReq,			// non-maskable interrupt (NMI) request (active low)
	input		irq,				// maskable interrupt request (IRQ) (active low)
	input		sysClock,		// system clock
	input		clkEn,			// clock enable (high: this sysClock edge ends a step)
	output	[15:0] extA 	// external address bus
);

// Internal data bus. One unit puts a value on it in each step: the memory
// controller (dIn, with readMem), the register block (regRead), the decoder (a
// constant) or the ALU (aluResult). It is a multiplexer rather than a tristate
// bus, and the ALU's right operand comes from the other units only, so the
// ALU's result never feeds back into its own input. (The microcode never has
// the ALU read intD in a step in which it drives it.)
wire [7:0] intD;
wire [7:0] busIn;				// intD without the ALU
wire [7:0] regOut;			// register block's value for intD
wire decIntDOut;				// decoder puts a constant on intD
wire [7:0] decIntD;			// the constant
wire [7:0] aluOut;			// ALU result
wire [7:0] highOut;			// ALU output high byte
wire mc_use_regAddr;			// route regAddr to address bus
wire mc_write_low;			// write low byte of address to memory controller
wire mc_write_high;			// write high byte of address to memory controller
wire mc_write_full;			// load full address from regAddr into memory controller
wire mc_inc;					// increment memory controller address
wire [15:0] mcAddr;			// memory controller address register value
wire [15:0] regAddr;			// address register value
wire [7:0] regRight;			// right register value
wire [15:0] regLeft;			// left register value
wire [2:0] aluOp;				// arithmetic logic unit (ALU) operation
wire [1:0] regRightSel;		// right register selection
wire [2:0] regLeftSel;		// left register selection
wire regLeft16;				// left register 16-bits
wire [1:0] regAddrSel;		// address register selection
wire carryIn;					// carry flag value
wire aluCarryIn;				// carry into ALU
wire carryOut;					// ALU carry output value
wire overflowOut;				// ALU overflow output value
wire aluSign;					// ALU result sign
wire aluZero;					// ALU result zero (8-bit)
wire aluZero16;				// ALU result zero (16-bit)
wire invOut;					// invert ALU output
wire decMode;					// decimal flag
wire aluDecMode;				// decimal mode for ALU
wire carryInEn;				// carry in enable
wire [3:0] regSel;			// register select
wire regWrite;					// write to register
wire regRead;					// read from register
wire signFlag;					// sign flag
wire zeroFlag;					// zero flag
wire rightSel;					// right value select (regRight/intD)
wire breakFlag;				// break flag
wire overflowFlag;			// overflow flag
wire irqEn;						// IRQ enable
wire aluResult;				// put ALU result on internal data bus
wire loadResult;				// disable ALU operation and load last ALU result
wire incPC;						// increment the Program Counter
wire pcLoadMC;					// load the Program Counter from the memory controller address
wire incSP;						// increment the Stack Pointer
wire decSP;						// decrement the Stack Pointer
wire [1:0] regExchange;		// exchange BC with DD or EE

assign busIn = readMem ? dIn :
               regRead ? regOut :
               decIntDOut ? decIntD : 8'h00;
assign intD = aluResult ? aluOut : busIn;

r88_mc memory_controller (
	.sysClock(sysClock),
	.clkEn(clkEn),
	.extA(extA),
	.dIn(dIn),
	.dOut(dOut),
	.readMem(readMem),
	.writeMem(writeMem),
	.intD(intD),
	.mc_use_regAddr(mc_use_regAddr),
	.mc_write_low(mc_write_low),
	.mc_write_high(mc_write_high),
	.mc_write_full(mc_write_full),
	.mc_inc(mc_inc),
	.regAddr(regAddr),
	.mcAddr(mcAddr)
);

r88_regblock registers (
	.sysClock(sysClock),
	.clkEn(clkEn),
	.intD(intD),
	.regOut(regOut),
	.highOut(highOut),
	.regSel(regSel),
	.regRightSel(regRightSel),
	.regLeftSel(regLeftSel),
	.regLeft16(regLeft16),
	.regAddrSel(regAddrSel),
	.regWrite(regWrite),
	.regRead(regRead),
	.regAddr(regAddr),
	.regRight(regRight),
	.regLeft(regLeft),
	.signFlag(signFlag),
	.zeroFlag(zeroFlag),
	.carryIn(carryIn),
	.decMode(decMode),
	.breakFlag(breakFlag),
	.overflowFlag(overflowFlag),
	.irqEn(irqEn),
	.incPC(incPC),
	.pcLoadMC(pcLoadMC),
	.mcAddr(mcAddr),
	.incSP(incSP),
	.decSP(decSP),
	.regExchange(regExchange)
);

r88_alu alu (
	.sysClock(sysClock),
	.clkEn(clkEn),
	.busIn(busIn),
	.aluOut(aluOut),
	.highOut(highOut),
	.regRight(regRight),
	.regLeft(regLeft),
	.regLeft16(regLeft16),
	.aluOp(aluOp),
	.carryIn(aluCarryIn),
	.carryOut(carryOut),
	.overflowOut(overflowOut),
	.signOut(aluSign),
	.zeroOut(aluZero),
	.zero16Out(aluZero16),
	.invOut(invOut),
	.decMode(aluDecMode),
	.carryInEn(carryInEn),
	.rightSel(rightSel),
	.aluResult(aluResult),
	.loadResult(loadResult)
);

r88_decoder decoder (
	.sysClock(sysClock),
	.clkEn(clkEn),
	.readMem(readMem),
	.writeMem(writeMem),
	.intD(intD),
	.intDOut(decIntDOut),
	.intDData(decIntD),
	.resetReq(resetReq),
	.nmiReq(nmiReq),
	.irq(irq),
	.mc_use_regAddr(mc_use_regAddr),
	.mc_write_low(mc_write_low),
	.mc_write_high(mc_write_high),
	.mc_write_full(mc_write_full),
	.mc_inc(mc_inc),
	.aluOp(aluOp),
	.regRightSel(regRightSel),
	.regLeftSel(regLeftSel),
	.regLeft16(regLeft16),
	.regAddrSel(regAddrSel),
	.carryIn(carryIn),
	.aluCarryIn(aluCarryIn),
	.carryOut(carryOut),
	.overflowOut(overflowOut),
	.aluSign(aluSign),
	.aluZero(aluZero),
	.aluZero16(aluZero16),
	.invOut(invOut),
	.decMode(decMode),
	.aluDecMode(aluDecMode),
	.carryInEn(carryInEn),
	.regSel(regSel),
	.regWrite(regWrite),
	.regRead(regRead),
	.signFlag(signFlag),
	.zeroFlag(zeroFlag),
	.rightSel(rightSel),
	.breakFlag(breakFlag),
	.overflowFlag(overflowFlag),
	.irqEn(irqEn),
	.aluResult(aluResult),
	.loadResult(loadResult),
	.incPC(incPC),
	.pcLoadMC(pcLoadMC),
	.incSP(incSP),
	.decSP(decSP),
	.regExchange(regExchange)
);

endmodule
