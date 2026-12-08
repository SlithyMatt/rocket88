## Downloads
| File | What it is |
|---|---|
| **ROCKET88_Datasheet_@TAG@.pdf** | The datasheet: the architecture, instruction set, every instruction, the assembler and the reference computer, in one PDF |
| **r88asm-windows.zip** | The r88asm assembler for Windows (64-bit) |
| **r88asm-linux.zip** | The r88asm assembler for Linux (x86-64, statically linked) |
| **r88asm-macos.zip** | The r88asm assembler for macOS 15 or later on Apple Silicon |
| **Source code** | The CPU core (Verilog, in `verilog/`), the assembler's C source (`tools/r88asm/`) and the docs |

The CPU core is released as source only. Build it with your own FPGA tools; see `verilog/system/README.md`.

## Notes
- **macOS:** the assembler isn't notarized. If macOS blocks it, run `xattr -dr com.apple.quarantine r88asm-macos` in the folder you unzipped it to.
- **Other platforms:** compile `tools/r88asm/r88asm.c` with any C99 compiler (`make` in `tools/r88asm`).
- The assembler's options and syntax are in [tools/r88asm/README.md](https://github.com/@REPO@/blob/@TAG@/tools/r88asm/README.md). The instruction set is in [README.md](https://github.com/@REPO@/blob/@TAG@/README.md) and `doc/`.
