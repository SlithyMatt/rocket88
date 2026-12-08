"""Tests for r88asm. Run from tools/r88asm with `make test` (or python3 tests/run_tests.py).

1. Every code example in doc/*.md is assembled by r88asm and by the Python
   assembler in tools/check_doc_examples.py (whose output is run on the
   Verilog core by that tool); the bytes must match exactly.
2. The example ROM and RAM programs from the main README are assembled
   together and run on the Verilog core (Icarus Verilog), checking the RAM
   vectors they set up.
3. Feature tests: expressions, directives, zero-mode selection, output formats,
   macros, .include and conditional assembly.
4. Error tests: each bad input must fail with the expected message and line.
5. examples/showcase.asm is assembled and run on the Verilog core, and every
   result it stores is checked against values computed here.
"""

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ASM_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(ASM_DIR))
VERILOG = os.path.join(ROOT, "verilog")
R88ASM = os.path.join(ASM_DIR, "r88asm.exe" if os.name == "nt" else "r88asm")

sys.path.insert(0, os.path.join(ROOT, "tools"))
import check_doc_examples as ref  # noqa: E402

failures = []
passed = 0
work = tempfile.mkdtemp(prefix="r88asm_test")


def check(cond, what):
    global passed
    if cond:
        passed += 1
    else:
        failures.append(what)


def write(name, text):
    path = os.path.join(work, name)
    with open(path, "w") as f:
        f.write(text)
    return path


def r88asm(*args):
    return subprocess.run([R88ASM] + list(args), capture_output=True, text=True)


def read_mem(path):
    """Parse a $readmemh image into {address: byte}."""
    mem, addr = {}, 0
    with open(path) as f:
        for tok in f.read().split():
            if tok.startswith("@"):
                addr = int(tok[1:], 16)
            else:
                mem[addr] = int(tok, 16)
                addr += 1
    return mem


def assemble(text, *extra):
    src = write("t.asm", text)
    out = os.path.join(work, "t.mem")
    res = r88asm("-f", "mem", "-o", out, *extra, src)
    return res, (read_mem(out) if res.returncode == 0 else None)


# ---------------------------------------------------------------------------
# 1. Doc examples match the Python reference assembler byte for byte
# ---------------------------------------------------------------------------

def test_doc_examples():
    import glob
    count = 0
    for path in sorted(glob.glob(os.path.join(ROOT, "doc", "*.md"))):
        for start, lines in ref.code_blocks(path):
            name = "%s:%d" % (os.path.relpath(path, ROOT), start)
            expected, _, _ = ref.assemble(lines)
            res, got = assemble(".org $0200\n" + "\n".join(lines) + "\n")
            if res.returncode != 0:
                check(False, "%s: r88asm failed: %s" % (name, res.stderr.strip()))
                continue
            # the reference adds a RESET vector unless the example sets one
            for a in (0xFFFE, 0xFFFF):
                if a not in got:
                    expected.pop(a, None)
            check(got == expected, "%s: r88asm output differs from the reference assembler" % name)
            count += 1
    print("  %d doc examples compared" % count)


# ---------------------------------------------------------------------------
# 2. README example system, run on the Verilog core
# ---------------------------------------------------------------------------

def run_sim(mem_path, max_clocks):
    vvp = os.path.join(work, "tb.vvp")
    if not os.path.exists(vvp):
        sources = ["sim/tb_program.v", "Rocket88.v", "r88_mc.v", "r88_regblock.v",
                   "r88_alu.v", "r88_decoder.v"]
        subprocess.run(["iverilog", "-g2005", "-o", vvp] + sources, cwd=VERILOG, check=True)
    out = subprocess.run(["vvp", "-n", vvp, "+hex=" + mem_path, "+stop=ffff", "+max=%d" % max_clocks],
                         capture_output=True, text=True, check=True).stdout
    return out.splitlines()


