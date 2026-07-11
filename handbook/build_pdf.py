#!/usr/bin/env python3
"""
Render the MCP-QoS Research Handbook to a strictly black-and-white PDF.

No LaTeX required — Markdown -> HTML (python-markdown) -> PDF (WeasyPrint) with a
greyscale-only print stylesheet: black text on white, grey rules, no colored links,
no code-syntax colors, and colour emoji replaced with plain B&W glyphs. Generates a
cover page, a table of contents with real page numbers, and page numbers in the footer.

Run (WeasyPrint's native libs come from Homebrew's pango on macOS):
    DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib .venv/bin/python handbook/build_pdf.py
"""
from __future__ import annotations

import datetime as _dt
import pathlib
import re

import markdown as _md
from weasyprint import HTML

HERE = pathlib.Path(__file__).resolve().parent
ASSETS = HERE / "assets"

# Resolve every <img src="..."> to an absolute file:// URI by basename lookup in
# handbook/assets/, so the Markdown can use GitHub-correct relative paths (../assets/x.png)
# while WeasyPrint (whose base_url is the handbook dir) still finds the file.
_IMG_SRC = re.compile(r'src="([^"]+)"')
# Merge an image paragraph + its italic caption paragraph into one <figure> so they never
# split across a page and the caption can be styled.
_FIG = re.compile(r'<p>(<img[^>]*>)</p>\s*<p><em>(.*?)</em></p>', re.DOTALL)


def _abs_asset(m: "re.Match") -> str:
    name = pathlib.PurePosixPath(m.group(1)).name
    p = ASSETS / name
    return f'src="{p.as_uri()}"' if p.exists() else m.group(0)


def _process_html(html: str) -> str:
    html = _IMG_SRC.sub(_abs_asset, html)
    return _FIG.sub(r"<figure>\1<figcaption>\2</figcaption></figure>", html)

# Source files, in reading order.
FILES = [
    ("Front Matter", HERE / "00-front-matter.md"),
    (None, HERE / "vol1-foundations/01-mcp.md"),
    (None, HERE / "vol1-foundations/02-the-problem.md"),
    (None, HERE / "vol1-foundations/03-why-existing-fail.md"),
    (None, HERE / "vol1-foundations/04-theory.md"),
    (None, HERE / "vol2-architecture/05-architecture.md"),
    (None, HERE / "vol2-architecture/06-data-plane.md"),
    (None, HERE / "vol2-architecture/07-control-plane.md"),
    (None, HERE / "vol2-architecture/08-digital-twin.md"),
    (None, HERE / "vol3-evaluation/09-methodology.md"),
    (None, HERE / "vol3-evaluation/10-results.md"),
    (None, HERE / "vol3-evaluation/11-statistics-threats.md"),
    (None, HERE / "vol4-lab-ops/12-research-lab.md"),
    (None, HERE / "vol4-lab-ops/13-deployment.md"),
    (None, HERE / "vol4-lab-ops/14-related-future.md"),
]

# Colour emoji / symbols -> plain B&W equivalents (nothing renders in colour).
EMOJI = {
    "⚖️": "",   # ⚖️ scope marker (the bold label that follows carries it)
    "⚖": "",
    "⚠️": "",   # ⚠️ warning marker
    "⚠": "",
    "✅": "✓",   # ✅ -> ✓ (B&W check)
    "⏳": "",         # ⏳ (word PENDING/submission remains)
    "\U0001f947": "1. ",  # 🥇 (not expected, but safe)
    "\U0001f948": "2. ",
    "\U0001f949": "3. ",
    "⭐": "*",        # ⭐
}

VOLUME_OF = {  # for TOC grouping
    "01": "Volume I — Foundations", "02": "Volume I — Foundations",
    "03": "Volume I — Foundations", "04": "Volume I — Foundations",
    "05": "Volume II — Architecture & Implementation",
    "06": "Volume II — Architecture & Implementation",
    "07": "Volume II — Architecture & Implementation",
    "08": "Volume II — Architecture & Implementation",
    "09": "Volume III — Evaluation", "10": "Volume III — Evaluation",
    "11": "Volume III — Evaluation",
    "12": "Volume IV — Lab, Deployment, Future",
    "13": "Volume IV — Lab, Deployment, Future",
    "14": "Volume IV — Lab, Deployment, Future",
}


def clean(text: str) -> str:
    for k, v in EMOJI.items():
        text = text.replace(k, v)
    # tidy leftover leading spaces created by stripping a marker. Match HORIZONTAL
    # whitespace only ([ \t], not \s) — \s matches newlines and would swallow the blank
    # line separating a table from a following caption, merging them.
    text = re.sub(r"(?m)^[ \t]+\*\*", "**", text)
    return text


