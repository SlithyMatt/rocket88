"""Make the ROCKET88 datasheet: all of ROCKET88's Markdown docs in one PDF.

    python3 tools/make_datasheet.py OUTPUT.pdf [VERSION]

(from the repository root, or from anywhere: it finds the docs beside itself)

Puts a cover with a table of contents first, then the overview (README.md),
the instruction set reference (doc/instructions.md) and each instruction's
page in the reference's order, then the assembler (tools/r88asm/README.md)
and the reference computer (verilog/system/README.md), each starting on a new
page. Links between the docs become links within the PDF; links to other
files go to them on GitHub, at the commit being documented. The README's
opcode table is replaced by the one with cycle counts from
tools/make_opcode_table.py, on a landscape page of its own. VERSION (such as
"v1.0 beta 1") goes on the cover.

Needs the Python package markdown (pip install markdown) and Google Chrome or
Chromium, to print the PDF: set CHROME to its path if it isn't the macOS one.
"""
import datetime
import os
import re
import subprocess
import sys
import tempfile

import markdown

import make_opcode_table

R88 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
GITHUB = "https://github.com/SlithyMatt/rocket88"

CSS = """
body { font-family: -apple-system, Helvetica, Arial, sans-serif; font-size: 10.5pt; line-height: 1.45;
       color: #222; max-width: 100%; }
h1 { font-size: 20pt; border-bottom: 1px solid #ccc; padding-bottom: 4px; }
h2 { font-size: 15pt; border-bottom: 1px solid #ddd; padding-bottom: 3px; margin-top: 1.4em; }
h3 { font-size: 12.5pt; margin-top: 1.2em; }
code { font-family: Menlo, Consolas, monospace; font-size: 9pt; background: #f3f3f3; padding: 0 2px; }
pre { background: #f5f5f5; border: 1px solid #ddd; padding: 6px 8px; overflow-x: hidden;
      white-space: pre-wrap; word-break: break-all; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; margin: 0.6em 0; font-size: 9.5pt; }
th, td { border: 1px solid #ccc; padding: 3px 6px; vertical-align: top; }
th { background: #f0f0f0; }
img { max-width: 100%; }
a { color: #0550ae; text-decoration: none; }
.source { color: #777; font-size: 8.5pt; margin-bottom: 1.2em; }
@page { margin: 16mm 14mm; }
"""

EXTRA_CSS = """
.chapter { break-before: page; }
.cover { text-align: center; padding-top: 30mm; }
.cover h1 { font-size: 40pt; border: none; margin-bottom: 4mm; }
.cover .sub { font-size: 16pt; color: #444; }
.cover .ver { font-size: 12pt; color: #666; margin-top: 6mm; }
.toc { text-align: left; margin: 18mm auto 0; width: 70%; font-size: 11pt; }
.toc h2 { font-size: 13pt; }
.toc ul { list-style: none; padding-left: 0; }
.toc ul ul { padding-left: 6mm; columns: 2; column-gap: 8mm; font-size: 10pt; margin-top: 1.5mm; }
.toc li { margin: 0 0 1.5mm; break-inside: avoid; }
@page opcodes { size: landscape; margin: 12mm 14mm; }
.opcodes { page: opcodes; }
.opcodes h3 { margin-top: 0; }
.optable { zoom: 0.56; }
.optable td { height: 59px; }
"""


def chapters():
    """The docs in order: (path in the repo, part of the table of contents)."""
    out = [("README.md", "Overview"), ("doc/instructions.md", "Instruction Set Reference")]
    seen = set()
    for name in re.findall(r"\]\(([a-z]+\.md)", open(os.path.join(R88, "doc/instructions.md")).read()):
        if name not in seen:
            seen.add(name)
            out.append(("doc/" + name, None))
    for name in sorted(os.listdir(os.path.join(R88, "doc"))):
        if name.endswith(".md") and name != "instructions.md" and name not in seen:
            out.append(("doc/" + name, None))
    out += [("tools/r88asm/README.md", "The r88asm Assembler"), ("verilog/system/README.md", "The Rocket88 Computer")]
    return out


def slug(path):
    return "c-" + re.sub(r"[^a-z0-9]+", "-", os.path.splitext(path)[0].lower())


def with_cycles(html):
    """The README's HTML with its opcode table replaced by the one with cycles."""
    html, n = re.subn(r'(<h3 id="opcode-table">.*?)<table>.*?</table>',
                      lambda m: '<div class="opcodes">%s%s</div>' % (m.group(1), make_opcode_table.table_html()),
                      html, count=1, flags=re.S)
    if n != 1:
        sys.exit("README.md: no opcode table found")
    return html