def test_readme_system():
    with open(os.path.join(ROOT, "README.md")) as f:
        blocks = re.findall(r"```\n(.*?)```", f.read(), re.S)
    rom = [b for b in blocks if ".org $F000" in b][0]
    ram = [b for b in blocks if ".org $1000" in b][0]
    rom_path, ram_path = write("rom.asm", rom), write("ram.asm", ram)
    mem_path = os.path.join(work, "system.mem")
    lst_path = os.path.join(work, "system.lst")
    res = r88asm("-f", "mem", "-o", mem_path, "-l", lst_path, rom_path, ram_path)
    check(res.returncode == 0, "README system: r88asm failed: " + res.stderr.strip())
    if res.returncode != 0:
        return
    symbols = {}
    with open(lst_path) as f:
        for line in f:
            m = re.match(r"\s+(\w+)\s+\$([0-9A-F]{4})", line)
            if m:
                symbols[m.group(1)] = int(m.group(2), 16)
    log = run_sim(mem_path, 3000)
    memory, fetches = {}, []
    for entry in log:
        parts = entry.split()
        if parts[0] == "W":
            memory[int(parts[1], 16)] = int(parts[2], 16)
        elif parts[0] == "F":
            fetches.append(parts)
    word = lambda a: memory.get(a, 0) | (memory.get(a + 1, 0) << 8)
    check(word(0x0100) == symbols["custom_irq_handler"],
          "README system: IRQ_RAM_VECTOR should point at custom_irq_handler")
    check(word(0x0102) == symbols["default_nmi_handler"],
          "README system: NMI_RAM_VECTOR should point at default_nmi_handler")
    last = fetches[-1]
    check(int(last[1], 16) == symbols["loop"],
          "README system: should be halted in the RAM program's loop")
    check(int(last[7], 16) == 0x1000, "README system: SP should be PROGRAM_START")


# ---------------------------------------------------------------------------
# 3. Features
# ---------------------------------------------------------------------------

def expect_bytes(text, addr, expected, what):
    res, mem = assemble(text)
    if res.returncode != 0:
        check(False, "%s: failed: %s" % (what, res.stderr.strip()))
        return
    got = [mem.get(addr + i) for i in range(len(expected))]
    check(got == expected, "%s: expected %s, got %s" % (
        what, " ".join("%02X" % b for b in expected),
        " ".join("--" if b is None else "%02X" % b for b in got)))