def first_h1(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return "Untitled"


CSS = r"""
@page {
  size: A4;
  margin: 2cm 2cm 2.2cm 2cm;
  @bottom-center { content: counter(page); font-family: Georgia, serif; font-size: 9pt; color: #000; }
}
@page :first { @bottom-center { content: normal; } }

* { box-sizing: border-box; }
body { font-family: Georgia, 'Times New Roman', serif; font-size: 10.5pt; line-height: 1.5;
       color: #000; background: #fff; }

/* Cover */
.cover { page-break-after: always; text-align: center; padding-top: 22%; }
.cover .logo { width: 132px; height: auto; margin: 0 auto 1.6em; display: block; }
.cover h1 { font-size: 30pt; border: none; margin: 0 0 0.3em; letter-spacing: 0.5px; }
.cover .sub { font-size: 13pt; font-style: italic; color: #222; margin-bottom: 3em; }
.cover .meta { font-size: 10pt; color: #333; }
.cover .rule { border: none; border-top: 2px solid #000; width: 55%; margin: 1.4em auto; }

/* TOC */
.toc { page-break-after: always; }
.toc h2 { border-bottom: 2px solid #000; }
.toc .vol { font-weight: bold; margin: 1em 0 0.2em; font-size: 11pt; }
.toc a { display: block; color: #000; text-decoration: none; font-size: 10pt;
         margin: 0.15em 0 0.15em 1em; }
.toc a::after { content: leader('.') target-counter(attr(href), page); }

/* Chapters */
section.chapter { page-break-before: always; }
h1 { font-size: 19pt; border-bottom: 2px solid #000; padding-bottom: 4px; margin: 0 0 0.6em; }
h2 { font-size: 13.5pt; border-bottom: 1px solid #999; padding-bottom: 2px; margin: 1.4em 0 0.5em; }
h3 { font-size: 11.5pt; margin: 1.1em 0 0.4em; }
p, li { orphans: 2; widows: 2; }

a { color: #000; text-decoration: none; }

blockquote { border-left: 3px solid #888; margin: 0.8em 0; padding: 0.1em 0 0.1em 12px;
             color: #333; font-style: italic; }

code { font-family: Menlo, 'SF Mono', Consolas, monospace; font-size: 8.6pt;
       background: #f2f2f2; padding: 0 2px; border-radius: 2px; }
pre { font-family: Menlo, 'SF Mono', Consolas, monospace; font-size: 8.2pt; line-height: 1.35;
      background: #f4f4f4; border: 1px solid #bbb; border-radius: 3px; padding: 8px 10px;
      white-space: pre-wrap; word-wrap: break-word; overflow-wrap: anywhere;
      page-break-inside: avoid; margin: 0.7em 0; }
pre code { background: none; padding: 0; font-size: inherit; }

table { border-collapse: collapse; width: 100%; margin: 0.8em 0; font-size: 9pt;
        page-break-inside: avoid; }
th, td { border: 1px solid #999; padding: 3px 6px; text-align: left; vertical-align: top; }
th { background: #e8e8e8; font-weight: bold; }
tr:nth-child(even) td { background: #f6f6f6; }

hr { border: none; border-top: 1px solid #bbb; margin: 1.2em 0; }
img { max-width: 100%; }
strong { font-weight: bold; }

/* Figures — the data plots keep their (colourblind-safe) colour; caption stays greyscale.
   Image + caption are grouped in a <figure> so they never split across a page. */
figure { margin: 1.1em auto; text-align: center; page-break-inside: avoid; }
figure img { max-width: 100%; max-height: 4.4in; border: 1px solid #ddd; }
figcaption { font-size: 8.4pt; font-style: italic; color: #333; text-align: center;
             margin: 5px auto 0; max-width: 92%; line-height: 1.35; }
"""


def build() -> pathlib.Path:
    body_parts: list[str] = []
    toc_parts: list[str] = []
    last_vol = None
    for idx, (label, path) in enumerate(FILES):
        raw = clean(path.read_text(encoding="utf-8"))
        num = path.stem.split("-")[0]
        title = label or first_h1(raw)
        sec_id = f"sec{idx}"

        vol = VOLUME_OF.get(num)
        if vol and vol != last_vol:
            toc_parts.append(f'<div class="vol">{vol}</div>')
            last_vol = vol
        toc_parts.append(f'<a href="#{sec_id}">{title}</a>')

        html = _process_html(_md.markdown(raw, extensions=["extra", "sane_lists", "attr_list"]))
        body_parts.append(f'<section class="chapter" id="{sec_id}">{html}</section>')

    today = _dt.date.today().strftime("%B %Y")
    logo_uri = (ASSETS / "logo.png").as_uri()
    cover = f"""
    <div class="cover">
      <img class="logo" src="{logo_uri}" alt="MCP-QoS">
      <h1>MCP-QoS<br>Research Handbook</h1>
      <hr class="rule">
      <div class="sub">Design, Theory, Implementation, Evaluation<br>and a Complete Engineering Guide</div>
      <div class="meta">A QoS control system for the Model Context Protocol tool-serving layer<br>{today}</div>
    </div>"""
    toc = f'<div class="toc"><h2>Contents</h2>{"".join(toc_parts)}</div>'

    doc = (f'<!doctype html><html><head><meta charset="utf-8">'
           f'<style>{CSS}</style></head><body>{cover}{toc}{"".join(body_parts)}</body></html>')

    out = HERE / "MCP-QoS-Handbook.pdf"
    rendered = HTML(string=doc, base_url=str(HERE)).render()
    rendered.write_pdf(str(out))
    print(f"Handbook rendered: {out}  ({len(rendered.pages)} pages)")
    return out


if __name__ == "__main__":
    build()
