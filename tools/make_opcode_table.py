"""Draw the opcode table, with cycle counts, as a PNG.

    python3 tools/make_opcode_table.py [OUTPUT.png]

(from the repository root, or from anywhere; the default is opcodes.png in the
repository root)

Everything comes from the docs: the instructions from the README's opcode
table, and their cycles from the "| Mode | Opcode | Cycles |" tables in doc/,
which tools/check_doc_examples.py checks against the Verilog core.
tools/make_datasheet.py puts the same table in the datasheet.

Needs Google Chrome or Chromium: set CHROME to its path if it isn't the macOS
one.
"""
import html
import os
import re
import subprocess
import sys
import tempfile

from check_doc_examples import cycle_rows

R88 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

HEX = "0123456789ABCDEF"
COLORS = {1: "#ffffff", 2: "#e3eefb", 3: "#b9d5f5", 4: "#86b6ec", 5: "#4a8ad6", 6: "#1d5299"}
HLT = 0xF4

# Undocumented NOPs, by their note under the README's table: operand, cycles (doc/nop.md)
NOPS = {"#note-a": ("", 1), "#note-b": ("(#N)", 2), "#note-c": ("(NN)", 3)}

# Sized for the PNG; the datasheet scales it down
CSS = """
.optable { width: 1664px; color: #14202e; font-family: Helvetica, Arial, sans-serif;
           -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.optable table { border-collapse: collapse; table-layout: fixed; width: 1664px; margin: 0; }
.optable th { font-size: 17px; height: 30px; padding: 0; border: none; background: none;
              text-align: center; vertical-align: middle; }
.optable tr th:first-child { width: 48px; }
.optable td { box-sizing: border-box; height: 70px; padding: 12px 0 0; position: relative;
              border: 1px solid #8b9aab; text-align: center; vertical-align: top; line-height: normal; }
.optable td a { display: block; color: inherit; text-decoration: none; }
.optable .name { display: block; font-size: 18px; font-weight: bold; }
.optable .arg { display: block; font-size: 14px; line-height: 18px; }
.optable .op { position: absolute; left: 5px; top: 3px; font: 12px Menlo, monospace; opacity: .75; }
.optable .cycles { position: absolute; right: 5px; bottom: 3px; font: bold 15px Helvetica, Arial, sans-serif; }
.optable .undoc .name, .optable .undoc .arg, .optable .nop { color: #66717d; font-weight: normal;
                                                             font-style: italic; }
.optable .dark { color: #fff; }
.optable p { font-size: 16px; line-height: 24px; margin: 14px 0 0; }
.optable .key { display: inline-block; box-sizing: border-box; width: 26px; height: 16px;
                border: 1px solid #8b9aab; margin: 0 6px 0 16px; vertical-align: -2px; }
"""

LEGEND = """<p>Top left: opcode (hex). Bottom right: cycles, where one cycle is two clocks. Cycles:%s</p>
<p><b>4/2</b> = 4 cycles if the jump or call is taken, 2 if not. &nbsp;
<b>2+</b> = 2 cycles plus the time spent waiting for an interrupt. &nbsp;
<span class="nop">NOP</span> in gray italics = undocumented NOP; an operand in parentheses is fetched but
ignored.</p>"""


def instructions():
    """{opcode: (instruction, link)} from the README's opcode table."""
    out = {}
    with open(os.path.join(R88, "README.md"), encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\| \*\*([0-9A-F])x\*\* \|(.*)", line)
            if not m:
                continue
            for lo, cell in enumerate(m.group(2).split("|")[:16]):
                note = re.search(r'href="(#note-[a-c])"', cell)
                link = re.search(r"\[(.+?)\]\((.+?)\)", cell)
                out[int(m.group(1), 16) << 4 | lo] = (
                    ("NOP", note.group(1)) if note else (link.group(1).strip(), link.group(2)))
    if len(out) != 256:
        sys.exit("README.md: found %d opcodes in the opcode table, not 256" % len(out))
    return out


def cycles():
    """{opcode: (cycles taken, cycles not taken)} from the docs' cycle tables."""
    out = {}
    for path, n, op, taken, not_taken in cycle_rows():
        if taken is None:           # HLT: "2, plus the time spent waiting"
            m = re.match(r"\d+", not_taken)
            if op != HLT or not m:
                sys.exit("%s:%d: can't read cycle count %r" % (path, n, not_taken))
            taken = not_taken = int(m.group())
        out[op] = (taken, not_taken)
    return out


def table_html():
    """The table and its legend. Links are relative to the repository root."""
    count = cycles()
    cells = []
    for op, (text, link) in sorted(instructions().items()):
        name, _, arg = text.partition(" ")
        classes = []
        if link in NOPS:
            arg, taken = NOPS[link]
            not_taken = taken
            classes.append("undoc")
        elif op in count:
            taken, not_taken = count[op]
        else:
            sys.exit("no cycle count in doc/ for %02X (%s)" % (op, text))
        if taken >= 5:
            classes.append("dark")
        shown = str(taken) if taken == not_taken else "%d/%d" % (taken, not_taken)
        cells.append('<td class="%s" style="background: %s"><a href="%s"><span class="op">%02X</span>'
                     '<span class="name">%s</span><span class="arg">%s</span>'
                     '<span class="cycles">%s</span></a></td>'
                     % (" ".join(classes), COLORS[taken], link, op, name, html.escape(arg) or "&nbsp;",
                        shown + ("+" if op == HLT else "")))
    rows = ["<tr><th></th>%s</tr>" % "".join("<th>x%s</th>" % h for h in HEX)]
    for hi in range(16):
        rows.append("<tr><th>%sx</th>%s</tr>" % (HEX[hi], "".join(cells[hi * 16:hi * 16 + 16])))
    key = "".join('<span class="key" style="background: %s"></span>%d' % (c, n) for n, c in COLORS.items())
    return '<div class="optable"><table>%s</table>%s</div>' % ("".join(rows), LEGEND % key)


def main():
    if len(sys.argv) > 2:
        sys.exit("usage: python3 tools/make_opcode_table.py [OUTPUT.png]")
    out = os.path.abspath(sys.argv[1] if len(sys.argv) == 2 else os.path.join(R88, "opcodes.png"))
    page = ('<!doctype html><html><head><meta charset="utf-8"><style>body { margin: 0; padding: 20px; }'
            "h1 { font: bold 30px Helvetica, Arial, sans-serif; color: #14202e; margin: 0 0 14px; }%s</style>"
            "</head><body><h1>ROCKET88 Opcode Table</h1>%s</body></html>" % (CSS, table_html()))
    with tempfile.TemporaryDirectory() as tmp:
        html_path = os.path.join(tmp, "opcodes.html")
        png_path = os.path.join(tmp, "opcodes.png")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(page)
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=2", "--window-size=1704,1316",
                        "--screenshot=" + png_path, "file://" + html_path],
                       capture_output=True, check=True)
        if not os.path.exists(png_path):
            sys.exit("no PNG made")
        with open(png_path, "rb") as src, open(out, "wb") as dst:
            dst.write(src.read())
    print(out)


if __name__ == "__main__":
    main()