def test_features():
    expect_bytes("lda #2+3*4\nlda #(2+3)*4\nlda #%1010 | $05\nlda #'A'\nlda #-1\n"
                 "lda #$1234.high\nlda #~0 & $FF\nlda #1 << 4\nlda #$80 >> 3\n", 0,
                 [0x14, 14, 0x14, 20, 0x14, 0x0F, 0x14, 0x41, 0x14, 0xFF,
                  0x14, 0x12, 0x14, 0xFF, 0x14, 0x10, 0x14, 0x10], "expressions")
    expect_bytes(".org $10\nhere: .word *, here+2\n", 0x10, [0x10, 0, 0x12, 0], "* and labels")
    expect_bytes(".byte 1, \"Hi\", 'x', $FF\n.fill 3, $AA\n.addr $BEEF\n.db 2\n.dw 3\n", 0,
                 [1, ord("H"), ord("i"), ord("x"), 0xFF, 0xAA, 0xAA, 0xAA, 0xEF, 0xBE, 2, 3, 0],
                 "data directives")
    expect_bytes("LDA #ZERO\nadd #0\ncpa #0\nnor #0\nZERO = 0\n", 0, [0x10, 0x80, 0x18, 0xC8],
                 "#0 uses the Zero mode opcode, even for a forward constant")
    expect_bytes("x: jmpr x\njpnz y\nnop\ny: jsr y\njmp (bc)\nlds (bc)\nlds bc\ninc bc\ninc (bc)\n"
                 "lda (dd)\nsta (dd)\nexd\nrst\n", 0,
                 [0x44, 0xFE, 0x54, 0x01, 0x00, 0x4D, 0x05, 0x00, 0x46, 0xF9, 0xF8, 0xFD, 0xBF,
                  0x50, 0x58, 0x40, 0xF6], "operand forms")
    expect_bytes("  LdA  B ; mixed case\nLABEL:LDB #1\n", 0, [0x12, 0x24, 1], "case and spacing")
    expect_bytes("jmpr fwd\n.fill 125\nfwd: nop\n", 0, [0x44, 125], "longest forward branch")
    expect_bytes("back: .fill 126\njmpr back\n", 126, [0x44, 0x80], "longest backward branch")
    expect_bytes("A1 = 5\nA1 = 5\nlda #A1\n", 0, [0x14, 5], "constant redefined to the same value")

    # Output formats
    src = write("fmt.asm", ".org $10\n.byte 1, 2\n.org $14\n.byte 3\n")
    out = os.path.join(work, "fmt.bin")
    check(r88asm("-o", out, "-p", "0xEE", src).returncode == 0, "bin output")
    with open(out, "rb") as f:
        check(f.read() == bytes([1, 2, 0xEE, 0xEE, 3]), "bin output pads gaps with -p")
    out = os.path.join(work, "fmt.hex")
    check(r88asm("-f", "hex", "-o", out, src).returncode == 0, "hex output")
    with open(out) as f:
        records = f.read().split()
    check(records[-1] == ":00000001FF", "hex output ends with an EOF record")
    for rec in records:
        data = bytes.fromhex(rec[1:])
        check(sum(data) & 0xFF == 0, "hex record %s has a bad checksum" % rec)
    check(records[0].startswith(":020010000102"), "hex output data record")
    res = r88asm(write("default.asm", "nop\n"))
    check(res.returncode == 0 and os.path.exists(os.path.join(work, "default.bin")),
          "default output name")


# ---------------------------------------------------------------------------
# Macros
# ---------------------------------------------------------------------------

def test_macros():
    expect_bytes(".macro TWELVE p1, p2, p3, p4, p5, p6, p7, p8, p9, p10, p11, p12\n"
                 ".byte p1, p2, p3, p4, p5, p6, p7, p8, p9, p10, p11, p12\n.endmacro\n"
                 "TWELVE 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12\n", 0, list(range(1, 13)),
                 "macro with 12 parameters")
    expect_bytes(".macro NONE\nnop\nnop\n.endm\nNONE\n", 0, [0, 0], "macro with no parameters")
    expect_bytes(".macro M x\nlda #x*2\nlda #x.low\nlda #-x & $FF\n.endmacro\nM 1+2\n", 0,
                 [0x14, 6, 0x14, 3, 0x14, 0xFD], "expression arguments keep their precedence")
    expect_bytes(".macro M x, y\n.byte x * y, (x) / 2, x << 1\n.endmacro\nM (3+1), $10 | 1\n", 0,
                 [0x44, 2, 8], "parenthesized and operator arguments")
    expect_bytes(".macro M x\n.word x\n.byte x.high\n.endmacro\nM table+$100\ntable:\n", 0,
                 [0x03, 0x01, 0x01], "label arguments, forward reference, .high")
    expect_bytes(".macro M r, p\nld r p\n.endmacro\n.macro LD r, p\ninc r\nsta p\n.endmacro\n"
                 "LD b, (bc)\nLD c, (dd)\n", 0, [0x8F, 0x1E, 0x97, 0x58], "register and indirect arguments")
    expect_bytes(".macro M v\nlda v\n.endmacro\nM #5\nM #0\nM c\n", 0, [0x14, 5, 0x10, 0x13],
                 "#value and register arguments, #0 to Zero mode")
    expect_bytes(".macro TEXT s\n.byte s, 0\n.endmacro\nTEXT \"a, b\"\n", 0,
                 [ord("a"), ord(","), ord(" "), ord("b"), 0], "string argument containing a comma")
    expect_bytes(".macro WAIT n\nlda #n\n@loop: dec a\njpnz @loop\n.endmacro\nWAIT 3\nWAIT 4\n", 0,
                 [0x14, 3, 0x9F, 0x54, 0xFD, 0x14, 4, 0x9F, 0x54, 0xFD], "local labels in each use")
    expect_bytes(".macro INNER x\n.byte x\n.endm\n.macro OUTER x, y\nINNER x+1\nINNER y\n.endm\n"
                 "OUTER 1, 5\n", 0, [2, 5], "nested macros")
    expect_bytes("USE 7\n.macro USE x\n.byte x\n.endm\n", 0, [7], "macro used before its definition")
    expect_bytes(".macro M x\n.byte x\n.endm\nhere: M here+1\n.word here\n", 0, [1, 0, 0],
                 "label in front of a macro use")
    expect_bytes(".macro M p\n.byte p ; p in a comment is not replaced\n.byte 'p', \"p\"\n.endm\n"
                 "M 9\n", 0, [9, ord("p"), ord("p")], "no substitution in comments, strings or characters")
    expect_bytes(".macro M f\n.byte $f0, f, 0xf\n.endm\nM 7\n", 0, [0xF0, 7, 0x0F],
                 "no substitution inside numbers")

    # A macro defined in one file and used in another
    defs = write("defs.asm", ".macro PAIR a1, a2\n.byte a1, a2\n.endmacro\n")
    use = write("use.asm", "PAIR 1, 2\n")
    out = os.path.join(work, "pair.mem")
    res = r88asm("-f", "mem", "-o", out, defs, use)
    check(res.returncode == 0 and read_mem(out) == {0: 1, 1: 2}, "macro shared between input files")

    # The listing shows the use of a macro and its expansion
    lst = os.path.join(work, "macro.lst")
    res, _ = assemble(".macro M x\nlda #x\n.endm\nM 4\n", "-l", lst)
    with open(lst) as f:
        listing = f.read()
    check("    4  0000                M 4" in listing and "    4+ 0000  14 04" in listing,
          "listing shows macro expansions")


