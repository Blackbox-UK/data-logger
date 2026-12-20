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
@page { size: A4; margin: 16mm 14mm 18mm 14mm; }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 9.4pt; line-height: 1.35; color: #111; }
h1 { font-size: 18pt; margin: 0 0 4pt; }
h2 { font-size: 13pt; margin: 16pt 0 6pt; border-bottom: 1.5px solid #333; padding-bottom: 2pt; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 12pt 0 4pt; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 8pt; page-break-inside: avoid; font-size: 8.8pt; }
th, td { border: 1px solid #999; padding: 2.5pt 5pt; vertical-align: top; text-align: left; }
th { background: #e8e8e8; }  tr:nth-child(even) td { background: #f7f7f7; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8.4pt; background: #f0f0f0; padding: 0 2pt; }
pre { font-family: "DejaVu Sans Mono", monospace; font-size: 8.2pt; background: #f4f4f4; border: 1px solid #ccc; padding: 6pt; white-space: pre; page-break-inside: avoid; }
.sw { display: inline-block; width: 9pt; height: 9pt; border: 1px solid #555; vertical-align: -1pt; margin-right: 3pt; border-radius: 2pt; }
.hdr { color: #555; font-size: 8.5pt; margin-bottom: 10pt; }
"""


def export(md_path):
    md = open(md_path, encoding="utf-8").read()
    html = markdown.markdown(md, extensions=["tables", "fenced_code", "sane_lists"])
    html = re.sub(r"<strong>(" + "|".join(SWATCH) + r")</strong>",
                  lambda m: f'<span class="sw" style="background:{SWATCH[m.group(1)]}"></span><strong>{m.group(1)}</strong>', html)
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
