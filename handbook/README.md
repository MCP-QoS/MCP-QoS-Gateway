# MCP-QoS Research Handbook

**Design, Theory, Implementation, Evaluation — the book behind the paper.**

This is not the paper. The paper argues *one* contribution to reviewers in 12 pages.
This handbook preserves *all* the design knowledge behind MCP-QoS for the reader who has
forgotten every implementation detail — a future maintainer, an advisor, a teammate. It is
self-contained: it teaches the concepts it depends on rather than assuming them.

Target length: **~70 pages** (a tight, dense handbook — selective depth on the novel parts,
table-driven breadth elsewhere). Authored in Markdown; renders to PDF (see *Building*).

---

## How to read this

- **Start-to-finish** if you are new: Volume I teaches the problem and the theory; Volume II
  is the system; Volume III is the evidence; Volume IV is the lab and what's next.
- **As a reference** if you know the project: jump to the chapter, use the end-of-chapter
  *Design decisions* and *Links to the implementation* boxes to land in the code.
- Every chapter ends with **Key takeaways**, **Design decisions**, a **comparison table**
  where relevant, **References**, and **Links to the implementation** (`file:line`).

## Contents & page budget

| # | Chapter | File | Pages |
|---|---|---|---|
| — | Front matter (preface, notation, reading guide) | [00-front-matter.md](00-front-matter.md) | 2 |
| **Volume I — Foundations** | | | **20** |
| 1 | MCP and the tool-serving layer | [vol1-foundations/01-mcp.md](vol1-foundations/01-mcp.md) | 6 |
| 2 | The problem: the latency cliff | [vol1-foundations/02-the-problem.md](vol1-foundations/02-the-problem.md) | 5 |
| 3 | Why existing systems fall short | [vol1-foundations/03-why-existing-fail.md](vol1-foundations/03-why-existing-fail.md) | 4 |
| 4 | Theory: queueing, scheduling, admission, control | [vol1-foundations/04-theory.md](vol1-foundations/04-theory.md) | 5 |
| **Volume II — Architecture & Implementation** | | | **22** |
| 5 | System architecture | [vol2-architecture/05-architecture.md](vol2-architecture/05-architecture.md) | 4 |
| 6 | Data plane — proxy, classifier, WFQ/SFQ, admission | [vol2-architecture/06-data-plane.md](vol2-architecture/06-data-plane.md) | 8 |
| 7 | Control plane — estimator, QPC, optimizer | [vol2-architecture/07-control-plane.md](vol2-architecture/07-control-plane.md) | 8 |
| 8 | Digital twin — the calibrated simulator | [vol2-architecture/08-digital-twin.md](vol2-architecture/08-digital-twin.md) | 2 |
| **Volume III — Evaluation** | | | **14** |
| 9 | Methodology, gates, workload | [vol3-evaluation/09-methodology.md](vol3-evaluation/09-methodology.md) | 4 |
| 10 | Results — E1, E4, E6–E9, E11, E12 (blind cap-id), E13 (ablation + opaque limiter) | [vol3-evaluation/10-results.md](vol3-evaluation/10-results.md) | 7 |
| 11 | Statistics & threats to validity | [vol3-evaluation/11-statistics-threats.md](vol3-evaluation/11-statistics-threats.md) | 3 |
| **Volume IV — Lab, Deployment, Future** | | | **10** |
| 12 | The Research Lab (frontend) | [vol4-lab-ops/12-research-lab.md](vol4-lab-ops/12-research-lab.md) | 4 |
| 13 | Deployment & operations | [vol4-lab-ops/13-deployment.md](vol4-lab-ops/13-deployment.md) | 3 |
| 14 | Related work, limitations, future | [vol4-lab-ops/14-related-future.md](vol4-lab-ops/14-related-future.md) | 3 |

## Status

| Volume | State |
|---|---|
| Front matter | ✅ drafted |
| I — Foundations | ✅ drafted |
| II — Architecture | ✅ drafted |
| III — Evaluation | ✅ drafted |
| IV — Lab/Ops | ✅ drafted |

**Full draft complete** — all four volumes (14 chapters + front matter). Next: render to PDF and
verify the ~70-page target (`make handbook`, see *Building*).

## Building the PDF

The handbook is plain Markdown. One command renders the **black-and-white**, ~70-page book
(from the repo root):

```bash
make handbook          # → handbook/MCP-QoS-Handbook.pdf  (~72 pages)
```

The target prefers a **local WeasyPrint renderer** (`handbook/build_pdf.py`) if present — a
no-LaTeX Markdown → HTML → PDF path with a strict greyscale stylesheet (black text on white,
grey rules, no colored links, no code-syntax colors, color emoji stripped), a cover page, a
table of contents with page numbers, and footer page numbers. Its deps (macOS):

```bash
brew install pango                       # native libs WeasyPrint needs (pango/cairo/gobject)
.venv/bin/pip install markdown weasyprint
```

> **Note.** `handbook/build_pdf.py` and the generated `MCP-QoS-Handbook.pdf` are **gitignored**
> — they are regenerable local artifacts, not tracked. If `build_pdf.py` is absent, `make
> handbook` falls back to `pandoc` (with any TeX engine); the default `report` class is already
> monochrome:
>
> ```bash
> pandoc 00-front-matter.md vol*/*.md --toc --number-sections -V documentclass=report \
>   -o MCP-QoS-Handbook.pdf
> ```

## Relationship to the rest of the repo

- **`CLAUDE.md`** — the single-file project reference (dense, for coding agents). The handbook
  expands it into a teaching text.
- **`docs/01…14`** — the original design docs. The handbook supersedes and consolidates them
  into a coherent narrative with theory front-loaded.
- **`results/figures/`, `results/tables/`** — generated figures and the evaluation tables. The handbook reuses
  those figures (Volume III) rather than inventing numbers.
- **`docs/10-roadmap.md`** — the project roadmap, research gates, and future horizons.