def expect_mem(text, expected, what, *extra):
    """The whole image must be exactly expected ({address: byte})."""
    res, mem = assemble(text, *extra)
    if res.returncode != 0:
        check(False, "%s: failed: %s" % (what, res.stderr.strip()))
        return
    check(mem == expected, "%s: expected %s, got %s" % (what, expected, mem))


def test_include_and_conditionals():
    # .include: beside the including file, then in -I directories; each file once
    inc = os.path.join(work, "inc")
    lib = os.path.join(work, "lib")
    os.makedirs(os.path.join(inc, "sub"), exist_ok=True)
    os.makedirs(lib, exist_ok=True)
    with open(os.path.join(inc, "a.asm"), "w") as f:
        f.write(".include \"sub/b.asm\"\n.byte 1\n")
    with open(os.path.join(inc, "sub", "b.asm"), "w") as f:
        f.write(".include \"../a.asm\"\n.include \"c.asm\"\n.byte 2\n")   # a.asm again: skipped
    with open(os.path.join(inc, "sub", "c.asm"), "w") as f:
        f.write(".byte 3\n")
    with open(os.path.join(lib, "l.asm"), "w") as f:
        f.write("LIBVAL = 9\n")
    main_path = os.path.join(inc, "main.asm")
    with open(main_path, "w") as f:
        f.write(".include \"a.asm\"\n.include \"./sub/../a.asm\"\n.include \"l.asm\"\n.byte LIBVAL\n")
    out = os.path.join(work, "inc.mem")
    res = r88asm("-f", "mem", "-o", out, "-I", lib, main_path)
    check(res.returncode == 0 and read_mem(out) == {0: 3, 1: 2, 2: 1, 3: 9},
          ".include: nested, relative, -I and once per file: %s" % (res.stderr.strip() or read_mem(out)))
    res = r88asm("-f", "mem", "-o", out, "-I" + lib, main_path)
    check(res.returncode == 0, "-Idir without a space")
    lst = os.path.join(work, "inc.lst")
    res = r88asm("-f", "mem", "-o", out, "-I", lib, "-l", lst, main_path)
    with open(lst) as f:
        listing = f.read()
    check('.include "a.asm"' in listing and ".byte 3" in listing, "listing shows includes and their lines")

    # .if / .else / .endif, nested
    expect_mem("X = 2\n.if X > 1\n.byte 1\n.if X > 5\n.byte 9\n.else\n.byte 2\n.endif\n.else\n.byte 9\n.endif\n",
               {0: 1, 1: 2}, ".if, .else, nested")
    expect_mem(".if 0\nnotdefined:\n.byte 9\n.endif\n.word notdefined\nnotdefined:\n", {0: 2, 1: 0},
               "a label in a false block isn't defined")
    expect_mem(".if later\n.byte 1\n.endif\nlater = 1\n", {0: 1}, ".if with a value defined later")
    expect_bytes(".byte 3 == 3, 3 != 3, 2 < 3, 3 < 2, 2 <= 2, 3 >= 4, 4 > 3, 1 << 2 > 3, 8 >> 1 < 5\n"
                 ".byte 1 && 2, 1 && 0, 0 || 3, 0 || 0, !0, !5, 1 | 2 == 3, 6 & 3 && 1\n", 0,
                 [1, 0, 1, 0, 1, 0, 1, 1, 1, 1, 0, 1, 0, 1, 0, 1, 1], "comparison and logical operators")
    expect_mem(".if 0\n.if undefined_in_false_block\n.endif\n.bogus\n.endif\n.byte 5\n", {0: 5},
               "nothing in a false block is assembled, even nested .if")
    # .ifdef / .ifndef: defined above this line, so a default can be overridden
    expect_mem("SIZE = 4\n.ifndef SIZE\nSIZE = 8\n.endif\n.ifdef SIZE\n.byte SIZE\n.endif\n"
               ".ifndef OTHER\nOTHER = 7\n.endif\n.byte OTHER\n.ifdef NEVER\n.byte 9\n.endif\n",
               {0: 4, 1: 7}, ".ifdef and .ifndef")
    # .ifused: a routine (and what only it uses) is assembled only if referenced from outside
    lib_text = (".ifused used\nused: .byte 1\njmp used\n.endif\n"            # its own jump doesn't count
                ".ifused unused\nunused: .byte 2\njsr helper\n.endif\n"
                ".ifused helper\nhelper: .byte 3\n.endif\n"              # only unused uses it
                ".ifused entry_a, entry_b\nentry_a: .byte 4\nentry_b: .byte 5\n.endif\n"
                ".ifused never\nnever: .byte 6\n.endif\n")
    expect_mem("jmp used\njmp entry_b\n" + lib_text,
               {0: 0x45, 1: 6, 2: 0, 3: 0x45, 4: 11, 5: 0, 6: 1, 7: 0x45, 8: 6, 9: 0, 10: 4, 11: 5},
               ".ifused drops unreferenced routines, and what only they use")
    expect_mem("jsr unused\n" + lib_text,
               {0: 0x4D, 1: 3, 2: 0, 3: 2, 4: 0x4D, 5: 7, 6: 0, 7: 3},
               ".ifused keeps what a used routine uses")
    expect_mem(".ifused data\ndata: .byte 1\n.endif\n.ifused code\ncode: lda data\n.endif\n", {},
               ".ifused with nothing used assembles nothing")
    expect_mem("jsr helper\nhelper: .byte 9\n.ifused helper\nhelper: .byte 1\n.endif\n",
               {0: 0x4D, 1: 3, 2: 0, 3: 9}, "a program's own label replaces a library's .ifused block")

    # An immediate whose value goes to 0 when the instruction shrinks keeps the long form
    res, mem = assemble("lda #1 - (target >> 8)\n.fill 254\ntarget: nop\n")
    check(res.returncode == 0 and mem.get(0) == 0x14 and mem.get(1) == 0 and mem.get(256) == 0,
          "an immediate that would swing between sizes settles: %s" % res.stderr.strip())

    # .incbin, whole and in part
    with open(os.path.join(work, "data.bin"), "wb") as f:
        f.write(bytes(range(10)))
    expect_mem('.byte $AA\n.incbin "data.bin"\n.incbin "data.bin", 7\n.incbin "data.bin", 2, 3\n',
               dict(enumerate([0xAA] + list(range(10)) + [7, 8, 9] + [2, 3, 4])), ".incbin")
    # Data past $FFFF: in the binary at its address, and in Intel HEX with an
    # extended linear address record
    src = write("big.asm", "nop\n.org $10000\nbig: .byte 1, 2\n.org $1FFFF\n.byte 3, 4\nlda #big >> 16\n")
    out = os.path.join(work, "big.bin")
    res = r88asm("-o", out, src)
    data = open(out, "rb").read() if res.returncode == 0 else b""
    check(len(data) == 0x20003 and data[0x10000:0x10002] == b"\x01\x02" and data[0x1FFFF:0x20001] == b"\x03\x04"
          and data[0x20001:] == b"\x14\x01", "data past $FFFF goes at its address: %s" % res.stderr.strip())
    out = os.path.join(work, "big.hex")
    r88asm("-f", "hex", "-o", out, src)
    recs = open(out).read().split()
    check(":020000040001F9" in recs and ":020000040002F8" in recs and ":01FFFF0003FE" in recs,
          "Intel HEX: extended linear address records, no record across 64 KB: %s" % recs)
    out = os.path.join(work, "big.mem")
    r88asm("-f", "mem", "-o", out, src)
    check(read_mem(out).get(0x10001) == 2, "$readmemh: addresses past $FFFF")

    # .res reserves without output
    expect_mem(".org $10\nvar1: .res 2\nvar2: .ds 1\n.byte 7\n.word var1, var2\n",
               {0x13: 7, 0x14: 0x10, 0x15: 0, 0x16: 0x12, 0x17: 0}, ".res reserves addresses without output")

    # .error
    res, _ = assemble(".if 1\n.error \"bad setting\"\n.endif\n.if 0\n.error \"not this\"\n.endif\n")
    check(res.returncode != 0 and "t.asm:2: error: bad setting" in res.stderr and "not this" not in res.stderr,
          ".error only in assembled code: %s" % res.stderr.strip())


