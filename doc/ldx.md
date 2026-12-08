# LDA, LDAZ
"LoaD A", "LoaD A with Zero"

## Behavior
Loads a value into the A register, based on the operand. Also sets the status flags based on that value.

Assemblers should support two different mnemonics for the Zero mode opcode:
```
ldaz
lda #0
```
Given an immediate operand with the value zero, the assembler should produce the Zero mode opcode, rather than the Immediate opcode followed by an explicit zero byte for an operand.

`lda p` copies the processor status register (P) into A, with the flags arranged as shown for [PHP](phx.md#php). Unlike the other forms, it doesn't change any flags, so A holds exactly the flags as they were. It is the same as PHP followed by PLA, but faster and without using the stack.

## Addressing Modes
| Mode        | Opcode (hex) | Cycles |
|-------------|--------------|--------|
| Zero        | 10           | 2      |
| A Register  | 11           | 2      |
| B Register  | 12           | 2      |
| C Register  | 13           | 2      |
| Immediate   | 14           | 2      |
| Absolute    | 15           | 4      |
| BC Indirect | 16           | 2      |
| DD Indirect | 50           | 2      |
| P Register  | A0           | 2      |

## Register Effects
A will contain value referenced by operand. No other registers affected.

## Flag Effects
S is set when value is negative (i.e. bit 7 is set)
Z is set when value is zero
Other flags unaffected

LDA P doesn't affect any flags.

## Stack Effects
None

## Example
The following code loads different values into A using different addressing modes. First, it loads in an immediate value of 3, then stores that value in memory at address $0102.
```
lda #3      ; A = 3
sta $0102   ; ($0102) = 3
ldb #1      ; B = 1
ldc #2      ; C = 2
lda b       ; A = 1
lda c       ; A = 2
lda (bc)    ; A = 3
ldaz        ; A = 0
lda $0102   ; A = 3
```

The following code reads the flags into A after an addition that overflows, and keeps only the overflow flag (bit 1).
```
lda #$7F
add #1      ; A = $80, S = 1, V = 1, carry = 0
lda p       ; S and V bits: A = $82, S = 1, V = 1
and #%00000010 ; A = 2
```

# LDB, LDBZ
"LoaD B", "LoaD B with Zero"

## Behavior
Loads a value into the B register, based on the operand. Works the same as [LDA/LDAZ](#lda-ldaz) for the same addressing modes.

## Addressing Modes
| Mode        | Opcode (hex) | Cycles |
|-------------|--------------|--------|
| Zero        | 20           | 2      |
| A Register  | 21           | 2      |
| B Register  | 22           | 2      |
| C Register  | 23           | 2      |
| Immediate   | 24           | 2      |
| Absolute    | 25           | 4      |
| BC Indirect | 26           | 2      |

# LDC, LDCZ
"LoaD C", "LoaD C with Zero"

## Behavior
Loads a value into the C register, based on the operand. Works the same as [LDA/LDAZ](#lda-ldaz) for the same addressing modes.

## Addressing Modes
| Mode        | Opcode (hex) | Cycles |
|-------------|--------------|--------|
| Zero        | 30           | 2      |
| A Register  | 31           | 2      |
| B Register  | 32           | 2      |
| C Register  | 33           | 2      |
| Immediate   | 34           | 2      |
| Absolute    | 35           | 4      |
| BC Indirect | 36           | 2      |

# LBCS
"Load BC with Stack pointer"

## Behavior
Loads the address in the current SP into BC, with the high byte of the stack pointer going into B and the low byte into C. This is the only way to capture the value of the stack pointer, rather than fetching data from the stack.

## Addressing Modes
| Mode     | Opcode (hex) | Cycles |
|----------|--------------|--------|
| Implicit | FA           | 2      |

## Register Effects
BC will contain the same address value as SP.

## Flag Effects
None

## Stack Effects
None - stack pointer will not change.

## Example
This code sets the stack to a known address, pushes a byte to it, then loads the new stack pointer into BC.
```
lds $1234   ; SP = $1234
pha         ; SP = $1233; ($1233) = A
lbcs        ; B = $12; C = $33
```

# LDS
"LoaD Stack pointer"

## Behavior
Loads the stack pointer with a new address. If this is a change from the current stack pointer, anything pushed to the old stack is lost unless the direct address was preserved elsewhere before. This should be one of the first instructions executed after powering on the processor to get the stack into a known and inobtrusive location.

## Addressing Modes
| Mode        | Opcode (hex) | Cycles |
|-------------|--------------|--------|
| Absolute    | F7           | 3      |
| BC Register | F8           | 2      |
| BC Indirect | F9           | 3      |

## Register Effects
None

## Flag Effects
None

## Stack Effects
Stack will be moved to a new address based on the operand.

## Example
In this code, the stack is initialized to $1000, so that the first byte pushed goes to $0FFF (a push decrements SP, then writes to the new address). Then a new address ($1234) is pushed onto the stack, high byte first, moving the stack pointer to $0FFE. This new stack pointer is loaded into BC for preservation. Then the address that was pushed ($1234) is made into the new stack pointer by fetching it from the address in BC, low byte first. Then the old stack location is restored by loading BC back into the stack pointer. Clearing that address from the stack makes it empty again and brings the stack pointer back to $1000 again.
```
lds $1000   ; SP = $1000
lda #$12    ; A = $12
pha         ; SP = $0FFF, ($0FFF) = $12
lda #$34    ; A = $34
pha         ; SP = $0FFE, ($0FFE) = $34
lbcs        ; BC = $0FFE
lds (bc)    ; SP = $1234
lds bc      ; SP = $0FFE
pla         ; SP = $0FFF
pla         ; SP = $1000
```