def render(path, ids, head):
    """One doc's HTML, with its ids made unique and its links rewritten."""
    src_dir = os.path.dirname(path)
    prefix = slug(path)
    html = markdown.markdown(open(os.path.join(R88, path), encoding="utf-8").read(),
                             extensions=["tables", "fenced_code", "toc", "sane_lists"])
    if path == "README.md":
        html = with_cycles(html)
    html = re.sub(r'\bid="([^"]*)"', lambda m: 'id="%s-%s"' % (prefix, m.group(1)), html)

    def link(m):
        attr, url = m.group(1), m.group(2)
        if re.match(r"^[a-z]+:", url):
            return m.group(0)
        if url.startswith("#"):
            return '%s="#%s-%s"' % (attr, prefix, url[1:])
        target, _, frag = url.partition("#")
        full = os.path.normpath(os.path.join(src_dir, target))
        if attr == "src":
            return 'src="file://%s"' % os.path.join(R88, full)
        gh = re.match(r"^(?:\.\./)+(tree|blob)/[^/]+/(.*)$", full)
        if gh:                                      # a GitHub-relative link
            full = gh.group(2)
        if full in ids:                             # another doc: link within the PDF
            return '%s="#%s"' % (attr, ids[full] + ("-" + frag if frag else ""))
        if full == "doc":
            return '%s="#%s"' % (attr, ids["doc/instructions.md"])
        kind = "tree" if os.path.isdir(os.path.join(R88, full)) else "blob"
        return '%s="%s/%s/%s/%s%s"' % (attr, GITHUB, kind, head, full, "#" + frag if frag else "")

    html = re.sub(r'(href|src)="([^"]*)"', link, html)
    # Its title: the mnemonics its headings name (an instruction's page can have several)
    heads = [re.sub("<[^>]+>", "", h) for h in re.findall(r"<h1[^>]*>(.*?)</h1>", html)]
    title = ", ".join(h.split(",")[0].strip() for h in heads) or path
    return title, '<section class="chapter" id="%s">%s</section>' % (prefix, html)


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: python3 tools/make_datasheet.py OUTPUT.pdf [VERSION]")
    out = os.path.abspath(sys.argv[1])
    version = sys.argv[2] if len(sys.argv) == 3 else ""
    head = subprocess.run(["git", "-C", R88, "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()
    docs = chapters()
    ids = {p: slug(p) for p, _ in docs}
    parts, toc, insns = [], [], []
    for path, name in docs:
        title, body = render(path, ids, head)
        parts.append(body)
        entry = '<li><a href="#%s">%s</a></li>' % (ids[path], name or title)
        if name is None:
            insns.append(entry)
        else:
            toc.append(entry)
            if path == "doc/instructions.md":
                toc.append("<li><ul>%s</ul></li>")
    toc_html = "".join(toc).replace("<li><ul>%s</ul></li>", "<li><ul>%s</ul></li>" % "".join(insns))
    cover = ('<div class="cover"><h1>ROCKET88</h1><div class="sub">Datasheet</div>'
             '<div class="ver">%s%s &middot; <a href="%s/tree/%s">%s</a></div>'
             '<div class="toc"><h2>Contents</h2><ul>%s</ul></div></div>'
             % (version + " &middot; " if version else "", datetime.date.today().strftime("%B %Y"),
                GITHUB, head, "SlithyMatt/rocket88 @ " + head[:7], toc_html))
    page = ('<!doctype html><html><head><meta charset="utf-8"><title>ROCKET88 Datasheet</title>'
            '<style>%s%s</style></head><body>%s%s</body></html>' % (CSS, make_opcode_table.CSS + EXTRA_CSS, cover, "".join(parts)))
    with tempfile.TemporaryDirectory() as tmp:
        html_path = os.path.join(tmp, "datasheet.html")
        open(html_path, "w", encoding="utf-8").write(page)
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--allow-file-access-from-files", "--print-to-pdf=" + out, "file://" + html_path],
                       capture_output=True, check=True)
        # Report links within the PDF that go nowhere
        targets = set(re.findall(r'\bid="([^"]*)"', page))
        broken = sorted({h for h in re.findall(r'href="#([^"]*)"', page) if h not in targets})
    for b in broken:
        print("  broken link: #" + b)
    if not os.path.exists(out):
        sys.exit("no PDF made")
    print("%s: %d docs, %d broken links" % (out, len(docs), len(broken)))


if __name__ == "__main__":
    main()