# ---------------------------------------------------------------------------
# 4. Errors
# ---------------------------------------------------------------------------

ERRORS = [
    ("nop\nlda missing\n", 2, "undefined symbol 'missing'"),
    ("nop\nfoo a\n", 2, "unknown instruction 'foo'"),
    ("ldb (dd)\n", 1, "'ldb' does not support the operand '(dd)'"),
    ("sta #1\n", 1, "does not support the operand"),
    ("x:\nx:\n", 2, "'x' is already defined"),
    ("lda #256\n", 1, "does not fit in a byte"),
    ("jmpr far\n.fill 200\nfar: nop\n", 1, "relative target is out of range"),
    (".org $10\nnop\n.org $10\nnop\n", 4, "written more than once"),
    (".bogus 1\n", 1, "unknown directive .bogus"),
    ("lda #1 +\n", 1, "expected a value"),
    ("lda #(1\n", 1, "missing ')'"),
    ("lda #1 2\n", 1, "unexpected text in expression"),
    ("A1 = 1\nA1 = 2\n", 2, "'A1' is already defined"),
    (".org $FFFFFF\nnop\nnop\n", 3, "address past $FFFFFF"),
    ("lda $10000\n", 1, "does not fit in 16 bits"),
    (".incbin \"none.bin\"\n", 1, "can't find the file \"none.bin\""),
    (".incbin nofile\n", 1, ".incbin needs a file name in quotes"),
    ("lda #1/0\n", 1, "division by zero"),
    ("lda #$12G\n", 1, "invalid number"),
    (".macro M a1, a2\nlda #a1\n.endm\nM 1\n", 4, "macro 'M' takes 2 arguments, but 1 was given"),
    (".macro M x\nlda #x+256\n.endm\nnop\nM 5\n", 5, "does not fit in a byte (in macro 'M', "),
    (".macro M x\nM x\n.endm\nM 1\n", 4, "macro 'M' uses itself"),
    (".macro M x\nnop\n", 1, ".macro without .endmacro"),
    ("nop\n.endmacro\n", 2, ".endmacro without .macro"),
    (".macro M\n.macro N\n.endm\n.endm\n", 2, "can't be defined inside another macro"),
    (".macro lda x\n.endm\n", 1, "'lda' is an instruction, so it can't be a macro name"),
    (".macro M b\n.endm\n", 1, "'b' is a register, so it can't be a parameter name"),
    (".macro M x, x\n.endm\n", 1, "parameter 'x' is listed twice"),
    (".macro M\n.endm\n.macro M\n.endm\n", 3, "macro 'M' is already defined"),
    (".macro M x, y\n.endm\nM 1,\n", 3, "argument 2 of macro 'M' is empty"),
    (".macro A1\njpnz far\n.endm\n.macro B1\nA1\n.endm\nB1\n.fill 200\nfar: nop\n", 7,
     "relative target is out of range"),
    ("@x: nop\n", 1, "@ labels can only be used inside a macro"),
    (".include \"nowhere.asm\"\n", 1, "can't find the included file \"nowhere.asm\""),
    (".include nowhere.asm\n", 1, ".include needs a file name in quotes"),
    ("nop\n.else\n", 2, ".else without .if"),
    ("nop\n.endif\n", 2, ".endif without .if"),
    (".if 1\nnop\n", 1, ".if without .endif"),
    (".if 1\n.else\n.else\n.endif\n", 3, ".else appears twice"),
    (".if\n.endif\n", 1, ".if needs an expression"),
    (".if undefined_thing\n.endif\n", 1, "undefined symbol 'undefined_thing'"),
    (".ifdef\n.endif\n", 1, ".ifdef needs one name"),
    (".ifused 1x\n.endif\n", 1, "bad name '1x' in .ifused"),
    (".endif extra\n", 1, "unexpected text after .endif"),
]


