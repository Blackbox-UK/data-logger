#!/usr/bin/env python3
"""Export a generated guide to PDF for printing / the unit folder.

    python3 tools/export_pdf.py docs/WIRING_GUIDE.md [more.md ...]   -> docs/pdf/<name>-<version>.pdf

Needs python3-markdown and wkhtmltopdf (apt). Not run by release.sh (the PDFs are derived artefacts;
GitHub renders the Markdown), but the wiring guide PDF is what goes in the enclosure lid pocket.
Colour words in bold inside tables get a swatch, so the wire colour schedule prints usefully.
"""
import datetime, os, re, subprocess, sys

import markdown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = open(os.path.join(ROOT, "VERSION")).read().strip()
SWATCH = {"red": "#d62828", "orange": "#f77f00", "black": "#111", "blue": "#1d4ed8", "yellow": "#eab308",
          "green": "#15803d", "white": "#f8f8f8", "grey": "#808080", "violet": "#7c3aed"}
CSS = """
/* Bench print: read at arm's length with a soldering iron in the other hand, so 12 pt body,
   11 pt tables, wider line spacing, and tables may break across pages rather than shrink. */
@page { size: A4; margin: 14mm 12mm 16mm 12mm; }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 12pt; line-height: 1.4; color: #111; }
h1 { font-size: 22pt; margin: 0 0 6pt; }
h2 { font-size: 16pt; margin: 18pt 0 8pt; border-bottom: 2px solid #333; padding-bottom: 3pt; page-break-after: avoid; }
h3 { font-size: 13.5pt; margin: 14pt 0 6pt; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 11pt; }
thead { display: table-header-group; }  tr { page-break-inside: avoid; }
th, td { border: 1px solid #888; padding: 4pt 6pt; vertical-align: top; text-align: left; }
th { background: #e4e4e4; }  tr:nth-child(even) td { background: #f6f6f6; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 10.5pt; background: #f0f0f0; padding: 0 2pt; }
pre { font-family: "DejaVu Sans Mono", monospace; font-size: 10pt; background: #f4f4f4; border: 1px solid #ccc; padding: 8pt; white-space: pre; page-break-inside: avoid; }
.nw { white-space: nowrap; }
.sw { display: inline-block; width: 12pt; height: 12pt; border: 1px solid #555; vertical-align: -2pt; margin-right: 4pt; border-radius: 2pt; }
.hdr { color: #555; font-size: 10pt; margin-bottom: 12pt; }
"""


def export(md_path):
    md = open(md_path, encoding="utf-8").read()
    html = markdown.markdown(md, extensions=["tables", "fenced_code", "sane_lists"])
    html = re.sub(r"<strong>(" + "|".join(SWATCH) + r")</strong>",
                  lambda m: f'<span class="sw" style="background:{SWATCH[m.group(1)]}"></span><strong>{m.group(1)}</strong>', html)
    # short cells never wrap (pin numbers, "ground", "assigned"); long ones wrap normally
    html = re.sub(r"<td>([^<]{1,20})</td>", r'<td class="nw">\1</td>', html)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rel = os.path.relpath(md_path, ROOT)
    doc = (f'<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>'
           f'<div class="hdr">envlogger {VERSION} · PDF export {stamp} · source: {rel}</div>{html}</body></html>')
    outdir = os.path.join(ROOT, "docs", "pdf")
    os.makedirs(outdir, exist_ok=True)
    name = os.path.splitext(os.path.basename(md_path))[0]
    tmp = os.path.join(outdir, f".{name}.html")
    out = os.path.join(outdir, f"envlogger-{name}-{VERSION}.pdf")
    open(tmp, "w", encoding="utf-8").write(doc)
    subprocess.run(["wkhtmltopdf", "--quiet", "--enable-local-file-access", tmp, out], check=True)
    os.remove(tmp)
    print("wrote", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    for p in sys.argv[1:] or [os.path.join(ROOT, "docs", "WIRING_GUIDE.md")]:
        export(p)