def test_errors():
    for text, line, message in ERRORS:
        res, _ = assemble(text)
        ok = res.returncode != 0 and ("t.asm:%d: error: " % line) in res.stderr and message in res.stderr
        check(ok, "error test %r: expected line %d '%s', got: %s" % (text, line, message, res.stderr.strip()))


# ---------------------------------------------------------------------------
# 5. examples/showcase.asm, run on the Verilog core
# ---------------------------------------------------------------------------

def bcd(n):
    return int(str(n), 16)


def test_showcase():
    src = os.path.join(ASM_DIR, "examples", "showcase.asm")
    mem_path = os.path.join(work, "showcase.mem")
    lst_path = os.path.join(work, "showcase.lst")
    res = r88asm("-f", "mem", "-o", mem_path, "-l", lst_path, src)
    check(res.returncode == 0, "showcase: r88asm failed: " + res.stderr.strip())
    if res.returncode != 0:
        return
    symbols = {}
    with open(lst_path) as f:
        for line in f:
            m = re.match(r"\s+(\w+)\s+\$([0-9A-F]{4})", line)
            if m:
                symbols[m.group(1)] = int(m.group(2), 16)
    image = read_mem(mem_path)

    vvp = os.path.join(work, "tb.vvp")
    run_sim(mem_path, 1)    # make sure the testbench is built
    log = subprocess.run(["vvp", "-n", vvp, "+hex=" + mem_path, "+stop=%04x" % symbols["done"],
                          "+max=20000"], capture_output=True, text=True, check=True).stdout.splitlines()
    check("END" in log, "showcase: did not reach 'done'")
    memory, executed = {}, set()
    for entry in log:
        parts = entry.split()
        if parts[0] == "W":
            memory[int(parts[1], 16)] = int(parts[2], 16)
        elif parts[0] == "F":
            executed.add(image.get(int(parts[1], 16), 0))

    # Expected results, computed independently of the program
    message = "HELLO, ROCKET88!"
    s, d, p = 0x12F0 + 0x0F25, 0x1234 - 0x0567, 0xB7 * 0x5D
    score = bcd(995 + 27)
    a = 0b11001010 & 0b11110000
    bits = [a, a | 0b101, (a | 0b101) ^ 0xFF]
    bits.append(~(bits[2] & 0x0F) & 0xFF)
    bits.append(~(bits[3] | 0xF0) & 0xFF)
    bits.append(-bits[4] & 0xFF)
    bits.append(~(bits[5] ^ (~0x5A & 0xFF)) & 0xFF)
    table = [23, 200, 7, 99, 150, 64]
    expected = {
        0: len(message),
        1: s & 0xFF, 2: s >> 8,
        3: d & 0xFF, 4: d >> 8,
        5: score & 0xFF, 6: score >> 8,
        7: p & 0xFF, 8: p >> 8,
        9: max(table), 10: min(table),
        18: 2,
        19: 0x11, 20: 0x22, 21: 0x33,
        22: 0xC3, 23: 0xC4, 24: 0x04, 25: 0x00, 26: 0x77,
        27: 0x03, 28: 0x02, 29: 0x01, 30: 0x81,
        31: 4,
        32: 0xAA,
        33: 0xB0,
        34: 0x5A, 35: 0xA5, 36: 0xFF, 37: 0xFE,
        38: 4,
        39: (0x12F0 * 2 + 0x0F25 - 0x25) & 0xFF, 40: (0x12F0 * 2 + 0x0F25 - 0x25) >> 8,
        41: 127, 42: 0x02, 43: 1, 44: 0, 45: 1,
    }
    for i, b in enumerate(bits):
        expected[11 + i] = b
    for offset, value in sorted(expected.items()):
        got = memory.get(0x0300 + offset, 0)
        check(got == value, "showcase: RESULTS+%d should be $%02X, got $%02X" % (offset, value, got))
    copied = bytes(memory.get(0x0340 + i, 0) for i in range(len(message) + 1))
    check(copied == message.encode() + b"\0", "showcase: string copy")
    filled = bytes(memory.get(0x0340 + i, 0) for i in range(len(message) + 1, 24))
    check(filled == b"*" * (24 - len(message) - 1), "showcase: FILL macro (rest of the buffer)")
    check([memory.get(0x0360 + i, 0) for i in range(5)] == [0xE5] * 4 + [0],
          "showcase: FILL macro (second use)")
    check(memory.get(0x01FF) == 0xEE, "showcase: push on the second stack")

    documented = {op for op in ref.mnemonics() if not ref.mnemonics()[op].startswith("NOP+")}
    names = ref.mnemonics()
    ran = executed & documented
    mnem = lambda op: names[op].split(" ")[0]
    modes = lambda ops: {names[op].split(" / ")[0].split(" ", 1)[1] if " " in names[op].split(" / ")[0]
                         else "implied" for op in ops}
    print("  showcase executed %d of %d documented opcodes, %d of %d mnemonics, %d of %d operand forms" % (
        len(ran), len(documented), len({mnem(o) for o in ran}), len({mnem(o) for o in documented}),
        len(modes(ran)), len(modes(documented))))


def main():
    if not os.path.exists(R88ASM):
        sys.exit("build r88asm first (make)")
    for name, fn in (("doc examples", test_doc_examples), ("README system", test_readme_system),
                     ("features", test_features), ("macros", test_macros),
                     ("include and conditionals", test_include_and_conditionals), ("errors", test_errors),
                     ("showcase example", test_showcase)):
        print("- " + name)
        fn()
    for f in failures:
        print("FAIL " + f)
    if failures:
        print("%d of %d checks FAILED" % (len(failures), len(failures) + passed))
        sys.exit(1)
    print("PASS: all %d checks passed" % passed)


if __name__ == "__main__":
    main()
